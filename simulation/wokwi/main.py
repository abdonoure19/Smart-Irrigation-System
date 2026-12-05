# =============================================================================
#  Smart Irrigation System - Firmware ESP32 (MicroPython / Wokwi)
#  Fichier : simulation/wokwi/main.py
#
#  Rôle (conception §1.1-1.2, §2.6) :
#   - lit 5 capteurs d'humidité du sol (potentiomètres ADC) + 1 DHT22 ;
#   - publie la télémétrie JSON sur  <prefix>farm/telemetry      (QoS 0) ;
#   - annonce son statut sur         <prefix>farm/status         (retained,
#     LWT "OFFLINE" si la connexion est perdue) ;
#   - exécute les commandes reçues sur <prefix>farm/zone/Z0x/command (QoS 1) ;
#   - confirme l'état RÉEL de chaque pompe sur <prefix>farm/zone/Z0x/state.
#
#  La décision d'irrigation (hystérésis) est prise par le serveur Django :
#  l'ESP32 exécute et confirme. Sécurités locales : toutes les pompes sont
#  coupées au démarrage et à toute perte de connexion MQTT/Wi-Fi, et aucune
#  pompe ne reste ON plus de HARD_MAX_ON_S secondes.
# =============================================================================

import time
import json
import os
import network
import ubinascii
import dht
from machine import Pin, ADC
from umqtt.simple import MQTTClient

import config as C


# ------------------------------------------------------------ Topics ---------
def _t(suffix):
    return C.TOPIC_PREFIX + suffix


T_TELEMETRY = _t("farm/telemetry")
T_STATUS = _t("farm/status")
T_CMD_FILTER = _t("farm/zone/+/command")
T_ZONE_PREFIX = _t("farm/zone/")


def t_state(zone_id):
    return _t("farm/zone/%s/state" % zone_id)


# ------------------------------------------------------------ Matériel -------
class Zone:
    """Une zone agricole : un capteur d'humidité du sol + une pompe (LED)."""

    def __init__(self, zone_id, adc_pin, led_pin):
        self.id = zone_id
        self.adc = ADC(Pin(adc_pin))
        self.adc.atten(ADC.ATTN_11DB)          # pleine échelle 0 - 3,3 V
        try:
            self.adc.width(ADC.WIDTH_12BIT)    # 0 - 4095
        except AttributeError:
            pass
        self.led = Pin(led_pin, Pin.OUT, value=0)
        self.on = False
        self.on_since = None                   # ticks_ms du dernier passage ON

    def read_moisture(self):
        """Moyenne de 4 lectures ADC, convertie en pourcentage (0-100 %)."""
        raw = 0
        for _ in range(4):
            raw += self.adc.read()
        raw //= 4
        return round(raw * 100 / C.ADC_MAX, 1), raw

    def set_pump(self, on):
        on = bool(on)
        self.led.value(1 if on else 0)
        if on and not self.on:
            self.on_since = time.ticks_ms()
        elif not on:
            self.on_since = None
        self.on = on

    def pump_str(self):
        return "ON" if self.on else "OFF"


ZONES = [Zone(zid, adc, led) for (zid, adc, led) in C.ZONES]
ZONES_BY_ID = {z.id: z for z in ZONES}
DHT_SENSOR = dht.DHT22(Pin(C.DHT_PIN))

# File des commandes reçues : le callback MQTT ne fait que mettre en file,
# l'exécution et la confirmation ont lieu dans la boucle principale (évite
# les publications imbriquées dans umqtt.simple).
PENDING = []
MAX_PENDING = 20


def all_pumps_off():
    for z in ZONES:
        z.set_pump(False)


def read_climate():
    """Retourne (température °C, humidité air %) ou (None, None) si erreur."""
    try:
        DHT_SENSOR.measure()
        return round(DHT_SENSOR.temperature(), 1), round(DHT_SENSOR.humidity(), 1)
    except OSError as e:
        print("[DHT22] lecture impossible :", e)
        return None, None


# ------------------------------------------------------------ Wi-Fi ----------
def wifi_connect():
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if wlan.isconnected():
        return wlan
    print("[WiFi] connexion à", C.WIFI_SSID, end="")
    wlan.connect(C.WIFI_SSID, C.WIFI_PASSWORD)
    start = time.ticks_ms()
    while not wlan.isconnected():
        print(".", end="")
        time.sleep_ms(250)
        if time.ticks_diff(time.ticks_ms(), start) > 20000:
            print("\n[WiFi] délai dépassé, nouvel essai")
            wlan.disconnect()
            wlan.connect(C.WIFI_SSID, C.WIFI_PASSWORD)
            start = time.ticks_ms()
    print("\n[WiFi] connecté :", wlan.ifconfig()[0])
    return wlan


# ------------------------------------------------------------ MQTT -----------
def status_payload(status):
    return json.dumps({"device_id": C.DEVICE_ID, "status": status})


def on_message(topic, msg):
    """Callback umqtt : valide la commande et la met en file."""
    topic = topic.decode()
    if not (topic.startswith(T_ZONE_PREFIX) and topic.endswith("/command")):
        return
    zone_id = topic[len(T_ZONE_PREFIX):-len("/command")]
    if zone_id not in ZONES_BY_ID:
        print("[CMD] zone inconnue ignorée :", zone_id)
        return

    action, cmd_id = None, None
    try:
        data = json.loads(msg)
        if isinstance(data, dict):
            action = str(data.get("action", "")).upper()
            cmd_id = data.get("cmd_id")
        else:
            action = str(data).upper()
    except ValueError:
        action = msg.decode().strip().upper()       # payload texte "ON"/"OFF"

    if action not in ("ON", "OFF"):
        print("[CMD] action invalide pour", zone_id, ":", msg)
        action = None                               # sera signalée en état
    if len(PENDING) < MAX_PENDING:
        PENDING.append((zone_id, action, cmd_id))


def publish_state(client, zone, reason, cmd_id=None):
    """Confirme l'état réel de la pompe (retained, QoS 1)."""
    payload = {
        "device_id": C.DEVICE_ID,
        "zone": zone.id,
        "pump": zone.pump_str(),
        "reason": reason,        # COMMAND | SYNC | HARD_MAX | INVALID_COMMAND
        "cmd_id": cmd_id,
    }
    client.publish(t_state(zone.id), json.dumps(payload), retain=True, qos=1)
    print("[STATE]", zone.id, zone.pump_str(), "(%s)" % reason)


def mqtt_connect():
    client_id = "sis-bnm26-esp32-" + ubinascii.hexlify(os.urandom(3)).decode()
    client = MQTTClient(client_id, C.MQTT_BROKER, port=C.MQTT_PORT,
                        user=C.MQTT_USER, password=C.MQTT_PASSWORD,
                        keepalive=C.MQTT_KEEPALIVE)
    client.set_callback(on_message)
    # LWT : publié par le broker si l'ESP32 disparaît sans se déconnecter.
    client.set_last_will(T_STATUS, status_payload("OFFLINE"), retain=True, qos=1)
    print("[MQTT] connexion à %s:%d (id=%s)" % (C.MQTT_BROKER, C.MQTT_PORT, client_id))
    client.connect()
    client.publish(T_STATUS, status_payload("ONLINE"), retain=True, qos=1)
    client.subscribe(T_CMD_FILTER, qos=1)
    print("[MQTT] connecté, abonné à", T_CMD_FILTER)
    # Synchronise le serveur avec l'état réel (toutes OFF après démarrage
    # ou mise en sécurité).
    for z in ZONES:
        publish_state(client, z, "SYNC")
    return client


def process_commands(client):
    while PENDING:
        zone_id, action, cmd_id = PENDING.pop(0)
        zone = ZONES_BY_ID[zone_id]
        if action is None:
            publish_state(client, zone, "INVALID_COMMAND", cmd_id)
            continue
        zone.set_pump(action == "ON")
        publish_state(client, zone, "COMMAND", cmd_id)


def check_hard_max(client):
    now = time.ticks_ms()
    for z in ZONES:
        if z.on and time.ticks_diff(now, z.on_since) > C.HARD_MAX_ON_S * 1000:
            print("[SECURITE] durée max locale dépassée :", z.id)
            z.set_pump(False)
            publish_state(client, z, "HARD_MAX")


def publish_telemetry(client, seq, wlan):
    temperature, air_humidity = read_climate()
    zones = {}
    for z in ZONES:
        pct, raw = z.read_moisture()
        zones[z.id] = {"soil_moisture": pct, "raw": raw, "pump": z.pump_str()}
    try:
        rssi = wlan.status("rssi")
    except Exception:
        rssi = None
    payload = {
        "device_id": C.DEVICE_ID,
        "seq": seq,
        "uptime_s": time.ticks_ms() // 1000,
        "temperature": temperature,
        "air_humidity": air_humidity,
        "rssi": rssi,
        "zones": zones,
    }
    client.publish(T_TELEMETRY, json.dumps(payload), qos=0)
    print("[TEL] #%d T=%s°C H=%s%% |" % (seq, temperature, air_humidity),
          " ".join("%s:%s%%/%s" % (k, v["soil_moisture"], v["pump"])
                   for k, v in zones.items()))


# ------------------------------------------------------------ Boucle ---------
def main():
    print("\n=== Smart Irrigation System - %s ===" % C.DEVICE_ID)
    all_pumps_off()
    wlan = wifi_connect()
    client = None
    backoff = 1
    seq = 0
    last_tel = last_ping = time.ticks_ms()

    while True:
        try:
            if not wlan.isconnected():
                raise OSError("Wi-Fi perdu")
            if client is None:
                client = mqtt_connect()
                backoff = 1
                last_ping = time.ticks_ms()
                last_tel = time.ticks_add(last_ping, -C.TELEMETRY_PERIOD_S * 1000)

            client.check_msg()          # non bloquant ; lève OSError si coupé
            process_commands(client)
            check_hard_max(client)

            now = time.ticks_ms()
            if time.ticks_diff(now, last_tel) >= C.TELEMETRY_PERIOD_S * 1000:
                seq += 1
                publish_telemetry(client, seq, wlan)
                last_tel = now
            if time.ticks_diff(now, last_ping) >= C.PING_PERIOD_S * 1000:
                client.ping()
                last_ping = now

            time.sleep_ms(50)

        except OSError as e:
            # Mise en sécurité : connexion perdue => toutes les pompes OFF.
            print("[SECURITE] connexion perdue (%s) -> pompes OFF" % e)
            all_pumps_off()
            del PENDING[:]
            if client is not None:
                try:
                    client.sock.close()
                except Exception:
                    pass
            client = None
            time.sleep(backoff)
            backoff = min(backoff * 2, 30)
            if not wlan.isconnected():
                wlan = wifi_connect()


try:
    main()
except KeyboardInterrupt:
    all_pumps_off()
    print("Arrêt manuel : pompes OFF")
