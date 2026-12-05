"""Routes du web service JSON (préfixe /api/), conformes à la conception §2.5."""

from django.urls import path

from . import api_views as v

urlpatterns = [
    path("zones", v.zones_list, name="api-zones"),
    path("zones/<str:code>", v.zone_detail, name="api-zone"),
    path("zones/<str:code>/thresholds", v.zone_thresholds, name="api-zone-thresholds"),
    path("zones/<str:code>/mode", v.zone_mode, name="api-zone-mode"),
    path("zones/<str:code>/irrigation", v.zone_irrigation, name="api-zone-irrigation"),
    path("readings", v.readings_list, name="api-readings"),
    path("readings/series", v.readings_series, name="api-readings-series"),
    path("readings/<int:pk>", v.reading_detail, name="api-reading"),
    path("irrigations", v.irrigations_list, name="api-irrigations"),
    path("alerts", v.alerts_list, name="api-alerts"),
    path("alerts/<int:pk>/resolve", v.alert_resolve, name="api-alert-resolve"),
    path("statistics", v.statistics, name="api-statistics"),
    path("device/status", v.device_status, name="api-device-status"),
    path("dashboard", v.dashboard, name="api-dashboard"),
    path("emergency-stop", v.emergency_stop, name="api-emergency-stop"),
]
