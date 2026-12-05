"""Phase 7 : historique (séries, irrigations) et configuration (formset, alertes)."""

from datetime import timedelta

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from irrigation.models import Alert, IrrigationEvent, SensorReading, Zone
from irrigation.roles import ADMIN_GROUP, FARMER_GROUP


def formset_data(**overrides):
    """Données POST du formset avec les valeurs actuelles, surchargées par zone."""
    data = {"form-TOTAL_FORMS": "5", "form-INITIAL_FORMS": "5",
            "form-MIN_NUM_FORMS": "0", "form-MAX_NUM_FORMS": "1000"}
    for i, z in enumerate(Zone.objects.order_by("code")):
        values = {"id": z.pk, "crop_name": z.crop_name, "min_threshold": z.min_threshold,
                  "target_threshold": z.target_threshold, "flow_rate": z.flow_rate,
                  "max_duration": z.max_duration}
        values.update(overrides.get(z.code, {}))
        for k, v in values.items():
            data[f"form-{i}-{k}"] = v
    return data


class Phase7Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("admin7")
        cls.admin.groups.add(Group.objects.get(name=ADMIN_GROUP))
        cls.farmer = User.objects.create_user("agri7")
        cls.farmer.groups.add(Group.objects.get(name=FARMER_GROUP))


class SeriesApiTests(Phase7Base):
    def setUp(self):
        self.client.force_login(self.farmer)
        now = timezone.now()
        z1, z2 = Zone.objects.get(code="Z01"), Zone.objects.get(code="Z02")
        for i in range(120):                                 # 10 min, une mesure / 5 s
            ts = now - timedelta(seconds=5 * i)
            SensorReading.objects.create(zone=z1, soil_moisture=30, temperature=20 + (i % 2) * 2,
                                         air_humidity=50, timestamp=ts)
            SensorReading.objects.create(zone=z2, soil_moisture=60, timestamp=ts)

    def test_series_aggregated(self):
        data = self.client.get("/api/readings/series?hours=1").json()
        self.assertGreaterEqual(data["bucket_s"], 13)       # 3600 s / 300 points
        self.assertEqual(set(data["soil"]), {"Z01", "Z02"})
        self.assertLessEqual(len(data["soil"]["Z01"]), 300)
        self.assertTrue(all(v == 30 for _, v in data["soil"]["Z01"]))
        temps = [v for _, v in data["temperature"] if v is not None]
        self.assertTrue(all(20 <= v <= 22 for v in temps))
        ts = [t for t, _ in data["soil"]["Z01"]]
        self.assertEqual(ts, sorted(ts))

    def test_series_zone_filter_and_bucket(self):
        data = self.client.get("/api/readings/series?hours=1&zone=Z02&bucket=60").json()
        self.assertEqual(list(data["soil"]), ["Z02"])
        self.assertEqual(data["bucket_s"], 60)
        self.assertLessEqual(len(data["soil"]["Z02"]), 12)

    def test_irrigations_list(self):
        z = Zone.objects.get(code="Z03")
        start = timezone.now() - timedelta(minutes=20)
        done = IrrigationEvent.objects.create(zone=z, mode="MANUAL", flow_rate=4, start_time=start,
                                              triggered_by=self.farmer)
        done.close("MANUAL", end_time=start + timedelta(minutes=5))
        IrrigationEvent.objects.create(zone=z, mode="AUTO", flow_rate=4,
                                       start_time=timezone.now() - timedelta(seconds=90))
        data = self.client.get("/api/irrigations?zone=Z03").json()
        self.assertEqual(data["count"], 2)
        active, finished = data["irrigations"]
        self.assertTrue(active["is_active"])
        self.assertAlmostEqual(active["volume_l"], 6.0, delta=0.2)    # 4 L/min × 1,5 min
        self.assertEqual((finished["volume_l"], finished["stop_reason"], finished["triggered_by"]),
                         (20.0, "Arrêt manuel", "agri7"))


class HistoryPageTests(Phase7Base):
    def test_history_page(self):
        self.client.force_login(self.farmer)
        resp = self.client.get(reverse("history"))
        self.assertContains(resp, 'id="chart-soil"')
        self.assertContains(resp, "chart.umd.min.js")
        self.assertContains(resp, 'id="sis-zones"')
        self.assertContains(resp, "Pommes de terre")


class ConfigurationTests(Phase7Base):
    def test_admin_updates_zone(self):
        self.client.force_login(self.admin)
        resp = self.client.post(reverse("configuration"),
                                formset_data(Z01={"min_threshold": 35, "target_threshold": 52,
                                                  "flow_rate": 6, "max_duration": 15}), follow=True)
        self.assertContains(resp, "Configuration enregistrée pour : Z01")
        z = Zone.objects.get(code="Z01")
        self.assertEqual((z.min_threshold, z.target_threshold, z.flow_rate, z.max_duration),
                         (35, 52, 6, 15))

    def test_invalid_thresholds_rejected(self):
        self.client.force_login(self.admin)
        resp = self.client.post(reverse("configuration"),
                                formset_data(Z02={"min_threshold": 70}, Z03={"max_duration": 0}))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Configuration refusée")
        self.assertContains(resp, "strictement supérieur")
        self.assertEqual(Zone.objects.get(code="Z02").min_threshold, 35)
        self.assertEqual(Zone.objects.get(code="Z03").max_duration, 10)

    def test_farmer_cannot_configure(self):
        self.client.force_login(self.farmer)
        resp = self.client.get(reverse("configuration"))
        self.assertContains(resp, "Lecture seule")
        self.assertNotContains(resp, "Enregistrer la configuration")
        self.client.post(reverse("configuration"), formset_data(Z01={"min_threshold": 10}))
        self.assertEqual(Zone.objects.get(code="Z01").min_threshold, 40)

    def test_resolve_alerts(self):
        z = Zone.objects.get(code="Z01")
        a1 = Alert.objects.create(alert_type="MAX_DURATION", severity="CRITICAL", message="m1", zone=z)
        Alert.objects.create(alert_type="HIGH_TEMPERATURE", severity="WARNING", message="m2")
        self.client.force_login(self.farmer)
        self.assertContains(self.client.get(reverse("configuration")), "m1")
        self.client.post(reverse("alert-resolve", args=[a1.pk]))
        a1.refresh_from_db()
        self.assertTrue(a1.is_resolved)
        self.assertEqual(a1.resolved_by, self.farmer)
        self.client.post(reverse("alerts-resolve-all"))
        self.assertFalse(Alert.objects.filter(is_resolved=False).exists())
        self.assertEqual(self.client.get(reverse("alert-resolve", args=[a1.pk])).status_code, 405)

    def test_resolve_requires_permission(self):
        viewer = User.objects.create_user("lecteur7")
        a = Alert.objects.create(alert_type="SENSOR_ERROR", severity="WARNING", message="x")
        self.client.force_login(viewer)
        self.assertEqual(self.client.post(reverse("alert-resolve", args=[a.pk])).status_code, 403)
