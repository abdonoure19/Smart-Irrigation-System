"""
Smart Irrigation System - Banc de tests de bout en bout TEST-01 à TEST-10.

Lance une chaîne complète ISOLÉE (n'affecte ni votre base ni votre broker) :
  Mosquitto (port 1886)  <->  faux ESP32 piloté par le banc (Paho)
                         <->  service Django run_mqtt (processus réel)
                         <->  web service / pages Django (client de test)
  Base SQLite temporaire.

Usage (depuis la racine du projet) :
    .venv\\Scripts\\python.exe tests_e2e\\run_e2e.py
Durée : ~2 min 30 (TEST-07 attend la durée maximale minimale d'1 min).
Sortie : tableau PASS/FAIL + rapport docs/TESTS_RESULTS.md ; code retour 0 si tout passe.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DJANGO_DIR = ROOT / "django_app"
MOSQUITTO = Path(os.environ.get("MOSQUITTO_EXE", r"C:\Program Files\mosquitto\mosquitto.exe"))
PORT = int(os.environ.get("E2E_MQTT_PORT", "1886"))
TMP = Path(tempfile.mkdtemp(prefix="sis-e2e-"))

# --- environnement isolé, AVANT django.setup() (partagé avec run_mqtt) ------
os.environ.update({
    "DJANGO_SETTINGS_MODULE": "smart_irrigation.settings",
    "SQLITE_PATH": str(TMP / "e2e.sqlite3"),
    "MQTT_HOST": "127.0.0.1", "MQTT_PORT": str(PORT), "MQTT_TOPIC_PREFIX": "",
    "MQTT_LOCK_PORT": "47884", "MQTT_CLIENT_ID": "sis-e2e-django",
})
sys.path.insert(0, str(DJANGO_DIR))

import django  # noqa: E402

django.setup()
import logging  # noqa: E402

import paho.mqtt.client as mqtt  # noqa: E402

# Sortie lisible : les réponses 4xx attendues et les logs métier vont dans le rapport, pas à l'écran.
logging.getLogger("django.request").setLevel(logging.CRITICAL)
logging.getLogger("irrigation").setLevel(logging.CRITICAL)
from django.contrib.auth.models import Group, User  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.test import Client  # noqa: E402

from irrigation.models import Alert, Device, IrrigationEvent, SensorReading, Zone  # noqa: E402

PDF = {"Z01": 20.0, "Z02": 60.0, "Z03": 32.0, "Z04": 45.0, "Z05": 25.0}


# =============================================================================
#  Faux ESP32 (même contrat MQTT que le firmware Wokwi)
# =============================================================================
class FakeEsp32:
    def __init__(self):
        self.soil = dict(PDF)
        self.pumps = {z: "OFF" for z in PDF}
        self.respond = True              # False => ne confirme plus (TEST-06)
        self.commands = []
        self.client = None
        self.alive = False
        self.heartbeat_paused = False    # télémétrie périodique suspendue (TEST-08)

    def _heartbeat(self):
        """Télémétrie toutes les 5 s, comme le firmware (évite le chien de garde de 30 s)."""
        while self.alive:
            time.sleep(5)
            if self.alive and not self.heartbeat_paused:
                self.telemetry()

    def connect(self):
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="e2e-esp32-%d" % time.time())
        c.will_set("farm/status", json.dumps({"device_id": "ESP32_FARM_01", "status": "OFFLINE"}),
                   qos=1, retain=True)
        c.on_message = self.on_message
        c.connect("127.0.0.1", PORT, keepalive=30)
        c.loop_start()
        c.subscribe("farm/zone/+/command", qos=1)
        c.publish("farm/status", json.dumps({"device_id": "ESP32_FARM_01", "status": "ONLINE"}),
                  qos=1, retain=True).wait_for_publish(5)
        self.client = c
        for z in self.pumps:                       # comme le firmware : SYNC
            self.pumps[z] = "OFF"
            self.state(z, "SYNC")
        self.alive = True
        threading.Thread(target=self._heartbeat, daemon=True).start()

    def state(self, zone, reason, cmd_id=None):
        self.client.publish(f"farm/zone/{zone}/state", json.dumps(
            {"device_id": "ESP32_FARM_01", "zone": zone, "pump": self.pumps[zone],
             "reason": reason, "cmd_id": cmd_id}), qos=1, retain=True)

    def on_message(self, client, userdata, msg):
        zone = msg.topic.split("/")[2]
        data = json.loads(msg.payload)
        self.commands.append((zone, data["action"]))
        if not self.respond:
            return
        self.pumps[zone] = data["action"]
        self.state(zone, "COMMAND", data.get("cmd_id"))

    def telemetry(self, payload=None, **soil):
        self.soil.update(soil)
        if payload is None:
            payload = json.dumps({
                "device_id": "ESP32_FARM_01", "seq": 1, "temperature": 28.5, "air_humidity": 42.0,
                "rssi": -60, "zones": {z: {"soil_moisture": v, "pump": self.pumps[z]}
                                       for z, v in self.soil.items()}})
        self.client.publish("farm/telemetry", payload, qos=0)

    def crash(self):
        """Coupure brutale (sans DISCONNECT) => le broker publie le LWT."""
        self.alive = False
        self.client.loop_stop()
        self.client.socket().close()


# =============================================================================
#  Outils
# =============================================================================
def wait_until(predicate, timeout=8.0, step=0.2):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if predicate():
                return True
        except Exception:  # noqa: BLE001
            pass
        time.sleep(step)
    return predicate()


def zone(code):
    return Zone.objects.get(code=code)


def port_free(port):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


class Check:
    def __init__(self):
        self.items = []

    def __call__(self, condition, label):
        self.items.append((bool(condition), label))
        if not condition:
            raise AssertionError(label)


RESULTS = []


def scenario(test_id, title):
    def deco(func):
        func.test_id, func.title = test_id, title
        return func
    return deco


# =============================================================================
#  Scénarios
# =============================================================================
@scenario("TEST-01", "Connexion ESP32 au broker, statut ONLINE (retained) et LWT configuré")
def test_01(ctx, check):
    ctx.esp.connect()
    check(wait_until(lambda: Device.objects.get().status == "ONLINE"), "Device ESP32_FARM_01 passe ONLINE")
    check(ctx.api.get("/api/device/status").json()["status"] == "ONLINE", "GET /api/device/status = ONLINE")
    check(wait_until(lambda: not Zone.objects.exclude(pump_state="OFF").exists()),
          "états SYNC reçus : 5 pompes OFF")


@scenario("TEST-02", "Télémétrie JSON reçue, validée et stockée (5 zones + DHT22)")
def test_02(ctx, check):
    ctx.esp.telemetry()
    check(wait_until(lambda: SensorReading.objects.count() >= 5), "5 mesures enregistrées dans sensor_readings")
    for code, value in PDF.items():
        check(zone(code).last_moisture == value, f"{code} : humidité {value} % enregistrée")
    r = SensorReading.objects.filter(zone__code="Z01").latest("timestamp")
    check((r.temperature, r.air_humidity) == (28.5, 42.0), "température / humidité air stockées")


@scenario("TEST-03", "Hystérésis AUTO : humidité ≤ seuil min => pompe ON confirmée (Z01, Z03, Z05)")
def test_03(ctx, check):
    check(wait_until(lambda: set(Zone.objects.filter(pump_state="ON").values_list("code", flat=True))
                     == {"Z01", "Z03", "Z05"}), "Z01, Z03, Z05 ON ; Z02, Z04 OFF (tableau de la conception)")
    check(all(ctx.esp.pumps[z] == "ON" for z in ("Z01", "Z03", "Z05")), "LEDs du faux ESP32 allumées")
    check(IrrigationEvent.objects.filter(end_time__isnull=True).count() == 3, "3 irrigations ouvertes")
    check(zone("Z01").moisture_state == "CRITICAL" and zone("Z04").moisture_state == "NORMAL",
          "états CRITICAL / NORMAL calculés")


@scenario("TEST-04", "Hystérésis : MONITORING conserve l'état, seuil cible => OFF + volume V = Q × t")
def test_04(ctx, check):
    n = len(ctx.esp.commands)
    ctx.esp.telemetry(Z01=47.0)
    check(wait_until(lambda: zone("Z01").moisture_state == "MONITORING"), "Z01 à 47 % : MONITORING")
    time.sleep(1)
    check(zone("Z01").pump_state == "ON" and len(ctx.esp.commands) == n, "aucune commande : pompe reste ON")
    ctx.esp.telemetry(Z01=56.0)
    check(wait_until(lambda: zone("Z01").pump_state == "OFF"), "Z01 à 56 % (≥ 55) : pompe OFF confirmée")
    ev = IrrigationEvent.objects.filter(zone__code="Z01").latest("start_time")
    check(ev.stop_reason == "TARGET_REACHED", "motif d'arrêt TARGET_REACHED")
    check(abs(ev.water_volume - ev.flow_rate * ev.duration_seconds / 60) < 0.01,
          f"volume {ev.water_volume} L = {ev.flow_rate} L/min × {ev.duration_seconds} s")


@scenario("TEST-05", "Mode MANUAL depuis le web : ON/OFF confirmés par l'ESP32 ; refus en AUTO")
def test_05(ctx, check):
    r = ctx.api.post("/api/zones/Z01/irrigation", {"action": "ON"}, content_type="application/json")
    check(r.status_code == 409, "commande manuelle refusée en mode AUTO (409)")
    r = ctx.api.put("/api/zones/Z02/mode", {"mode": "MANUAL"}, content_type="application/json")
    check(r.status_code == 200 and zone("Z02").mode == "MANUAL", "Z02 passe en MANUAL")
    r = ctx.api.post("/api/zones/Z02/irrigation", {"action": "ON"}, content_type="application/json")
    check(r.status_code == 202 and r.json()["status"] == "pending", "POST ON : 202 en attente de confirmation")
    check(wait_until(lambda: zone("Z02").pump_state == "ON" and not zone("Z02").pending_command),
          "Z02 ON confirmé par l'ESP32")
    ev = IrrigationEvent.objects.filter(zone__code="Z02").latest("start_time")
    check(ev.mode == "MANUAL" and ev.triggered_by == ctx.user, "irrigation MANUAL attribuée à l'utilisateur")
    ctx.api.post("/api/zones/Z02/irrigation", {"action": "OFF"}, content_type="application/json")
    check(wait_until(lambda: zone("Z02").pump_state == "OFF"), "Z02 OFF confirmé")
    check(IrrigationEvent.objects.filter(zone__code="Z02").latest("start_time").stop_reason == "MANUAL",
          "motif d'arrêt MANUAL")


@scenario("TEST-06", "Commande non confirmée : reste en attente puis expire (alerte), état inchangé")
def test_06(ctx, check):
    ctx.esp.respond = False
    r = ctx.api.post("/api/zones/Z02/irrigation", {"action": "ON"}, content_type="application/json")
    check(r.status_code == 202, "commande publiée (202)")
    time.sleep(3)
    check(zone("Z02").pending_command == "ON" and zone("Z02").pump_state == "OFF",
          "après 3 s : toujours en attente, pompe non validée")
    check(wait_until(lambda: zone("Z02").pending_command == "", timeout=12),
          "après 10 s : commande expirée")
    check(zone("Z02").pump_state == "OFF", "état réel conservé (OFF)")
    check(Alert.objects.filter(zone__code="Z02", alert_type="COMMAND_TIMEOUT").exists(), "alerte COMMAND_TIMEOUT")
    ctx.esp.respond = True


@scenario("TEST-07", "Durée maximale : arrêt de sécurité automatique + alerte critique")
def test_07(ctx, check):
    r = ctx.admin_api.put("/api/zones/Z04/thresholds", {"max_duration": 1}, content_type="application/json")
    check(r.status_code == 200, "durée max de Z04 réglée à 1 min (Administrateur)")
    ctx.api.put("/api/zones/Z04/mode", {"mode": "MANUAL"}, content_type="application/json")
    ctx.api.post("/api/zones/Z04/irrigation", {"action": "ON"}, content_type="application/json")
    check(wait_until(lambda: zone("Z04").pump_state == "ON"), "Z04 ON confirmé")
    print("      … attente de la durée maximale (≈ 60 s)", flush=True)
    check(wait_until(lambda: zone("Z04").pump_state == "OFF", timeout=75, step=1),
          "Z04 coupée automatiquement après 1 min")
    ev = IrrigationEvent.objects.filter(zone__code="Z04").latest("start_time")
    check(ev.stop_reason == "MAX_DURATION" and 58 <= ev.duration_seconds <= 70,
          f"motif MAX_DURATION, durée {ev.duration_seconds} s, volume {ev.water_volume} L")
    check(Alert.objects.filter(zone__code="Z04", alert_type="MAX_DURATION", severity="CRITICAL").exists(),
          "alerte critique MAX_DURATION")


@scenario("TEST-08", "Données invalides rejetées (JSON, plage, zone manquante, appareil inconnu) + mise en sécurité")
def test_08(ctx, check):
    check(zone("Z05").pump_state == "ON", "pré-condition : Z05 en cours d'irrigation")
    ctx.esp.heartbeat_paused = True
    time.sleep(1.5)
    before = SensorReading.objects.count()
    ctx.esp.telemetry(payload="{pas du json")
    ctx.esp.telemetry(payload=json.dumps({"device_id": "INTRUS", "zones": {}}))
    check(wait_until(lambda: Alert.objects.filter(alert_type="INVALID_DATA", zone__isnull=True).exists()),
          "messages illisibles / appareil inconnu : rejetés + alerte INVALID_DATA")
    check(SensorReading.objects.count() == before, "aucune mesure enregistrée pour ces messages")
    bad = {z: {"soil_moisture": v, "pump": ctx.esp.pumps[z]} for z, v in ctx.esp.soil.items()}
    bad["Z05"]["soil_moisture"] = 150.0
    del bad["Z03"]
    ctx.esp.telemetry(payload=json.dumps({"device_id": "ESP32_FARM_01", "temperature": 28.5,
                                          "air_humidity": 42.0, "zones": bad}))
    check(wait_until(lambda: zone("Z05").pump_state == "OFF"), "Z05 (150 %) : pompe mise en sécurité OFF")
    check(IrrigationEvent.objects.filter(zone__code="Z05").latest("start_time").stop_reason == "INVALID_DATA",
          "irrigation Z05 clôturée (INVALID_DATA)")
    check(Alert.objects.filter(zone__code="Z03", alert_type="INVALID_DATA", severity="CRITICAL").exists(),
          "Z03 absente : alerte critique")
    check(SensorReading.objects.count() == before + 3, "les 3 zones valides restent enregistrées")
    ctx.esp.heartbeat_paused = False


@scenario("TEST-09", "Perte de l'ESP32 : LWT OFFLINE, alerte critique, pompes en sécurité, reprise")
def test_09(ctx, check):
    ctx.esp.telemetry(Z01=15.0)                        # relance une irrigation AUTO
    check(wait_until(lambda: zone("Z01").pump_state == "ON"), "pré-condition : Z01 ON (AUTO)")
    ctx.esp.crash()
    check(wait_until(lambda: Device.objects.get().status == "OFFLINE", timeout=50),
          "LWT reçu : ESP32 OFFLINE")
    check(Alert.objects.filter(alert_type="DEVICE_OFFLINE", severity="CRITICAL").exists(),
          "alerte critique DEVICE_OFFLINE")
    check(not Zone.objects.filter(pump_state="ON").exists(), "toutes les pompes OFF")
    check(IrrigationEvent.objects.filter(zone__code="Z01").latest("start_time").stop_reason == "DEVICE_OFFLINE",
          "irrigation Z01 clôturée (DEVICE_OFFLINE)")
    r = ctx.api.post("/api/zones/Z02/irrigation", {"action": "ON"}, content_type="application/json")
    check(r.status_code == 409, "commande ON refusée tant que l'ESP32 est hors ligne (409)")
    ctx.esp = FakeEsp32()
    ctx.esp.connect()
    check(wait_until(lambda: Device.objects.get().status == "ONLINE"), "reconnexion : ESP32 de nouveau ONLINE")


@scenario("TEST-10", "Application web : authentification, CSRF, rôles, validation, pages et statistiques")
def test_10(ctx, check):
    anon = Client(HTTP_HOST="localhost")
    for url in ("/", "/zones/", "/historique/", "/configuration/"):
        check(anon.get(url).status_code == 302, f"{url} : redirection vers la connexion sans session")
    check(anon.get("/api/zones").status_code == 401, "API sans session : 401")
    csrf = Client(HTTP_HOST="localhost", enforce_csrf_checks=True)
    csrf.force_login(ctx.user)
    check(csrf.put("/api/zones/Z01/mode", {"mode": "MANUAL"}, content_type="application/json").status_code == 403,
          "PUT sans jeton CSRF : 403")
    r = ctx.api.put("/api/zones/Z01/thresholds", {"min_threshold": 30}, content_type="application/json")
    check(r.status_code == 403, "Agriculteur : modification des seuils interdite (403)")
    r = ctx.admin_api.put("/api/zones/Z01/thresholds", {"min_threshold": 60}, content_type="application/json")
    check(r.status_code == 400 and zone("Z01").min_threshold == 40, "seuil min ≥ seuil cible refusé (400)")
    for url in ("/", "/zones/", "/historique/", "/configuration/"):
        check(ctx.api.get(url).status_code == 200, f"page {url} accessible (200)")
    dash = ctx.api.get("/api/dashboard").json()
    check(dash["kpis"]["zones_total"] == 5 and dash["device"]["status"] == "ONLINE", "/api/dashboard cohérent")
    stats = ctx.api.get("/api/statistics?hours=1").json()
    events = IrrigationEvent.objects.exclude(end_time=None)
    expected = round(sum(e.water_volume for e in events), 2)
    check(abs(stats["totals"]["total_volume_l"] - expected) < 0.05,
          f"statistiques : {stats['totals']['total_volume_l']} L = somme des irrigations ({expected} L)")
    series = ctx.api.get("/api/readings/series?hours=1").json()
    check(len(series["soil"]) == 5, "séries de graphiques disponibles pour les 5 zones")
    alert = Alert.objects.filter(is_resolved=False).first()
    r = ctx.api.put(f"/api/alerts/{alert.id}/resolve", {}, content_type="application/json")
    check(r.status_code == 200 and Alert.objects.get(pk=alert.id).is_resolved, "résolution d'une alerte")


SCENARIOS = [test_01, test_02, test_03, test_04, test_05, test_06, test_07, test_08, test_09, test_10]


# =============================================================================
#  Orchestration
# =============================================================================
class Context:
    pass


def kill_tree(proc):
    if proc and proc.poll() is None:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if not MOSQUITTO.exists():
        sys.exit("mosquitto.exe introuvable : définissez MOSQUITTO_EXE")
    if not port_free(PORT):
        sys.exit(f"Le port {PORT} est déjà utilisé : définissez E2E_MQTT_PORT")

    print(f"Banc isolé : base {TMP / 'e2e.sqlite3'} · broker 127.0.0.1:{PORT}\n")
    call_command("migrate", verbosity=0)
    broker = service = None
    log = open(TMP / "run_mqtt.log", "w", encoding="utf-8")
    started = datetime.now()
    try:
        broker = subprocess.Popen([str(MOSQUITTO), "-p", str(PORT)],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1)
        service = subprocess.Popen([sys.executable, "manage.py", "run_mqtt"], cwd=DJANGO_DIR,
                                   env=os.environ.copy(), stdout=log, stderr=log)
        time.sleep(3)

        ctx = Context()
        ctx.esp = FakeEsp32()
        ctx.user = User.objects.create_user("e2e_agri")
        ctx.user.groups.add(Group.objects.get(name="Agriculteur"))
        admin = User.objects.create_user("e2e_admin")
        admin.groups.add(Group.objects.get(name="Administrateur"))
        ctx.api, ctx.admin_api = Client(HTTP_HOST="localhost"), Client(HTTP_HOST="localhost")
        ctx.api.force_login(ctx.user)
        ctx.admin_api.force_login(admin)

        for sc in SCENARIOS:
            check = Check()
            t0 = time.time()
            print(f"  {sc.test_id}  {sc.title}", flush=True)
            try:
                sc(ctx, check)
                ok, error = True, None
            except AssertionError as exc:
                ok, error = False, str(exc)
            except Exception:  # noqa: BLE001
                ok, error = False, traceback.format_exc(limit=3)
            RESULTS.append((sc.test_id, sc.title, ok, check.items, error, time.time() - t0))
            print(f"      {'PASS' if ok else 'FAIL'}  ({time.time() - t0:.1f} s)"
                  + ("" if ok else f"  ← {error}"), flush=True)
    finally:
        kill_tree(service)
        kill_tree(broker)
        log.close()

    passed = sum(1 for r in RESULTS if r[2])
    print(f"\nRésultat : {passed}/{len(RESULTS)} scénarios réussis "
          f"({sum(len(r[3]) for r in RESULTS)} vérifications)")
    write_report(started, passed)
    if passed == len(RESULTS):
        shutil.rmtree(TMP, ignore_errors=True)
    else:
        print("Journal du service conservé :", TMP / "run_mqtt.log")
    return 0 if passed == len(RESULTS) else 1


def write_report(started, passed):
    lines = [
        "# Résultats des tests de bout en bout (TEST-01 à TEST-10)", "",
        f"*Généré par `tests_e2e/run_e2e.py` le {started:%d/%m/%Y à %H:%M}.*", "",
        "Chaîne testée : broker Mosquitto, faux ESP32 (même contrat MQTT que le firmware Wokwi), "
        "service `run_mqtt`, web service et pages Django, base SQLite. "
        "L'ESP32 est simulé par le banc ; la procédure Wokwi manuelle est décrite dans [TESTS.md](TESTS.md).", "",
        f"**Bilan : {passed}/{len(RESULTS)} scénarios réussis.**", "",
        "| Test | Scénario | Résultat | Durée |", "|---|---|---|---|",
    ]
    for tid, title, ok, _, _, dur in RESULTS:
        lines.append(f"| {tid} | {title} | {'✅ PASS' if ok else '❌ FAIL'} | {dur:.1f} s |")
    lines.append("")
    for tid, title, ok, items, error, _ in RESULTS:
        lines += [f"## {tid} — {title}", ""]
        lines += [f"- {'✅' if c else '❌'} {label}" for c, label in items]
        if error and not any(not c for c, _ in items):
            lines.append(f"- ❌ Erreur : `{error.strip().splitlines()[-1]}`")
        lines.append("")
    (ROOT / "docs" / "TESTS_RESULTS.md").write_text("\n".join(lines), encoding="utf-8")
    print("Rapport :", ROOT / "docs" / "TESTS_RESULTS.md")


if __name__ == "__main__":
    sys.exit(main())
