"""PWA : manifeste, service worker, page hors ligne et balises du gabarit."""

from django.contrib.auth.models import Group, User
from django.contrib.staticfiles import finders
from django.test import TestCase
from django.urls import reverse


class PwaTests(TestCase):
    def test_manifest(self):
        resp = self.client.get(reverse("pwa-manifest"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/manifest+json")
        data = resp.json()
        self.assertEqual(data["display"], "standalone")
        self.assertEqual(data["start_url"], "/")
        sizes = {(i["sizes"], i["purpose"]) for i in data["icons"]}
        self.assertTrue({("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")} <= sizes)
        for icon in data["icons"]:                       # chaque icône existe réellement
            self.assertTrue(finders.find(icon["src"].removeprefix("/static/")), icon["src"])

    def test_service_worker_root_scope_and_no_api_cache(self):
        resp = self.client.get(reverse("pwa-sw"))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp["Content-Type"].startswith("application/javascript"))
        self.assertIn("no-cache", resp["Cache-Control"])
        body = resp.content.decode()
        self.assertIn('"/offline/"', body)
        self.assertIn('startsWith("/api/")', body)        # l'API n'est jamais mise en cache

    def test_offline_page_public(self):
        resp = self.client.get(reverse("pwa-offline"))
        self.assertContains(resp, "hors ligne")

    def test_pages_link_manifest(self):
        self.assertContains(self.client.get(reverse("login")), 'rel="manifest"')
        user = User.objects.create_user("farmer", password="x")
        user.groups.add(Group.objects.get(name="Agriculteur"))
        self.client.force_login(user)
        resp = self.client.get(reverse("dashboard"))
        self.assertContains(resp, 'rel="manifest"')
        self.assertContains(resp, "irrigation/js/pwa.js")
        self.assertContains(resp, 'name="theme-color"')
