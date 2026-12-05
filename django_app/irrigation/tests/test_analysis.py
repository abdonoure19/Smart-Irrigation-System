"""Phase 4 : composant d'analyse (hystérésis, confirmation, sécurités)."""

import json
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from irrigation.models import Alert, Device, IrrigationEvent, SensorReading, Zone
from irrigation.services import analysis

PDF_EXAMPLE = {"Z01": 20.0, "Z02": 60.0, "Z03": 32.0, "Z04": 45.0, "Z05": 25.0}


class FakePublisher:
    def __init__(self):
        self.messages = []

    def __call__(self, suffix, payload, qos=0, retain=False):
        self.messages.append((suffix, json.loads(payload), qos, retain))

    def commands(self):
        return {s.split("/")[2]: p["action"] for s, p, _, _ in self.messages}

    def last_cmd_id(self, zone):
        return [p["cmd_id"] for s, p, _, _ in self.messages if f"/{zone}/" in s][-1]


def telemetry(soil=None, temperature=28.5, air_humidity=42.0, **zone_override):
    soil = dict(soil or PDF_EXAMPLE)
    zones = {z: {"soil_moisture": v, "pump": "OFF"} for z, v in soil.items()}
    zones.update(zone_override)
    return json.dumps({"device_id": "ESP32_FARM_01", "seq": 1, "temperature": temperature,
                       "air_humidity": air_humidity, "rssi": -60, "zones": zones})


def state(zone, pump, reason="COMMAND", cmd_id=None):
    return json.dumps({"device_id": "ESP32_FARM_01", "zone": zone, "pump": pump,
                       "reason": reason, "cmd_id": cmd_id})


class AnalysisTestCase(TestCase):
    def setUp(self):
        self.pub = FakePublisher()
        self.now = timezone.now()

    def zone(self, code):
        return Zone.objects.get(code=code)

    def confirm(self, code, at=None):
        z = self.zone(code)
        return analysis.process_state(code, state(code, z.pending_command, cmd_id=z.pending_cmd_id),
                                      now=at or self.now)


class TelemetryHysteresisTests(AnalysisTestCase):
    def test_pdf_example_decisions(self):
        """Tableau page 1 : Z01, Z03, Z05 -> ON ; Z02, Z04 -> OFF (rien à envoyer)."""
        result = analysis.process_telemetry(telemetry(), self.pub, now=self.now)
        self.assertTrue(result["accepted"])
        self.assertEqual(self.pub.commands(), {"Z01": "ON", "Z03": "ON", "Z05": "ON"})
        self.assertEqual(SensorReading.objects.count(), 5)
        self.assertEqual(Device.objects.get().status, "ONLINE")
        z1 = self.zone("Z01")
        self.assertEqual((z1.moisture_state, z1.pump_state, z1.pending_command),
                         ("CRITICAL", "OFF", "ON"))     # pas encore confirmé
        self.assertEqual(self.zone("Z04").moisture_state, "NORMAL")
        self.assertEqual(Alert.objects.filter(alert_type="CRITICAL_MOISTURE").count(), 3)

    def test_command_validated_only_on_confirmation(self):
        analysis.process_telemetry(telemetry(), self.pub, now=self.now)
        self.assertFalse(IrrigationEvent.objects.exists())
        self.assertEqual(self.confirm("Z01"), "confirmed")
        z1 = self.zone("Z01")
        self.assertEqual((z1.pump_state, z1.pending_command), ("ON", ""))
        ev = IrrigationEvent.objects.get(zone=z1)
        self.assertTrue(ev.is_active)
        self.assertEqual(ev.mode, "AUTO")

    def test_full_hysteresis_cycle_and_volume(self):
        analysis.process_telemetry(telemetry(), self.pub, now=self.now)
        self.confirm("Z01")
        self.pub.messages.clear()
        # MONITORING (40 < 50 < 55) : état conservé, aucune commande
        t1 = self.now + timedelta(minutes=2)
        analysis.process_telemetry(telemetry({**PDF_EXAMPLE, "Z01": 50.0}), self.pub, now=t1)
        self.assertNotIn("Z01", self.pub.commands())
        self.assertEqual(self.zone("Z01").moisture_state, "MONITORING")
        # NORMAL (>= 55) : OFF, puis confirmation => irrigation clôturée
        t2 = self.now + timedelta(minutes=5)
        analysis.process_telemetry(telemetry({**PDF_EXAMPLE, "Z01": 56.0}), self.pub, now=t2)
        self.assertEqual(self.pub.commands()["Z01"], "OFF")
        self.confirm("Z01", at=t2)
        ev = IrrigationEvent.objects.get(zone__code="Z01")
        self.assertEqual((ev.duration_seconds, ev.water_volume, ev.stop_reason),
                         (300, 20.0, "TARGET_REACHED"))        # 4 L/min × 5 min

    def test_manual_zone_not_driven_by_hysteresis(self):
        Zone.objects.filter(code="Z01").update(mode="MANUAL")
        analysis.process_telemetry(telemetry(), self.pub, now=self.now)
        self.assertNotIn("Z01", self.pub.commands())

    def test_high_temperature_alert(self):
        analysis.process_telemetry(telemetry(temperature=45.0), self.pub, now=self.now)
        self.assertTrue(Alert.objects.filter(alert_type="HIGH_TEMPERATURE").exists())

    def test_alerts_are_not_duplicated(self):
        analysis.process_telemetry(telemetry(temperature=45.0), self.pub, now=self.now)
        analysis.process_telemetry(telemetry(temperature=46.0), self.pub, now=self.now)
        self.assertEqual(Alert.objects.filter(alert_type="HIGH_TEMPERATURE").count(), 1)


class InvalidDataTests(AnalysisTestCase):
    def test_bad_json_rejected(self):
        result = analysis.process_telemetry(b"{pas du json", self.pub, now=self.now)
        self.assertFalse(result["accepted"])
        self.assertEqual(SensorReading.objects.count(), 0)
        self.assertTrue(Alert.objects.filter(alert_type="INVALID_DATA").exists())

    def test_unknown_device_rejected(self):
        payload = json.loads(telemetry())
        payload["device_id"] = "INTRUS"
        self.assertFalse(analysis.process_telemetry(json.dumps(payload), self.pub)["accepted"])

    def test_out_of_range_zone_rejected_and_pump_secured(self):
        analysis.process_telemetry(telemetry(), self.pub, now=self.now)
        self.confirm("Z01")
        self.pub.messages.clear()
        bad = telemetry(Z01={"soil_moisture": 150.0}, Z03={"soil_moisture": "abc"})
        result = analysis.process_telemetry(bad, self.pub, now=self.now)
        self.assertTrue(result["accepted"])                     # les autres zones restent traitées
        self.assertEqual(self.pub.commands().get("Z01"), "OFF")  # mise en sécurité
        self.assertEqual(self.zone("Z01").pending_reason, "INVALID_DATA")
        self.assertEqual(Alert.objects.filter(alert_type="INVALID_DATA", severity="CRITICAL").count(), 2)
        self.assertEqual(SensorReading.objects.filter(zone__code="Z01").count(), 1)

    def test_missing_dht_raises_sensor_error(self):
        analysis.process_telemetry(telemetry(temperature=None, air_humidity=None), self.pub)
        self.assertTrue(Alert.objects.filter(alert_type="SENSOR_ERROR").exists())


class SafetyTests(AnalysisTestCase):
    def test_command_timeout(self):
        analysis.process_telemetry(telemetry(), self.pub, now=self.now)
        analysis.periodic_checks(self.pub, now=self.now + timedelta(seconds=11))
        z1 = self.zone("Z01")
        self.assertEqual((z1.pending_command, z1.pump_state), ("", "OFF"))
        self.assertTrue(Alert.objects.filter(zone=z1, alert_type="COMMAND_TIMEOUT").exists())

    def test_max_duration_stop_and_lock(self):
        analysis.process_telemetry(telemetry(), self.pub, now=self.now)
        self.confirm("Z01")
        self.pub.messages.clear()
        # télémétrie régulière pour garder l'ESP32 ONLINE
        later = self.now + timedelta(minutes=10, seconds=1)
        Device.objects.update(last_seen=later)
        analysis.periodic_checks(self.pub, now=later)
        self.assertEqual(self.pub.commands()["Z01"], "OFF")
        self.assertTrue(Alert.objects.filter(alert_type="MAX_DURATION", severity="CRITICAL").exists())
        self.confirm("Z01", at=later)
        self.assertEqual(IrrigationEvent.objects.get(zone__code="Z01").stop_reason, "MAX_DURATION")
        # toujours CRITICAL mais verrou : pas de redémarrage automatique
        self.pub.messages.clear()
        analysis.process_telemetry(telemetry(), self.pub, now=later)
        self.assertNotIn("Z01", self.pub.commands())
        # après résolution de l'alerte, l'AUTO reprend
        Alert.objects.filter(alert_type="MAX_DURATION").update(is_resolved=True)
        analysis.process_telemetry(telemetry(), self.pub, now=later)
        self.assertEqual(self.pub.commands()["Z01"], "ON")

    def test_lwt_offline_secures_pumps(self):
        analysis.process_telemetry(telemetry(), self.pub, now=self.now)
        self.confirm("Z01")
        analysis.process_status(json.dumps({"status": "OFFLINE"}), self.pub, now=self.now)
        self.assertEqual(Device.objects.get().status, "OFFLINE")
        self.assertTrue(Alert.objects.filter(alert_type="DEVICE_OFFLINE", severity="CRITICAL").exists())
        self.assertFalse(Zone.objects.filter(pump_state="ON").exists())
        self.assertFalse(Zone.objects.exclude(pending_command="").exists())
        self.assertEqual(IrrigationEvent.objects.get(zone__code="Z01").stop_reason, "DEVICE_OFFLINE")

    def test_watchdog_marks_offline(self):
        analysis.process_telemetry(telemetry(), self.pub, now=self.now)
        analysis.periodic_checks(self.pub, now=self.now + timedelta(seconds=31))
        self.assertEqual(Device.objects.get().status, "OFFLINE")

    def test_on_refused_when_offline(self):
        ok, msg = analysis.send_command(self.zone("Z01"), "ON", self.pub)
        self.assertFalse(ok)
        self.assertIn("hors ligne", msg)
        self.assertEqual(self.pub.messages, [])

    def test_invalid_command_reported_by_esp32(self):
        analysis.process_telemetry(telemetry(), self.pub, now=self.now)
        z1 = self.zone("Z01")
        analysis.process_state("Z01", state("Z01", "OFF", "INVALID_COMMAND", z1.pending_cmd_id))
        self.assertEqual(self.zone("Z01").pending_command, "")
        self.assertTrue(Alert.objects.filter(alert_type="COMMAND_REJECTED").exists())

    def test_emergency_stop(self):
        user = User.objects.create_user("admin_test")
        analysis.process_telemetry(telemetry(), self.pub, now=self.now)
        for code in ("Z01", "Z03"):
            self.confirm(code)
        self.pub.messages.clear()
        stopped, failed = analysis.emergency_stop(self.pub, user=user)
        self.assertEqual(failed, [])
        self.assertEqual(set(stopped), {"Z01", "Z03", "Z05"})   # Z05 : ON en attente
        self.assertFalse(Zone.objects.filter(mode="AUTO").exists())
        self.assertEqual(set(self.pub.commands().values()), {"OFF"})

    def test_manual_command_requires_manual_mode(self):
        analysis.process_telemetry(json.dumps({**json.loads(telemetry(soil={**PDF_EXAMPLE, "Z02": 60.0}))}),
                                   self.pub, now=self.now)
        ok, msg = analysis.manual_command(self.zone("Z02"), "ON", self.pub)
        self.assertFalse(ok)
        analysis.set_mode(self.zone("Z02"), "MANUAL")
        ok, cmd_id = analysis.manual_command(self.zone("Z02"), "ON", self.pub)
        self.assertTrue(ok)
        self.assertEqual(self.zone("Z02").pending_cmd_id, cmd_id)
