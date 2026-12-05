"""
Smart Irrigation System - Outil de test MQTT (Paho MQTT 2.x)
Fichier : mqtt/test_publish.py

Sous-commandes :
  sub                        affiche tous les messages farm/#
  cmd Z01 ON                 envoie une commande et attend la confirmation (state)
  telemetry [--zone Z01=20]  publie une télémétrie (valeurs par défaut du PDF)
  telemetry --invalid KIND   publie une télémétrie invalide (TEST-08)
  status ONLINE|OFFLINE      publie un statut retained (simule LWT)
  simulate                   faux ESP32 : télémétrie + exécution des commandes

Cible :
  --target local   (défaut) Mosquitto local 127.0.0.1:1883, topics "farm/..."
  --target hivemq  broker.hivemq.com, topics "sis-bnm26/farm/..."

Exemples :
  python mqtt/test_publish.py sub
  python mqtt/test_publish.py cmd Z01 ON
  python mqtt/test_publish.py telemetry --zone Z01=15 --zone Z05=70
  python mqtt/test_publish.py telemetry --invalid range
  python mqtt/test_publish.py simulate --target local
"""

import argparse
import json
import random
import sys
import threading
import time
import uuid

import paho.mqtt.client as mqtt

TARGETS = {
    "local": ("127.0.0.1", 1883, ""),
    "hivemq": ("broker.hivemq.com", 1883, "sis-bnm26/"),
}
DEVICE_ID = "ESP32_FARM_01"
ZONES = ["Z01", "Z02", "Z03", "Z04", "Z05"]
# Valeurs d'exemple de la conception (tableau page 1)
DEFAULT_SOIL = {"Z01": 20.0, "Z02": 60.0, "Z03": 32.0, "Z04": 45.0, "Z05": 25.0}


class Bus:
    """Petit wrapper Paho : connexion + préfixe de topics."""

    port_override = None

    def __init__(self, target, client_suffix, will=None):
        self.host, self.port, self.prefix = TARGETS[target]
        if Bus.port_override:
            self.port = Bus.port_override
        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id="sis-bnm26-tool-%s-%s" % (client_suffix, uuid.uuid4().hex[:6]),
        )
        if will:
            topic, payload = will
            self.client.will_set(self.t(topic), payload, qos=1, retain=True)
        self.connected = threading.Event()
        self.client.on_connect = self._on_connect

    def t(self, suffix):
        return self.prefix + suffix

    def strip(self, topic):
        return topic[len(self.prefix):] if topic.startswith(self.prefix) else topic

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print("Connexion refusée :", reason_code)
            return
        self.connected.set()

    def start(self):
        try:
            self.client.connect(self.host, self.port, keepalive=30)
        except OSError as e:
            sys.exit("Impossible de joindre %s:%d (%s). Mosquitto est-il lancé ?"
                     % (self.host, self.port, e))
        self.client.loop_start()
        if not self.connected.wait(10):
            sys.exit("Délai de connexion dépassé (%s:%d)" % (self.host, self.port))
        print("Connecté à %s:%d (préfixe '%s')" % (self.host, self.port, self.prefix))

    def publish(self, suffix, payload, qos=0, retain=False):
        if not isinstance(payload, (str, bytes)):
            payload = json.dumps(payload)
        info = self.client.publish(self.t(suffix), payload, qos=qos, retain=retain)
        info.wait_for_publish(5)
        print(">> %s %s" % (self.t(suffix), payload))

    def stop(self):
        self.client.loop_stop()
        self.client.disconnect()


def build_telemetry(soil, pumps=None, seq=1, temperature=28.5, air_humidity=42.0):
    pumps = pumps or {}
    return {
        "device_id": DEVICE_ID,
        "seq": seq,
        "uptime_s": seq * 5,
        "temperature": temperature,
        "air_humidity": air_humidity,
        "rssi": -60,
        "zones": {
            z: {"soil_moisture": soil[z], "raw": int(soil[z] * 40.95),
                "pump": pumps.get(z, "OFF")}
            for z in ZONES
        },
    }


# ------------------------------------------------------------ commandes ------
def cmd_sub(args):
    bus = Bus(args.target, "sub")

    def on_message(client, userdata, msg):
        flag = " [retained]" if msg.retain else ""
        print("%s  %s%s  %s" % (time.strftime("%H:%M:%S"), bus.strip(msg.topic), flag,
                               msg.payload.decode(errors="replace")))

    bus.client.on_message = on_message
    bus.start()
    bus.client.subscribe(bus.t("farm/#"), qos=1)
    if args.target == "local":
        bus.client.subscribe("bridge/#", qos=1)
    print("Écoute en cours (Ctrl+C pour quitter)...")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        bus.stop()


def cmd_cmd(args):
    zone, action = args.zone.upper(), args.action.upper()
    cmd_id = "%s-%d-%s" % (zone, int(time.time()), uuid.uuid4().hex[:4])
    bus = Bus(args.target, "cmd")
    confirmed = threading.Event()
    result = {}

    def on_message(client, userdata, msg):
        try:
            data = json.loads(msg.payload)
        except ValueError:
            return
        if data.get("cmd_id") == cmd_id:
            result.update(data)
            confirmed.set()

    bus.client.on_message = on_message
    bus.start()
    bus.client.subscribe(bus.t("farm/zone/%s/state" % zone), qos=1)
    time.sleep(0.5)
    t0 = time.time()
    bus.publish("farm/zone/%s/command" % zone, {"action": action, "cmd_id": cmd_id}, qos=1)
    if confirmed.wait(args.timeout):
        ok = result.get("pump") == action and result.get("reason") == "COMMAND"
        print("<< confirmation en %.2f s : %s" % (time.time() - t0, json.dumps(result)))
        print("COMMANDE VALIDÉE" if ok else "COMMANDE REJETÉE PAR L'ESP32")
        code = 0 if ok else 2
    else:
        print("ÉCHEC : aucune confirmation après %d s (ESP32 hors ligne ?)" % args.timeout)
        code = 1
    bus.stop()
    sys.exit(code)


def cmd_telemetry(args):
    soil = dict(DEFAULT_SOIL)
    for item in args.zone or []:
        z, v = item.split("=")
        soil[z.upper()] = float(v)
    payload = build_telemetry(soil)
    if args.invalid == "range":
        payload["zones"]["Z01"]["soil_moisture"] = 150.0
        payload["temperature"] = 120.0
    elif args.invalid == "missing":
        del payload["zones"]["Z03"]
    elif args.invalid == "type":
        payload["zones"]["Z02"]["soil_moisture"] = "abc"
    elif args.invalid == "json":
        payload = "{ceci n'est pas du JSON"
    bus = Bus(args.target, "tel")
    bus.start()
    bus.publish("farm/telemetry", payload, qos=0)
    bus.stop()


def cmd_status(args):
    bus = Bus(args.target, "status")
    bus.start()
    bus.publish("farm/status", {"device_id": DEVICE_ID, "status": args.status.upper()},
                qos=1, retain=True)
    bus.stop()


def cmd_simulate(args):
    """Faux ESP32 : même comportement que le firmware Wokwi (sans matériel)."""
    soil = dict(DEFAULT_SOIL)
    pumps = {z: "OFF" for z in ZONES}
    offline = json.dumps({"device_id": DEVICE_ID, "status": "OFFLINE"})
    bus = Bus(args.target, "sim", will=("farm/status", offline))
    lock = threading.Lock()

    def publish_state(zone, reason, cmd_id=None):
        bus.publish("farm/zone/%s/state" % zone,
                    {"device_id": DEVICE_ID, "zone": zone, "pump": pumps[zone],
                     "reason": reason, "cmd_id": cmd_id}, qos=1, retain=True)

    def on_message(client, userdata, msg):
        parts = bus.strip(msg.topic).split("/")       # farm/zone/Z01/command
        zone = parts[2] if len(parts) == 4 else None
        if zone not in pumps:
            return
        try:
            data = json.loads(msg.payload)
            action, cmd_id = str(data.get("action", "")).upper(), data.get("cmd_id")
        except (ValueError, AttributeError):
            action, cmd_id = msg.payload.decode().strip().upper(), None
        # Publication depuis un autre thread (pas dans le callback réseau).
        def handle():
            with lock:
                if action in ("ON", "OFF"):
                    pumps[zone] = action
                    publish_state(zone, "COMMAND", cmd_id)
                else:
                    publish_state(zone, "INVALID_COMMAND", cmd_id)
        threading.Thread(target=handle, daemon=True).start()

    bus.client.on_message = on_message
    bus.start()
    bus.publish("farm/status", {"device_id": DEVICE_ID, "status": "ONLINE"}, qos=1, retain=True)
    bus.client.subscribe(bus.t("farm/zone/+/command"), qos=1)
    for z in ZONES:
        publish_state(z, "SYNC")
    seq = 0
    print("Faux ESP32 actif : pompe ON => +%.1f %%/cycle, OFF => -%.1f %%/cycle (Ctrl+C)"
          % (args.wet, args.dry))
    try:
        while True:
            time.sleep(args.period)
            seq += 1
            with lock:
                for z in ZONES:
                    delta = args.wet if pumps[z] == "ON" else -args.dry
                    soil[z] = round(min(100.0, max(0.0, soil[z] + delta
                                                   + random.uniform(-0.3, 0.3))), 1)
                bus.publish("farm/telemetry", build_telemetry(soil, pumps, seq), qos=0)
    except KeyboardInterrupt:
        # Arrêt brutal simulé : on coupe sans DISCONNECT propre => LWT OFFLINE.
        print("Arrêt : le broker publiera le LWT OFFLINE après le keepalive.")
        bus.client.loop_stop()
        bus.client.socket().close()


def main():
    p = argparse.ArgumentParser(description="Outil de test MQTT - Smart Irrigation System")
    p.add_argument("--target", choices=TARGETS, default="local")
    p.add_argument("--port", type=int, help="remplace le port du broker cible")
    sp = p.add_subparsers(dest="command", required=True)

    sp.add_parser("sub", help="afficher tous les messages farm/#").set_defaults(func=cmd_sub)

    c = sp.add_parser("cmd", help="envoyer une commande et attendre la confirmation")
    c.add_argument("zone", choices=ZONES + [z.lower() for z in ZONES])
    c.add_argument("action", choices=["ON", "OFF", "on", "off"])
    c.add_argument("--timeout", type=int, default=10)
    c.set_defaults(func=cmd_cmd)

    t = sp.add_parser("telemetry", help="publier une télémétrie")
    t.add_argument("--zone", action="append", metavar="Z0x=VAL")
    t.add_argument("--invalid", choices=["range", "missing", "type", "json"])
    t.set_defaults(func=cmd_telemetry)

    s = sp.add_parser("status", help="publier un statut retained")
    s.add_argument("status", choices=["ONLINE", "OFFLINE", "online", "offline"])
    s.set_defaults(func=cmd_status)

    m = sp.add_parser("simulate", help="faux ESP32 sans Wokwi")
    m.add_argument("--period", type=float, default=5.0)
    m.add_argument("--wet", type=float, default=3.0, help="gain %% par cycle pompe ON")
    m.add_argument("--dry", type=float, default=0.5, help="perte %% par cycle pompe OFF")
    m.set_defaults(func=cmd_simulate)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = p.parse_args()
    Bus.port_override = args.port
    args.func(args)


if __name__ == "__main__":
    main()
