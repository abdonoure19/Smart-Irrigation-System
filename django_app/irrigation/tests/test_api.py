"""Phase 5 : web service JSON (9 services de la conception + dashboard / urgence)."""

import json
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import Group, User
from django.test import Client, TestCase
from django.utils import timezone

from irrigation.models import Alert, Device, IrrigationEvent, SensorReading, Zone
from irrigation.roles import ADMIN_GROUP, FARMER_GROUP

PUBLISH = "irrigation.api_views.publish_once"


class ApiTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("admin_t", password="pw-Admin-2026")
        cls.admin.groups.add(Group.objects.get(name=ADMIN_GROUP))
        cls.farmer = User.objects.create_user("agri_t", password="pw-Agri-2026")
        cls.farmer.groups.add(Group.objects.get(name=FARMER_GROUP))
        cls.nobody = User.objects.create_user("visiteur", password="pw-Vis-2026")

    def login(self, user):
        self.client.force_login(user)

    def put(self, url, data):
        return self.client.put(url, json.dumps(data), content_type="application/json")

    def post(self, url, data=None):
        return self.client.post(url, json.dumps(data or {}), content_type="application/json")

    def online(self):
        Device.objects.update(status="ONLINE", last_seen=timezone.now())


class AuthTests(ApiTestCase):
    def test_anonymous_gets_401_json(self):
        for url in ("/api/zones", "/api/readings", "/api/alerts", "/api/statistics",
                    "/api/device/status", "/api/dashboard"):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 401, url)
            self.assertIn("error", resp.json())

    def test_method_not_allowed(self):
        self.login(self.farmer)
        self.assertEqual(self.client.post("/api/zones").status_code, 405)
        self.assertEqual(self.client.get("/api/zones/Z01/mode").status_code, 405)

    def test_csrf_enforced_on_put(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        resp = client.put("/api/zones/Z01/mode", json.dumps({"mode": "MANUAL"}),
                          content_type="application/json")
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(Zone.objects.get(code="Z01").mode, "AUTO")

    def test_unknown_zone_404_json(self):
        self.login(self.farmer)
        resp = self.client.get("/api/zones/Z09")
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(resp.json()["error"], "ressource introuvable")


class ZoneApiTests(ApiTestCase):
    def test_get_zones(self):
        self.login(self.farmer)
        data = self.client.get("/api/zones").json()["zones"]
        self.assertEqual([z["code"] for z in data], ["Z01", "Z02", "Z03", "Z04", "Z05"])
        self.assertEqual(data[0]["min_threshold"], 40.0)
        detail = self.client.get("/api/zones/z02").json()
        self.assertEqual(detail["crop_name"], "Pommes de terre")

    def test_set_thresholds_admin_only(self):
        self.login(self.farmer)
        self.assertEqual(self.put("/api/zones/Z01/thresholds",
                                  {"min_threshold": 30}).status_code, 403)
        self.login(self.admin)
        resp = self.put("/api/zones/Z01/thresholds",
                        {"min_threshold": 30, "target_threshold": 50, "flow_rate": 5.5,
                         "max_duration": 15})
        self.assertEqual(resp.status_code, 200, resp.content)
        z = Zone.objects.get(code="Z01")
        self.assertEqual((z.min_threshold, z.target_threshold, z.flow_rate, z.max_duration),
                         (30, 50, 5.5, 15))

    def test_set_thresholds_validation(self):
        self.login(self.admin)
        cases = [{"min_threshold": 60},                        # min >= cible (55)
                 {"target_threshold": 120},                    # hors 0-100
                 {"min_threshold": "abc"}, {"max_duration": 2.5},
                 {"max_duration": 0}, {"couleur": "rouge"}, {}]
        for payload in cases:
            resp = self.put("/api/zones/Z01/thresholds", payload)
            self.assertEqual(resp.status_code, 400, payload)
        z = Zone.objects.get(code="Z01")
        self.assertEqual((z.min_threshold, z.target_threshold), (40, 55))
        resp = self.client.put("/api/zones/Z01/thresholds", "pas du json",
                               content_type="application/json")
        self.assertEqual(resp.status_code, 400)

    def test_set_mode(self):
        self.login(self.farmer)
        self.assertEqual(self.put("/api/zones/Z01/mode", {"mode": "manual"}).json()["mode"], "MANUAL")
        self.assertEqual(self.put("/api/zones/Z01/mode", {"mode": "TURBO"}).status_code, 400)
        self.login(self.nobody)
        self.assertEqual(self.put("/api/zones/Z01/mode", {"mode": "AUTO"}).status_code, 403)


class IrrigationControlTests(ApiTestCase):
    def setUp(self):
        self.login(self.farmer)
        Zone.objects.filter(code="Z02").update(mode="MANUAL")

    def test_manual_on_publishes_and_stays_pending(self):
        self.online()
        with mock.patch(PUBLISH) as pub:
            resp = self.post("/api/zones/Z02/irrigation", {"action": "ON"})
        self.assertEqual(resp.status_code, 202, resp.content)
        body = resp.json()
        self.assertEqual(body["status"], "pending")
        topic, payload = pub.call_args.args[:2]
        self.assertEqual(topic, "farm/zone/Z02/command")
        self.assertEqual(json.loads(payload), {"action": "ON", "cmd_id": body["cmd_id"]})
        self.assertEqual(pub.call_args.kwargs["qos"], 1)
        z = Zone.objects.get(code="Z02")
        self.assertEqual((z.pump_state, z.pending_command, z.pending_by), ("OFF", "ON", self.farmer))
        self.assertFalse(IrrigationEvent.objects.exists())   # validé seulement après state

    def test_refused_in_auto_mode(self):
        self.online()
        with mock.patch(PUBLISH) as pub:
            resp = self.post("/api/zones/Z01/irrigation", {"action": "ON"})
        self.assertEqual(resp.status_code, 409)
        pub.assert_not_called()

    def test_refused_when_device_offline(self):
        with mock.patch(PUBLISH) as pub:
            resp = self.post("/api/zones/Z02/irrigation", {"action": "ON"})
        self.assertEqual(resp.status_code, 409)
        self.assertIn("hors ligne", resp.json()["error"])
        pub.assert_not_called()

    def test_broker_down_returns_503(self):
        self.online()
        with mock.patch(PUBLISH, side_effect=ConnectionRefusedError("refusé")):
            resp = self.post("/api/zones/Z02/irrigation", {"action": "ON"})
        self.assertEqual(resp.status_code, 503)
        self.assertEqual(Zone.objects.get(code="Z02").pending_command, "")

    def test_invalid_action(self):
        self.online()
        self.assertEqual(self.post("/api/zones/Z02/irrigation", {"action": "BOOM"}).status_code, 400)

    def test_emergency_stop(self):
        self.online()
        Zone.objects.filter(code__in=["Z01", "Z03"]).update(pump_state="ON")
        with mock.patch(PUBLISH) as pub:
            resp = self.post("/api/emergency-stop")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(set(resp.json()["stopped_zones"]), {"Z01", "Z03"})
        self.assertEqual(pub.call_count, 2)
        self.assertFalse(Zone.objects.filter(mode="AUTO").exists())
        self.assertTrue(Alert.objects.filter(alert_type="EMERGENCY_STOP").exists())


class ReadingsAlertsStatsTests(ApiTestCase):
    def setUp(self):
        self.login(self.farmer)
        now = timezone.now()
        self.z1, self.z2 = Zone.objects.get(code="Z01"), Zone.objects.get(code="Z02")
        for i in range(6):
            SensorReading.objects.create(zone=self.z1, soil_moisture=20 + i, temperature=28,
                                         air_humidity=40, timestamp=now - timedelta(minutes=10 - i))
        SensorReading.objects.create(zone=self.z2, soil_moisture=60, timestamp=now)
        SensorReading.objects.create(zone=self.z1, soil_moisture=99, timestamp=now - timedelta(days=3))
        start = now - timedelta(minutes=30)
        ev = IrrigationEvent.objects.create(zone=self.z1, mode="AUTO", flow_rate=4.0, start_time=start)
        ev.close("TARGET_REACHED", end_time=start + timedelta(minutes=5))      # 20 L
        self.alert = Alert.objects.create(alert_type="CRITICAL_MOISTURE", severity="WARNING",
                                          message="test", zone=self.z1)

    def test_readings_filters_and_order(self):
        data = self.client.get("/api/readings?zone=Z01").json()
        self.assertEqual(data["count"], 6)                       # 24 h par défaut
        values = [r["soil_moisture"] for r in data["readings"]]
        self.assertEqual(values, sorted(values))                 # chronologique
        self.assertEqual(self.client.get("/api/readings?zone=Z01&hours=168").json()["count"], 7)
        self.assertEqual(self.client.get("/api/readings?limit=2").json()["count"], 2)
        self.assertEqual(self.client.get("/api/readings?from=pas-une-date").status_code, 400)
        rid = data["readings"][0]["id"]
        self.assertEqual(self.client.get(f"/api/readings/{rid}").json()["zone"], "Z01")

    def test_alerts_list_and_resolve(self):
        self.assertEqual(self.client.get("/api/alerts").json()["count"], 1)
        resp = self.put(f"/api/alerts/{self.alert.id}/resolve", {})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["resolved_by"], "agri_t")
        self.assertEqual(self.client.get("/api/alerts").json()["count"], 0)
        self.assertEqual(self.client.get("/api/alerts?status=resolved").json()["count"], 1)
        self.assertEqual(self.put(f"/api/alerts/{self.alert.id}/resolve", {}).status_code, 409)

    def test_resolve_requires_permission(self):
        self.login(self.nobody)
        self.assertEqual(self.put(f"/api/alerts/{self.alert.id}/resolve", {}).status_code, 403)

    def test_statistics_volume(self):
        data = self.client.get("/api/statistics").json()
        self.assertEqual(data["totals"], {"activations": 1, "total_duration_s": 300,
                                          "total_volume_l": 20.0})
        z1 = next(z for z in data["zones"] if z["zone"] == "Z01")
        self.assertEqual(z1["readings"], 7)
        self.assertEqual(z1["total_volume_l"], 20.0)
        self.assertEqual(data["water_by_day"][0]["total_l"], 20.0)
        self.assertEqual(self.client.get("/api/statistics?zone=Z02").json()["totals"]["total_volume_l"], 0)

    def test_device_status_and_dashboard(self):
        self.online()
        dev = self.client.get("/api/device/status").json()
        self.assertEqual((dev["device_id"], dev["status"]), ("ESP32_FARM_01", "ONLINE"))
        dash = self.client.get("/api/dashboard").json()
        self.assertEqual(dash["kpis"]["zones_total"], 5)
        self.assertEqual(dash["kpis"]["open_alerts"], 1)
        self.assertEqual(dash["kpis"]["water_today_l"] >= 0, True)
        self.assertEqual(len(dash["zones"]), 5)
        self.assertEqual(dash["latest_alerts"][0]["zone"], "Z01")
