"""Phase 3 : modèles, données initiales, rôles et authentification."""

from datetime import timedelta

from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from irrigation.models import Alert, Device, IrrigationEvent, MoistureState, Zone
from irrigation.roles import ADMIN_GROUP, FARMER_GROUP


class SeedDataTests(TestCase):
    def test_five_zones_seeded(self):
        expected = {
            "Z01": ("Tomates", 40, 55), "Z02": ("Pommes de terre", 35, 50),
            "Z03": ("Poivrons", 45, 60), "Z04": ("Carottes", 30, 45),
            "Z05": ("Fraises", 50, 65),
        }
        zones = {z.code: z for z in Zone.objects.all()}
        self.assertEqual(set(zones), set(expected))
        for code, (crop, mn, tg) in expected.items():
            z = zones[code]
            self.assertEqual((z.crop_name, z.min_threshold, z.target_threshold), (crop, mn, tg))
            self.assertEqual((z.mode, z.pump_state, z.flow_rate, z.max_duration),
                             ("AUTO", "OFF", 4.0, 10))

    def test_device_seeded_offline(self):
        d = Device.objects.get(device_id="ESP32_FARM_01")
        self.assertEqual(d.status, "OFFLINE")

    def test_table_names_match_conception(self):
        names = {m._meta.db_table for m in (Zone, Device, IrrigationEvent, Alert)}
        names.add("sensor_readings")
        self.assertEqual(names, {"zones", "sensor_readings", "irrigation_events",
                                 "alerts", "devices"})


class ZoneRulesTests(TestCase):
    def test_classify_hysteresis_states(self):
        z = Zone.objects.get(code="Z01")             # 40 / 55
        self.assertEqual(z.classify(20), MoistureState.CRITICAL)
        self.assertEqual(z.classify(40), MoistureState.CRITICAL)
        self.assertEqual(z.classify(47), MoistureState.MONITORING)
        self.assertEqual(z.classify(55), MoistureState.NORMAL)

    def test_min_must_be_lower_than_target(self):
        z = Zone.objects.get(code="Z02")
        z.min_threshold, z.target_threshold = 60, 50
        with self.assertRaises(ValidationError):
            z.full_clean()
        with self.assertRaises(IntegrityError), transaction.atomic():
            z.save()                                  # contrainte SQL CHECK

    def test_irrigation_volume_v_equals_q_times_t(self):
        z = Zone.objects.get(code="Z01")
        start = timezone.now() - timedelta(minutes=5)
        ev = IrrigationEvent.objects.create(zone=z, mode="AUTO", flow_rate=4.0, start_time=start)
        ev.close("TARGET_REACHED", end_time=start + timedelta(minutes=5))
        self.assertEqual(ev.duration_seconds, 300)
        self.assertEqual(ev.water_volume, 20.0)       # 4 L/min × 5 min = 20 L


class RolesAndAuthTests(TestCase):
    def test_groups_created_with_permissions(self):
        admin = Group.objects.get(name=ADMIN_GROUP)
        farmer = Group.objects.get(name=FARMER_GROUP)
        farmer_codes = set(farmer.permissions.values_list("codename", flat=True))
        self.assertIn("control_zone", farmer_codes)
        self.assertIn("change_alert", farmer_codes)
        self.assertNotIn("configure_zone", farmer_codes)
        self.assertTrue(admin.permissions.filter(codename="configure_zone").exists())

    def test_dashboard_requires_login(self):
        resp = self.client.get(reverse("dashboard"))
        self.assertRedirects(resp, reverse("login") + "?next=/")

    def test_farmer_can_login_and_see_zones(self):
        u = User.objects.create_user("agri_test", password="Test-pass-2026!")
        u.groups.add(Group.objects.get(name=FARMER_GROUP))
        self.assertTrue(u.has_perm("irrigation.control_zone"))
        self.assertFalse(u.has_perm("irrigation.configure_zone"))
        self.client.login(username="agri_test", password="Test-pass-2026!")
        resp = self.client.get(reverse("dashboard"))
        self.assertContains(resp, "Agriculteur")
        # les zones sont chargées en AJAX depuis l'API (Phase 6)
        self.assertContains(self.client.get("/api/zones"), "Pommes de terre")
