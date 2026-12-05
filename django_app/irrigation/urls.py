from django.urls import path

from . import pwa, views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    # PWA (servis à la racine pour couvrir toute l'application)
    path("manifest.webmanifest", pwa.manifest, name="pwa-manifest"),
    path("sw.js", pwa.service_worker, name="pwa-sw"),
    path("offline/", pwa.offline, name="pwa-offline"),
    path("zones/", views.zones, name="zones"),
    path("historique/", views.history, name="history"),
    path("configuration/", views.configuration, name="configuration"),
    path("configuration/alertes/<int:pk>/resoudre/", views.alert_resolve, name="alert-resolve"),
    path("configuration/alertes/tout-resoudre/", views.alerts_resolve_all, name="alerts-resolve-all"),
]
