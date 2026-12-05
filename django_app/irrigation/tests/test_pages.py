"""Phase 6 : pages Dashboard et Gestion des zones."""

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from irrigation.roles import ADMIN_GROUP, FARMER_GROUP


class PageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.farmer = User.objects.create_user("agri_p", password="x")
        cls.farmer.groups.add(Group.objects.get(name=FARMER_GROUP))
        cls.viewer = User.objects.create_user("lecteur_p", password="x")
        cls.admin = User.objects.create_user("admin_p", password="x", is_staff=True)
        cls.admin.groups.add(Group.objects.get(name=ADMIN_GROUP))

    def test_pages_require_login(self):
        for name in ("dashboard", "zones"):
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 302)
            self.assertIn("/login/", resp["Location"])

    def test_dashboard_page(self):
        self.client.force_login(self.farmer)
        resp = self.client.get(reverse("dashboard"))
        self.assertContains(resp, 'id="kpis"')
        self.assertContains(resp, "irrigation/js/dashboard.js")
        self.assertContains(resp, "irrigation/js/sis.js")
        self.assertContains(resp, "canResolve: true")
        self.assertContains(resp, 'id="btn-emergency"')
        self.assertNotContains(resp, "Administration")          # pas staff

    def test_zones_page_controls_by_permission(self):
        self.client.force_login(self.farmer)
        resp = self.client.get(reverse("zones"))
        self.assertContains(resp, "canControl: true")
        self.assertContains(resp, "irrigation/js/zones.js")

        self.client.force_login(self.viewer)                    # aucun rôle
        resp = self.client.get(reverse("zones"))
        self.assertContains(resp, "canControl: false")
        self.assertContains(resp, "Consultation seule")
        self.assertNotContains(resp, 'id="btn-emergency"')

    def test_sidebar_has_no_admin_module(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("dashboard"))
        self.assertNotContains(resp, 'class="side-link" href="/admin/"')

    def test_static_files_resolved(self):
        from django.contrib.staticfiles import finders
        for f in ("irrigation/js/sis.js", "irrigation/js/dashboard.js",
                  "irrigation/js/zones.js", "irrigation/css/app.css"):
            self.assertIsNotNone(finders.find(f), f)
