from django.contrib import admin

from .models import Alert, Device, IrrigationEvent, SensorReading, Zone

admin.site.site_header = "Smart Irrigation System — Administration"
admin.site.site_title = "Smart Irrigation"
admin.site.index_title = "Supervision des 5 zones"


@admin.register(Zone)
class ZoneAdmin(admin.ModelAdmin):
    list_display = ("code", "crop_name", "min_threshold", "target_threshold", "mode",
                    "flow_rate", "max_duration", "pump_state", "moisture_state",
                    "last_moisture", "pending_command")
    list_filter = ("mode", "pump_state", "moisture_state")
    readonly_fields = ("pump_state", "moisture_state", "last_moisture", "pending_command",
                       "pending_cmd_id", "pending_since", "updated_at")
    fieldsets = (
        ("Culture", {"fields": ("code", "crop_name")}),
        ("Configuration", {"fields": ("min_threshold", "target_threshold", "mode",
                                      "flow_rate", "max_duration")}),
        ("État temps réel (service MQTT)", {"fields": readonly_fields}),
    )


@admin.register(SensorReading)
class SensorReadingAdmin(admin.ModelAdmin):
    list_display = ("timestamp", "zone", "soil_moisture", "moisture_state", "pump_state",
                    "temperature", "air_humidity")
    list_filter = ("zone", "moisture_state")
    date_hierarchy = "timestamp"
    list_select_related = ("zone",)


@admin.register(IrrigationEvent)
class IrrigationEventAdmin(admin.ModelAdmin):
    list_display = ("zone", "start_time", "end_time", "duration_seconds", "water_volume",
                    "mode", "stop_reason", "triggered_by")
    list_filter = ("zone", "mode", "stop_reason")
    date_hierarchy = "start_time"
    list_select_related = ("zone", "triggered_by")


@admin.action(description="Marquer comme résolues")
def resolve_alerts(modeladmin, request, queryset):
    for alert in queryset.filter(is_resolved=False):
        alert.resolve(request.user)


@admin.register(Alert)
class AlertAdmin(admin.ModelAdmin):
    list_display = ("created_at", "severity", "alert_type", "zone", "device", "message",
                    "is_resolved", "resolved_by")
    list_filter = ("is_resolved", "severity", "alert_type", "zone")
    actions = [resolve_alerts]
    list_select_related = ("zone", "device", "resolved_by")


@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    list_display = ("device_id", "name", "status", "last_seen", "last_rssi",
                    "last_temperature", "last_air_humidity")
    readonly_fields = ("status", "last_seen", "last_rssi", "last_temperature",
                       "last_air_humidity")
