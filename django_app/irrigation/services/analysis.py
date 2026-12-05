"""
Composant d'analyse (conception §1.6, §2.2) - Smart Irrigation System.

- validation des données reçues (rejet des valeurs invalides) ;
- hystérésis à 3 états par zone en mode AUTO :
      humidité <= seuil min   -> CRITICAL   -> pompe ON
      seuil min < h < cible   -> MONITORING -> état conservé
      humidité >= seuil cible -> NORMAL     -> pompe OFF
- commandes confirmées : une commande n'est validée qu'à la réception de
  farm/zone/Z0x/state portant le même cmd_id ;
- journal des irrigations avec volume estimé V = Q x t ;
- protections transversales : ESP32 OFFLINE, mesure invalide, durée max,
  commande non confirmée, arrêt d'urgence -> pompe OFF + alerte.

Les fonctions reçoivent un « publisher » : publish(suffix, payload, qos, retain)
où suffix est un topic canonique (ex. "farm/zone/Z01/command"). Le service
run_mqtt fournit le client Paho ; les tests fournissent un faux publisher.
"""

import json
import logging
import math
import uuid
from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from ..models import (Alert, Device, IrrigationEvent, MoistureState, PumpState,
                      SensorReading, Zone, ZoneMode)
from .mqtt_client import command_topic

log = logging.getLogger("irrigation.analysis")

ON, OFF = PumpState.ON, PumpState.OFF
StopReason = IrrigationEvent.StopReason
AT = Alert.Type
SEV = Alert.Severity


def cfg():
    return settings.IRRIGATION


class InvalidPayload(Exception):
    """Message MQTT inexploitable (rejeté)."""


# =============================================================================
#  Outils
# =============================================================================
def _is_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def parse_json(payload):
    if isinstance(payload, (bytes, bytearray)):
        try:
            payload = payload.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise InvalidPayload("encodage non UTF-8") from exc
    try:
        data = json.loads(payload)
    except ValueError as exc:
        raise InvalidPayload("JSON invalide") from exc
    if not isinstance(data, dict):
        raise InvalidPayload("objet JSON attendu")
    return data


def get_device():
    device, _ = Device.objects.get_or_create(
        device_id=cfg()["DEVICE_ID"], defaults={"name": "ESP32 (auto-créé)"})
    return device


def raise_alert(alert_type, severity, message, zone=None, device=None):
    """Crée une alerte, sauf si la même alerte est déjà ouverte (anti-doublon)."""
    existing = Alert.objects.filter(alert_type=alert_type, zone=zone, device=device,
                                    is_resolved=False).first()
    if existing:
        return existing, False
    alert = Alert.objects.create(alert_type=alert_type, severity=severity,
                                 message=message[:255], zone=zone, device=device)
    log.warning("ALERTE [%s] %s : %s", severity, alert_type, message)
    return alert, True


def has_open_alert(zone, alert_type):
    return Alert.objects.filter(zone=zone, alert_type=alert_type, is_resolved=False).exists()


def _clear_pending(zone):
    zone.pending_command = ""
    zone.pending_cmd_id = ""
    zone.pending_since = None
    zone.pending_reason = ""
    zone.pending_by = None


PENDING_FIELDS = ["pending_command", "pending_cmd_id", "pending_since",
                  "pending_reason", "pending_by", "updated_at"]


def _mark_seen(device, now, rssi=None, temperature=None, air_humidity=None, climate=False):
    """Toute donnée reçue de l'ESP32 prouve qu'il est en ligne."""
    fields = ["last_seen"]
    device.last_seen = now
    if device.status != Device.Status.ONLINE:
        device.status = Device.Status.ONLINE
        fields.append("status")
        log.info("ESP32 %s : ONLINE", device.device_id)
    if rssi is not None:
        device.last_rssi = rssi
        fields.append("last_rssi")
    if climate:
        device.last_temperature = temperature
        device.last_air_humidity = air_humidity
        fields += ["last_temperature", "last_air_humidity"]
    device.save(update_fields=fields)


# =============================================================================
#  Validation de la télémétrie
# =============================================================================
def validate_telemetry(data, zone_codes):
    """Retourne un dict normalisé ; lève InvalidPayload si le message entier
    est inexploitable. Les erreurs par zone / climat sont signalées sans
    rejeter les autres valeurs valides."""
    c = cfg()
    if data.get("device_id") != c["DEVICE_ID"]:
        raise InvalidPayload("device_id inconnu : %r" % data.get("device_id"))
    zones = data.get("zones")
    if not isinstance(zones, dict):
        raise InvalidPayload("champ 'zones' absent ou invalide")

    result = {"zones": {}, "zone_errors": {}, "climate_errors": [],
              "temperature": None, "air_humidity": None, "climate_missing": False,
              "rssi": data.get("rssi") if _is_number(data.get("rssi")) else None}

    lo, hi = c["SOIL_RANGE"]
    for code in zone_codes:
        entry = zones.get(code)
        value = entry.get("soil_moisture") if isinstance(entry, dict) else None
        if entry is None:
            result["zone_errors"][code] = "mesure absente"
        elif not _is_number(value):
            result["zone_errors"][code] = "valeur non numérique (%r)" % (value,)
        elif not lo <= value <= hi:
            result["zone_errors"][code] = "humidité hors plage (%s %%)" % value
        else:
            result["zones"][code] = round(float(value), 1)

    temp, hum = data.get("temperature"), data.get("air_humidity")
    if temp is None or hum is None:
        result["climate_missing"] = True
    t_lo, t_hi = c["TEMPERATURE_RANGE"]
    h_lo, h_hi = c["AIR_HUMIDITY_RANGE"]
    if temp is not None:
        if _is_number(temp) and t_lo <= temp <= t_hi:
            result["temperature"] = round(float(temp), 1)
        else:
            result["climate_errors"].append("température invalide (%r)" % (temp,))
    if hum is not None:
        if _is_number(hum) and h_lo <= hum <= h_hi:
            result["air_humidity"] = round(float(hum), 1)
        else:
            result["climate_errors"].append("humidité de l'air invalide (%r)" % (hum,))
    return result


# =============================================================================
#  Commandes
# =============================================================================
def send_command(zone, action, publish, *, reason="", user=None, now=None, device=None):
    """Publie une commande ON/OFF (QoS 1) et la met en attente de confirmation.

    Retourne (True, cmd_id) ou (False, message d'erreur).
    """
    now = now or timezone.now()
    device = device or get_device()
    if action not in (ON, OFF):
        return False, "action invalide"
    if action == ON and not device.is_online:
        return False, "ESP32 hors ligne : commande ON refusée"

    cmd_id = "%s-%d-%s" % (zone.code, int(now.timestamp()), uuid.uuid4().hex[:4])
    zone.pending_command = action
    zone.pending_cmd_id = cmd_id
    zone.pending_since = now
    zone.pending_reason = reason
    zone.pending_by = user
    zone.save(update_fields=PENDING_FIELDS)
    try:
        publish(command_topic(zone.code), json.dumps({"action": action, "cmd_id": cmd_id}), 1, False)
    except OSError as exc:
        _clear_pending(zone)
        zone.save(update_fields=PENDING_FIELDS)
        log.error("Publication impossible (%s) : %s", zone.code, exc)
        return False, "broker MQTT injoignable"
    log.info("CMD %s -> %s (cmd_id=%s, motif=%s)", zone.code, action, cmd_id, reason or "-")
    return True, cmd_id


def manual_command(zone, action, publish, user=None):
    """Commande de l'agriculteur : autorisée uniquement en mode MANUAL."""
    if zone.mode != ZoneMode.MANUAL:
        return False, "La zone %s est en mode AUTO : passez-la en MANUAL." % zone.code
    reason = StopReason.MANUAL if action == OFF else ""
    return send_command(zone, action, publish, reason=reason, user=user)


def set_mode(zone, mode):
    if mode not in ZoneMode.values:
        return False, "mode invalide"
    zone.mode = mode
    zone.save(update_fields=["mode", "updated_at"])
    log.info("MODE %s -> %s", zone.code, mode)
    return True, mode


def emergency_stop(publish, user=None, now=None):
    """Arrêt d'urgence : toutes les zones en MANUAL et pompes OFF."""
    now = now or timezone.now()
    device = get_device()
    stopped, failed = [], []
    for zone in Zone.objects.all():
        zone.mode = ZoneMode.MANUAL
        zone.save(update_fields=["mode", "updated_at"])
        if zone.pump_state == ON or zone.pending_command == ON:
            ok, _ = send_command(zone, OFF, publish, reason=StopReason.EMERGENCY, user=user,
                                 now=now, device=device)
            (stopped if ok else failed).append(zone.code)
    who = user.get_username() if user else "système"
    message = "Arrêt d'urgence déclenché par %s (OFF envoyé : %s)" % (who, ", ".join(stopped) or "aucune")
    if failed:
        message += " - ÉCHEC d'envoi : %s" % ", ".join(failed)
    Alert.objects.create(alert_type=AT.EMERGENCY_STOP, severity=SEV.CRITICAL, device=device,
                         message=message[:255])
    log.warning("ARRET D'URGENCE par %s : OFF %s, échecs %s", who, stopped, failed)
    return stopped, failed


# =============================================================================
#  État réel des pompes
# =============================================================================
def apply_pump_state(zone, pump, stop_reason, user, now):
    """Applique l'état confirmé et tient le journal des irrigations."""
    active = zone.irrigations.filter(end_time__isnull=True).first()
    if pump == ON and active is None:
        IrrigationEvent.objects.create(zone=zone, start_time=now, mode=zone.mode,
                                       flow_rate=zone.flow_rate, triggered_by=user)
    elif pump == OFF and active is not None:
        active.close(stop_reason or StopReason.DEVICE, end_time=now)
        log.info("IRRIGATION %s terminée : %ss, %.2f L (%s)", zone.code,
                 active.duration_seconds, active.water_volume, active.stop_reason)
    zone.pump_state = pump
    zone.save(update_fields=["pump_state"] + PENDING_FIELDS)


def process_state(zone_code, payload, now=None):
    """Traite farm/zone/Z0x/state (confirmation de l'ESP32)."""
    now = now or timezone.now()
    zone = Zone.objects.filter(code=zone_code).first()
    if zone is None:
        log.warning("state : zone inconnue %s", zone_code)
        return None
    if not payload:                       # message retained effacé
        return None
    try:
        data = parse_json(payload)
    except InvalidPayload as exc:
        log.warning("state %s rejeté : %s", zone_code, exc)
        return None
    pump, reason, cmd_id = data.get("pump"), data.get("reason"), data.get("cmd_id")
    if pump not in (ON, OFF):
        log.warning("state %s : pompe invalide %r", zone_code, pump)
        return None

    _mark_seen(get_device(), now)
    matches = bool(zone.pending_cmd_id) and cmd_id == zone.pending_cmd_id

    if reason == "INVALID_COMMAND":
        if matches:
            raise_alert(AT.COMMAND_REJECTED, SEV.WARNING,
                        "%s : commande %s rejetée par l'ESP32" % (zone.code, zone.pending_command),
                        zone=zone)
            _clear_pending(zone)
            zone.save(update_fields=PENDING_FIELDS)
        return "rejected"

    stop_reason, user, outcome = StopReason.DEVICE, None, "sync"
    if matches:
        if pump == zone.pending_command:
            outcome = "confirmed"
            user = zone.pending_by
            stop_reason = zone.pending_reason or StopReason.MANUAL
            log.info("CONFIRMATION %s : %s (cmd_id=%s)", zone.code, pump, cmd_id)
        else:
            outcome = "mismatch"
            raise_alert(AT.COMMAND_REJECTED, SEV.WARNING,
                        "%s : %s demandé, état réel %s" % (zone.code, zone.pending_command, pump),
                        zone=zone)
        _clear_pending(zone)
    elif reason == "HARD_MAX":
        stop_reason = StopReason.MAX_DURATION
        raise_alert(AT.MAX_DURATION, SEV.CRITICAL,
                    "%s : coupure de sécurité locale de l'ESP32 (durée max)" % zone.code, zone=zone)

    apply_pump_state(zone, pump, stop_reason, user, now)
    return outcome


# =============================================================================
#  Télémétrie + hystérésis
# =============================================================================
def decide(state):
    """Règle d'hystérésis : action souhaitée, ou None pour garder l'état."""
    return {MoistureState.CRITICAL: ON, MoistureState.NORMAL: OFF}.get(state)


def apply_hysteresis(zone, state, publish, now, device):
    desired = decide(state)
    if desired is None:
        return None                                    # MONITORING : garder l'état
    current = zone.pending_command or zone.pump_state
    if desired == current:
        return None
    if desired == ON and has_open_alert(zone, AT.MAX_DURATION):
        return None            # verrou : alerte durée max à résoudre avant de relancer
    reason = StopReason.TARGET_REACHED if desired == OFF else ""
    ok, _ = send_command(zone, desired, publish, reason=reason, now=now, device=device)
    return desired if ok else None


def process_telemetry(payload, publish, now=None):
    """Traite farm/telemetry : validation, stockage, alertes, hystérésis."""
    now = now or timezone.now()
    device = get_device()
    zones = list(Zone.objects.all())
    try:
        t = validate_telemetry(parse_json(payload), [z.code for z in zones])
    except InvalidPayload as exc:
        raise_alert(AT.INVALID_DATA, SEV.WARNING, "Télémétrie rejetée : %s" % exc, device=device)
        return {"accepted": False, "error": str(exc)}

    _mark_seen(device, now, t["rssi"], t["temperature"], t["air_humidity"], climate=True)

    if t["climate_missing"]:
        raise_alert(AT.SENSOR_ERROR, SEV.WARNING, "DHT22 indisponible (température/humidité air absentes)",
                    device=device)
    for err in t["climate_errors"]:
        raise_alert(AT.INVALID_DATA, SEV.WARNING, "DHT22 : %s" % err, device=device)
    if t["temperature"] is not None and t["temperature"] >= cfg()["HIGH_TEMPERATURE_C"]:
        raise_alert(AT.HIGH_TEMPERATURE, SEV.WARNING,
                    "Température élevée : %s °C (seuil %s °C)"
                    % (t["temperature"], cfg()["HIGH_TEMPERATURE_C"]), device=device)

    actions = {}
    for zone in zones:
        error = t["zone_errors"].get(zone.code)
        if error:
            raise_alert(AT.INVALID_DATA, SEV.CRITICAL,
                        "%s : %s - mesure rejetée, mise en sécurité" % (zone.code, error), zone=zone)
            if zone.pump_state == ON or zone.pending_command == ON:
                send_command(zone, OFF, publish, reason=StopReason.INVALID_DATA, now=now, device=device)
                actions[zone.code] = "OFF (donnée invalide)"
            continue

        moisture = t["zones"][zone.code]
        state = zone.classify(moisture)
        SensorReading.objects.create(zone=zone, soil_moisture=moisture,
                                     temperature=t["temperature"], air_humidity=t["air_humidity"],
                                     moisture_state=state, pump_state=zone.pump_state, timestamp=now)
        previous = zone.moisture_state
        zone.last_moisture, zone.moisture_state = moisture, state
        zone.save(update_fields=["last_moisture", "moisture_state", "updated_at"])

        if state == MoistureState.CRITICAL and previous != MoistureState.CRITICAL:
            raise_alert(AT.CRITICAL_MOISTURE, SEV.WARNING,
                        "%s (%s) : humidité %s %% <= seuil min %s %%"
                        % (zone.code, zone.crop_name, moisture, zone.min_threshold), zone=zone)

        if zone.mode == ZoneMode.AUTO:
            action = apply_hysteresis(zone, state, publish, now, device)
            if action:
                actions[zone.code] = action
    return {"accepted": True, "actions": actions}


# =============================================================================
#  Statut ESP32 (LWT) et contrôles périodiques
# =============================================================================
def handle_device_offline(device, publish, now, cause):
    """ESP32 perdu : alerte critique + mise en sécurité de toutes les pompes."""
    if device.status == Device.Status.OFFLINE:
        return False
    device.status = Device.Status.OFFLINE
    device.save(update_fields=["status"])
    raise_alert(AT.DEVICE_OFFLINE, SEV.CRITICAL,
                "ESP32 %s hors ligne (%s) : pompes mises en sécurité" % (device.device_id, cause),
                device=device)
    for zone in Zone.objects.filter(Q(pump_state=ON) | ~Q(pending_command="")):
        was_on = zone.pump_state == ON
        _clear_pending(zone)
        apply_pump_state(zone, OFF, StopReason.DEVICE_OFFLINE, None, now)
        if was_on:
            # Sans attente de confirmation : l'ESP32 coupe déjà ses sorties
            # localement en cas de perte de connexion.
            try:
                publish(command_topic(zone.code),
                        json.dumps({"action": OFF, "cmd_id": "%s-safety" % zone.code}), 1, False)
            except OSError:
                pass
    log.warning("ESP32 %s OFFLINE (%s)", device.device_id, cause)
    return True


def process_status(payload, publish, now=None):
    """Traite farm/status (ONLINE publié par l'ESP32, OFFLINE = LWT)."""
    now = now or timezone.now()
    if not payload:
        return None
    try:
        status = str(parse_json(payload).get("status", "")).upper()
    except InvalidPayload:
        status = bytes(payload).decode(errors="replace").strip().upper() \
            if isinstance(payload, (bytes, bytearray)) else str(payload).strip().upper()
    device = get_device()
    if status == Device.Status.ONLINE:
        _mark_seen(device, now)
    elif status == Device.Status.OFFLINE:
        handle_device_offline(device, publish, now, "LWT reçu")
    else:
        log.warning("status inconnu : %r", status)
        return None
    return status


def periodic_checks(publish, now=None):
    """Appelé chaque seconde : délais de confirmation, durée max, chien de garde."""
    now = now or timezone.now()
    c = cfg()
    device = get_device()

    # 1. Commandes non confirmées
    limit = now - timedelta(seconds=c["COMMAND_TIMEOUT_S"])
    for zone in Zone.objects.exclude(pending_command="").filter(pending_since__lt=limit):
        severity = SEV.CRITICAL if zone.pending_command == OFF else SEV.WARNING
        raise_alert(AT.COMMAND_TIMEOUT, severity,
                    "%s : commande %s non confirmée après %s s"
                    % (zone.code, zone.pending_command, c["COMMAND_TIMEOUT_S"]), zone=zone)
        _clear_pending(zone)
        zone.save(update_fields=PENDING_FIELDS)

    # 2. Durée maximale d'irrigation
    for event in IrrigationEvent.objects.filter(end_time__isnull=True).select_related("zone"):
        zone = event.zone
        if zone.pending_command == OFF:
            continue                                      # arrêt déjà demandé
        if now - event.start_time >= timedelta(minutes=zone.max_duration):
            raise_alert(AT.MAX_DURATION, SEV.CRITICAL,
                        "%s : durée max de %s min dépassée - arrêt de sécurité"
                        % (zone.code, zone.max_duration), zone=zone)
            send_command(zone, OFF, publish, reason=StopReason.MAX_DURATION, now=now, device=device)

    # 3. Chien de garde : plus aucune donnée de l'ESP32
    if (device.status == Device.Status.ONLINE and device.last_seen
            and now - device.last_seen > timedelta(seconds=c["DEVICE_TIMEOUT_S"])):
        handle_device_offline(device, publish, now,
                              "aucune donnée depuis %s s" % c["DEVICE_TIMEOUT_S"])
