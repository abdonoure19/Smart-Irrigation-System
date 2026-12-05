"""
Smart Irrigation System - Modèles (conception §1.4 et §2.4).

5 tables : zones, sensor_readings, irrigation_events, alerts, devices.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

PERCENT = [MinValueValidator(0.0), MaxValueValidator(100.0)]


class PumpState(models.TextChoices):
    ON = "ON", "ON"
    OFF = "OFF", "OFF"


class ZoneMode(models.TextChoices):
    AUTO = "AUTO", "Automatique"
    MANUAL = "MANUAL", "Manuel"


class MoistureState(models.TextChoices):
    """États de l'hystérésis (conception §2.4, figure 3)."""
    CRITICAL = "CRITICAL", "Critique (≤ seuil min)"
    MONITORING = "MONITORING", "Surveillance (entre seuils)"
    NORMAL = "NORMAL", "Normal (≥ seuil cible)"


# =============================================================================
#  1. Zone
# =============================================================================
class Zone(models.Model):
    code = models.CharField("identifiant", max_length=3, unique=True)        # Z01..Z05
    crop_name = models.CharField("culture", max_length=60)
    min_threshold = models.FloatField("seuil minimum (%)", validators=PERCENT)
    target_threshold = models.FloatField("seuil cible (%)", validators=PERCENT)
    mode = models.CharField(max_length=6, choices=ZoneMode.choices, default=ZoneMode.AUTO)
    flow_rate = models.FloatField(
        "débit (L/min)", default=4.0,
        validators=[MinValueValidator(0.1), MaxValueValidator(100.0)])
    max_duration = models.PositiveIntegerField(
        "durée max d'irrigation (min)", default=10,
        validators=[MinValueValidator(1), MaxValueValidator(240)])

    # État courant (mis à jour par le service MQTT)
    pump_state = models.CharField(
        "état pompe confirmé", max_length=3, choices=PumpState.choices, default=PumpState.OFF)
    moisture_state = models.CharField(
        max_length=10, choices=MoistureState.choices, blank=True, default="")
    last_moisture = models.FloatField("dernière humidité (%)", null=True, blank=True)

    # Commande en attente de confirmation sur farm/zone/Z0x/state
    pending_command = models.CharField(
        max_length=3, choices=PumpState.choices, blank=True, default="")
    pending_cmd_id = models.CharField(max_length=40, blank=True, default="")
    pending_since = models.DateTimeField(null=True, blank=True)
    pending_reason = models.CharField(max_length=16, blank=True, default="")   # motif d'arrêt
    pending_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name="+")

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "zones"
        ordering = ["code"]
        verbose_name = "zone"
        permissions = [
            ("control_zone", "Piloter les pompes et changer le mode AUTO/MANUAL"),
            ("configure_zone", "Modifier seuils, débit et durée maximale"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(min_threshold__lt=F("target_threshold")),
                name="zone_min_lt_target",
            ),
        ]

    def __str__(self):
        return f"{self.code} — {self.crop_name}"

    def clean(self):
        if (self.min_threshold is not None and self.target_threshold is not None
                and self.min_threshold >= self.target_threshold):
            raise ValidationError(
                {"target_threshold": "Le seuil cible doit être strictement supérieur au seuil minimum."})

    @property
    def is_pending(self):
        return bool(self.pending_command)

    def classify(self, moisture):
        """Classe une mesure d'humidité selon les deux seuils (hystérésis)."""
        if moisture <= self.min_threshold:
            return MoistureState.CRITICAL
        if moisture >= self.target_threshold:
            return MoistureState.NORMAL
        return MoistureState.MONITORING


# =============================================================================
#  2. SensorReading
# =============================================================================
class SensorReading(models.Model):
    zone = models.ForeignKey(Zone, on_delete=models.CASCADE, related_name="readings")
    soil_moisture = models.FloatField("humidité du sol (%)", validators=PERCENT)
    temperature = models.FloatField("température (°C)", null=True, blank=True)
    air_humidity = models.FloatField("humidité de l'air (%)", null=True, blank=True,
                                     validators=PERCENT)
    moisture_state = models.CharField(max_length=10, choices=MoistureState.choices, blank=True)
    pump_state = models.CharField(max_length=3, choices=PumpState.choices, blank=True)
    timestamp = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        db_table = "sensor_readings"
        ordering = ["-timestamp"]
        verbose_name = "mesure"
        indexes = [models.Index(fields=["zone", "timestamp"])]

    def __str__(self):
        return f"{self.zone.code} {self.soil_moisture}% @ {self.timestamp:%Y-%m-%d %H:%M:%S}"


# =============================================================================
#  3. IrrigationEvent
# =============================================================================
class IrrigationEvent(models.Model):
    class StopReason(models.TextChoices):
        TARGET_REACHED = "TARGET_REACHED", "Seuil cible atteint"
        MANUAL = "MANUAL", "Arrêt manuel"
        MAX_DURATION = "MAX_DURATION", "Durée maximale dépassée"
        DEVICE_OFFLINE = "DEVICE_OFFLINE", "ESP32 hors ligne"
        EMERGENCY = "EMERGENCY", "Arrêt d'urgence"
        INVALID_DATA = "INVALID_DATA", "Donnée capteur invalide"
        DEVICE = "DEVICE", "Arrêt signalé par l'ESP32"

    zone = models.ForeignKey(Zone, on_delete=models.CASCADE, related_name="irrigations")
    start_time = models.DateTimeField(default=timezone.now, db_index=True)
    end_time = models.DateTimeField(null=True, blank=True)
    duration_seconds = models.PositiveIntegerField(null=True, blank=True)
    water_volume = models.FloatField("volume estimé (L)", null=True, blank=True)
    mode = models.CharField(max_length=6, choices=ZoneMode.choices)
    flow_rate = models.FloatField("débit appliqué (L/min)")
    stop_reason = models.CharField(max_length=16, choices=StopReason.choices, blank=True)
    triggered_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                     null=True, blank=True, related_name="+")

    class Meta:
        db_table = "irrigation_events"
        ordering = ["-start_time"]
        verbose_name = "irrigation"

    def __str__(self):
        return f"{self.zone.code} {self.start_time:%Y-%m-%d %H:%M} ({self.mode})"

    @property
    def is_active(self):
        return self.end_time is None

    @staticmethod
    def estimate_volume(flow_rate_l_min, duration_seconds):
        """V = Q × t  (Q en L/min, t en secondes => V en litres)."""
        return round(flow_rate_l_min * duration_seconds / 60.0, 2)

    def close(self, reason, end_time=None):
        self.end_time = end_time or timezone.now()
        self.duration_seconds = max(0, int((self.end_time - self.start_time).total_seconds()))
        self.water_volume = self.estimate_volume(self.flow_rate, self.duration_seconds)
        self.stop_reason = reason
        self.save(update_fields=["end_time", "duration_seconds", "water_volume", "stop_reason"])


# =============================================================================
#  4. Alert
# =============================================================================
class Alert(models.Model):
    class Type(models.TextChoices):
        CRITICAL_MOISTURE = "CRITICAL_MOISTURE", "Humidité critique"
        HIGH_TEMPERATURE = "HIGH_TEMPERATURE", "Température élevée"
        SENSOR_ERROR = "SENSOR_ERROR", "Capteur indisponible"
        INVALID_DATA = "INVALID_DATA", "Donnée invalide"
        MAX_DURATION = "MAX_DURATION", "Durée maximale dépassée"
        DEVICE_OFFLINE = "DEVICE_OFFLINE", "ESP32 déconnecté"
        COMMAND_TIMEOUT = "COMMAND_TIMEOUT", "Commande non confirmée"
        COMMAND_REJECTED = "COMMAND_REJECTED", "Commande rejetée"
        EMERGENCY_STOP = "EMERGENCY_STOP", "Arrêt d'urgence"

    class Severity(models.TextChoices):
        INFO = "INFO", "Information"
        WARNING = "WARNING", "Avertissement"
        CRITICAL = "CRITICAL", "Critique"

    zone = models.ForeignKey(Zone, on_delete=models.CASCADE, null=True, blank=True,
                             related_name="alerts")
    device = models.ForeignKey("Device", on_delete=models.CASCADE, null=True, blank=True,
                               related_name="alerts")
    alert_type = models.CharField("type", max_length=20, choices=Type.choices)
    severity = models.CharField("sévérité", max_length=8, choices=Severity.choices,
                                default=Severity.WARNING)
    message = models.CharField(max_length=255)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    is_resolved = models.BooleanField("résolue", default=False, db_index=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name="+")

    class Meta:
        db_table = "alerts"
        ordering = ["is_resolved", "-created_at"]
        verbose_name = "alerte"

    def __str__(self):
        target = self.zone.code if self.zone_id else (self.device.device_id if self.device_id else "-")
        return f"[{self.severity}] {self.get_alert_type_display()} ({target})"

    def resolve(self, user=None):
        self.is_resolved = True
        self.resolved_at = timezone.now()
        self.resolved_by = user
        self.save(update_fields=["is_resolved", "resolved_at", "resolved_by"])


# =============================================================================
#  5. Device
# =============================================================================
class Device(models.Model):
    class Status(models.TextChoices):
        ONLINE = "ONLINE", "En ligne"
        OFFLINE = "OFFLINE", "Hors ligne"

    device_id = models.CharField(max_length=40, unique=True)          # ESP32_FARM_01
    name = models.CharField(max_length=80, blank=True)
    status = models.CharField(max_length=7, choices=Status.choices, default=Status.OFFLINE)
    last_seen = models.DateTimeField(null=True, blank=True)
    last_rssi = models.IntegerField("RSSI Wi-Fi (dBm)", null=True, blank=True)
    last_temperature = models.FloatField(null=True, blank=True)
    last_air_humidity = models.FloatField(null=True, blank=True)

    class Meta:
        db_table = "devices"
        verbose_name = "équipement"

    def __str__(self):
        return f"{self.device_id} ({self.status})"

    @property
    def is_online(self):
        return self.status == self.Status.ONLINE
