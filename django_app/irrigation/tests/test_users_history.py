"""Gestion des utilisateurs et génération de l'historique."""

from io import StringIO

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from irrigation.models import IrrigationEvent, SensorReading
from irrigation.roles import ADMIN_GROUP, FARMER_GROUP

PWD = "Irrig-2026-ok!"


class UserManagementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("chef", password="x")
        cls.admin.groups.add(Group.objects.get(name=ADMIN_GROUP))
        cls.farmer = User.objects.create_user("agri", password="x")
        cls.farmer.groups.add(Group.objects.get(name=FARMER_GROUP))

    def test_reserved_to_admin(self):
        self.client.force_login(self.farmer)
        self.assertEqual(self.client.get(reverse("users")).status_code, 403)
        self.assertEqual(self.client.post(reverse("user-create"), {}).status_code, 403)
        self.assertNotContains(self.client.get(reverse("dashboard")), 'href="/utilisateurs/"')

    def test_admin_page_and_link(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("users"))
        self.assertContains(resp, "Nouvel utilisateur")
        self.assertContains(resp, 'href="/utilisateurs/"')

    def test_create_with_role(self):
        self.client.force_login(self.admin)
        resp = self.client.post(reverse("user-create"), {
            "username": "nouveau", "first_name": "Ali", "email": "a@b.dz", "role": ADMIN_GROUP,
            "password1": PWD, "password2": PWD})
        self.assertRedirects(resp, reverse("users"))
        u = User.objects.get(username="nouveau")
        self.assertTrue(u.check_password(PWD))
        self.assertEqual([g.name for g in u.groups.all()], [ADMIN_GROUP])
        self.assertTrue(u.has_perm("irrigation.configure_zone"))

    def test_create_rejects_bad_input(self):
        self.client.force_login(self.admin)
        resp = self.client.post(reverse("user-create"), {
            "username": "agri", "role": FARMER_GROUP, "password1": "123", "password2": "124"})
        self.assertEqual(resp.status_code, 400)
        self.assertContains(resp, "déjà utilisé", status_code=400)
        self.assertContains(resp, "ne correspondent pas", status_code=400)

    def test_edit_role_status_password(self):
        self.client.force_login(self.admin)
        resp = self.client.post(reverse("user-edit", args=[self.farmer.pk]), {
            "role": ADMIN_GROUP, "password1": PWD, "password2": PWD})          # is_active absent = désactivé
        self.assertRedirects(resp, reverse("users"))
        self.farmer.refresh_from_db()
        self.assertFalse(self.farmer.is_active)
        self.assertTrue(self.farmer.check_password(PWD))
        self.assertEqual(self.farmer.groups.get().name, ADMIN_GROUP)

    def test_admin_cannot_lock_himself(self):
        self.client.force_login(self.admin)
        resp = self.client.post(reverse("user-edit", args=[self.admin.pk]), {"role": FARMER_GROUP})
        self.assertEqual(resp.status_code, 400)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertEqual(self.admin.groups.get().name, ADMIN_GROUP)


class SeedHistoryTests(TestCase):
    def test_generates_month_and_respects_if_empty(self):
        call_command("seed_history", days=31, step=30, stdout=StringIO())
        n = SensorReading.objects.count()
        self.assertGreater(n, 5 * 31 * 40)
        span = SensorReading.objects.latest("timestamp").timestamp - SensorReading.objects.earliest("timestamp").timestamp
        self.assertGreaterEqual(span.days, 30)
        events = IrrigationEvent.objects.all()
        self.assertTrue(events.exists())
        for e in events[:50]:                                   # V = Q × t
            self.assertAlmostEqual(e.water_volume, e.flow_rate * e.duration_seconds / 60, places=1)
        call_command("seed_history", if_empty=True, stdout=StringIO())
        self.assertEqual(SensorReading.objects.count(), n)
