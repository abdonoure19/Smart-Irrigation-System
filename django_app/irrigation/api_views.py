"""
Web service JSON (conception §1.5 et §2.5) - Smart Irrigation System.

| Service           | Méthode / URL                                  | Permission      |
|-------------------|------------------------------------------------|-----------------|
| GetZones          | GET  /api/zones , /api/zones/{code}            | connecté        |
| SetThresholds     | PUT  /api/zones/{code}/thresholds              | configure_zone  |
| SetZoneMode       | PUT  /api/zones/{code}/mode                    | control_zone    |
| ControlIrrigation | POST /api/zones/{code}/irrigation  -> MQTT     | control_zone    |
| GetReadings       | GET  /api/readings , /api/readings/{id}        | connecté        |
| ManageAlerts      | GET  /api/alerts , PUT /api/alerts/{id}/resolve| change_alert    |
| GetStatistics     | GET  /api/statistics                           | connecté        |
| GetDeviceStatus   | GET  /api/device/status                        | connecté        |
| (dashboard)       | GET  /api/dashboard                            | connecté        |
| (arrêt d'urgence) | POST /api/emergency-stop                       | control_zone    |

Authentification par session Django ; les requêtes PUT/POST exigent l'en-tête
X-CSRFToken (protection CSRF native). Réponses d'erreur : {"error": "..."}.
"""

import json
from datetime import datetime, time, timedelta
from functools import wraps

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db.models import Avg, Count, Func, IntegerField, Max, Min, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from .models import (Alert, Device, IrrigationEvent, PumpState, SensorReading, Zone,
                     ZoneMode)
from .services import analysis
from .services.mqtt_client import publish_once


# =============================================================================
#  Infrastructure
# =============================================================================
class ApiError(Exception):
    def __init__(self, message, status=400, details=None):
        super().__init__(message)
        self.status, self.details = status, details


def api_view(methods, perm=None):
    """Vérifie méthode, authentification, permission ; convertit les erreurs en JSON."""
    def decorator(func):
        @wraps(func)
        def wrapper(request, *args, **kwargs):
            if request.method not in methods:
                return JsonResponse({"error": "méthode non autorisée"}, status=405,
                                    headers={"Allow": ", ".join(methods)})
            if not request.user.is_authenticated:
                return JsonResponse({"error": "authentification requise"}, status=401)
            if perm and not request.user.has_perm(perm):
                return JsonResponse({"error": "permission refusée (%s)" % perm}, status=403)
            try:
                return func(request, *args, **kwargs)
            except ApiError as exc:
                body = {"error": str(exc)}
                if exc.details:
                    body["details"] = exc.details
                return JsonResponse(body, status=exc.status)
            except Http404:
                return JsonResponse({"error": "ressource introuvable"}, status=404)
        return wrapper
    return decorator


def json_body(request):
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        raise ApiError("corps JSON invalide")
    if not isinstance(data, dict):
        raise ApiError("objet JSON attendu")
    return data


def get_zone(code):
    return get_object_or_404(Zone, code=code.upper())


def iso(dt):
    return timezone.localtime(dt).isoformat() if dt else None


def mqtt_publisher(suffix, payload, qos=1, retain=False):
    publish_once(suffix, payload, qos=qos, retain=retain)


def parse_period(request, default_hours=24):
    """?from=&to= (date ou datetime ISO) ou ?hours=N ; par défaut les dernières 24 h."""
    now = timezone.now()

    def parse(value, end=False):
        dt = parse_datetime(value)
        if dt is None:
            d = parse_date(value)
            if d is None:
                raise ApiError("date invalide : %s" % value)
            dt = datetime.combine(d, time.max if end else time.min)
        return timezone.make_aware(dt) if timezone.is_naive(dt) else dt

    start_s, end_s, hours = (request.GET.get(k) for k in ("from", "to", "hours"))
    end = parse(end_s, end=True) if end_s else now
    if start_s:
        start = parse(start_s)
    else:
        try:
            h = float(hours) if hours else default_hours
        except ValueError:
            raise ApiError("paramètre hours invalide")
        if not 0 < h <= 24 * 366:
            raise ApiError("hours doit être entre 0 et 8784")
        start = end - timedelta(hours=h)
    if start >= end:
        raise ApiError("'from' doit précéder 'to'")
    return start, end


# =============================================================================
#  Sérialisation
# =============================================================================
def zone_dict(zone, now=None):
    now = now or timezone.now()
    active = zone.irrigations.filter(end_time__isnull=True).first()
    irrigation = None
    if active:
        elapsed = max(0, int((now - active.start_time).total_seconds()))
        irrigation = {
            "id": active.id, "start_time": iso(active.start_time), "elapsed_s": elapsed,
            "volume_l": IrrigationEvent.estimate_volume(active.flow_rate, elapsed),
            "remaining_s": max(0, zone.max_duration * 60 - elapsed),
        }
    return {
        "code": zone.code,
        "crop_name": zone.crop_name,
        "min_threshold": zone.min_threshold,
        "target_threshold": zone.target_threshold,
        "mode": zone.mode,
        "flow_rate": zone.flow_rate,
        "max_duration": zone.max_duration,
        "pump_state": zone.pump_state,
        "moisture_state": zone.moisture_state or None,
        "last_moisture": zone.last_moisture,
        "pending": ({"command": zone.pending_command, "cmd_id": zone.pending_cmd_id,
                     "since": iso(zone.pending_since)} if zone.pending_command else None),
        "irrigation": irrigation,
        "open_alerts": getattr(zone, "open_alerts", None),
        "updated_at": iso(zone.updated_at),
    }


def device_dict(device):
    seconds = int((timezone.now() - device.last_seen).total_seconds()) if device.last_seen else None
    return {
        "device_id": device.device_id, "name": device.name, "status": device.status,
        "last_seen": iso(device.last_seen), "seconds_since_last_seen": seconds,
        "rssi": device.last_rssi, "temperature": device.last_temperature,
        "air_humidity": device.last_air_humidity,
    }


def reading_dict(r):
    return {"id": r.id, "zone": r.zone.code, "soil_moisture": r.soil_moisture,
            "temperature": r.temperature, "air_humidity": r.air_humidity,
            "moisture_state": r.moisture_state, "pump_state": r.pump_state,
            "timestamp": iso(r.timestamp)}


def alert_dict(a):
    return {"id": a.id, "type": a.alert_type, "type_label": a.get_alert_type_display(),
            "severity": a.severity, "message": a.message,
            "zone": a.zone.code if a.zone_id else None,
            "device": a.device.device_id if a.device_id else None,
            "created_at": iso(a.created_at), "is_resolved": a.is_resolved,
            "resolved_at": iso(a.resolved_at),
            "resolved_by": a.resolved_by.get_username() if a.resolved_by_id else None}


def zones_queryset():
    return Zone.objects.annotate(
        open_alerts=Count("alerts", filter=Q(alerts__is_resolved=False)))


# =============================================================================
#  Zones : GetZones, SetThresholds, SetZoneMode, ControlIrrigation
# =============================================================================
@api_view(["GET"])
def zones_list(request):
    now = timezone.now()
    return JsonResponse({"zones": [zone_dict(z, now) for z in zones_queryset()]})


@api_view(["GET"])
def zone_detail(request, code):
    zone = get_object_or_404(zones_queryset(), code=code.upper())
    data = zone_dict(zone)
    data["recent_irrigations"] = [
        {"start_time": iso(e.start_time), "end_time": iso(e.end_time),
         "duration_s": e.duration_seconds, "volume_l": e.water_volume,
         "mode": e.mode, "stop_reason": e.stop_reason or None}
        for e in zone.irrigations.all()[:10]]
    return JsonResponse(data)


CONFIG_FIELDS = {"min_threshold": float, "target_threshold": float,
                 "flow_rate": float, "max_duration": int}


@api_view(["PUT"], perm="irrigation.configure_zone")
def zone_thresholds(request, code):
    """SetThresholds : min_threshold, target_threshold (min < cible).
    Accepte aussi flow_rate (L/min) et max_duration (min) pour l'écran Configuration."""
    zone = get_zone(code)
    data = json_body(request)
    unknown = set(data) - set(CONFIG_FIELDS)
    if unknown:
        raise ApiError("champs inconnus : %s" % ", ".join(sorted(unknown)))
    if not data:
        raise ApiError("aucun champ à modifier")
    for field, cast in CONFIG_FIELDS.items():
        if field in data:
            value = data[field]
            if isinstance(value, bool) or not isinstance(value, (int, float, str)):
                raise ApiError("valeur invalide pour %s" % field)
            try:
                number = cast(value)
            except (TypeError, ValueError):
                raise ApiError("valeur invalide pour %s" % field)
            if cast is int and float(value) != number:
                raise ApiError("%s doit être un entier" % field)
            setattr(zone, field, number)
    try:
        zone.full_clean()
    except ValidationError as exc:
        raise ApiError("configuration refusée", details=exc.message_dict)
    zone.save(update_fields=list(data) + ["updated_at"])
    return JsonResponse(zone_dict(zone))


@api_view(["PUT"], perm="irrigation.control_zone")
def zone_mode(request, code):
    """SetZoneMode : {"mode": "AUTO" | "MANUAL"}."""
    zone = get_zone(code)
    mode = str(json_body(request).get("mode", "")).upper()
    if mode not in ZoneMode.values:
        raise ApiError("mode doit valoir AUTO ou MANUAL")
    analysis.set_mode(zone, mode)
    return JsonResponse(zone_dict(zone))


@api_view(["POST"], perm="irrigation.control_zone")
def zone_irrigation(request, code):
    """ControlIrrigation : {"action": "ON" | "OFF"} -> farm/zone/Z0x/command (QoS 1).

    Réponse 202 : la commande est EN ATTENTE ; elle n'est validée qu'à la
    confirmation de l'ESP32 (voir pending / pump_state via GET /api/zones/{code}).
    """
    zone = get_zone(code)
    action = str(json_body(request).get("action", "")).upper()
    if action not in PumpState.values:
        raise ApiError("action doit valoir ON ou OFF")
    device = analysis.get_device()
    if not device.is_online and action == PumpState.ON:
        raise ApiError("ESP32 hors ligne : commande refusée", status=409)
    ok, result = analysis.manual_command(zone, action, mqtt_publisher, user=request.user)
    if not ok:
        status = 503 if "broker" in result else 409
        raise ApiError(result, status=status)
    zone.refresh_from_db()
    return JsonResponse({"status": "pending", "cmd_id": result, "zone": zone_dict(zone),
                         "timeout_s": settings.IRRIGATION["COMMAND_TIMEOUT_S"]}, status=202)


@api_view(["POST"], perm="irrigation.control_zone")
def emergency_stop(request):
    """Arrêt d'urgence manuel : toutes les zones en MANUAL et pompes OFF."""
    stopped, failed = analysis.emergency_stop(mqtt_publisher, user=request.user)
    if failed:
        raise ApiError("arrêt d'urgence incomplet : broker MQTT injoignable", status=503,
                       details={"stopped_zones": stopped, "failed_zones": failed})
    return JsonResponse({"status": "ok", "stopped_zones": stopped})


# =============================================================================
#  Mesures : GetReadings
# =============================================================================
@api_view(["GET"])
def readings_list(request):
    """?zone=Z01 &from= &to= | &hours=24 &limit=500 (max 5000), ordre chronologique."""
    start, end = parse_period(request)
    qs = SensorReading.objects.select_related("zone").filter(timestamp__gte=start,
                                                              timestamp__lte=end)
    zone = request.GET.get("zone")
    if zone:
        qs = qs.filter(zone__code=zone.upper())
    try:
        limit = min(max(int(request.GET.get("limit", 500)), 1), 5000)
    except ValueError:
        raise ApiError("limit invalide")
    rows = list(qs.order_by("-timestamp")[:limit])[::-1]
    return JsonResponse({"from": iso(start), "to": iso(end), "count": len(rows),
                         "readings": [reading_dict(r) for r in rows]})


class _Epoch(Func):
    """Horodatage -> secondes Unix (SQLite strftime('%s'))."""
    # %%%%s -> '%%s' après le formatage du template -> '%s' littéral dans le SQL final
    template = "CAST(strftime('%%%%s', %(expressions)s) AS INTEGER)"
    output_field = IntegerField()


SERIES_MAX_POINTS = 300


@api_view(["GET"])
def readings_series(request):
    """Séries agrégées pour les graphiques (moyenne par intervalle, ~300 points max).

    ?hours=24 | from/to  &zone=Z01  &bucket=60 (s, optionnel ; calculé sinon)
    """
    start, end = parse_period(request)
    span = (end - start).total_seconds()
    try:
        bucket = int(request.GET.get("bucket") or 0)
    except ValueError:
        raise ApiError("bucket invalide")
    bucket = max(bucket, 5, int(span // SERIES_MAX_POINTS) + 1)

    qs = SensorReading.objects.filter(timestamp__gte=start, timestamp__lte=end)
    zone = request.GET.get("zone")
    if zone:
        qs = qs.filter(zone__code=zone.upper())
    rows = (qs.annotate(b=_Epoch("timestamp") / bucket)
              .values("zone__code", "b")
              .annotate(soil=Avg("soil_moisture"), temp=Avg("temperature"), hum=Avg("air_humidity"))
              .order_by("b"))

    soil, climate = {}, {}
    for r in rows:
        t = r["b"] * bucket * 1000                               # ms (JavaScript)
        soil.setdefault(r["zone__code"], []).append([t, round(r["soil"], 1)])
        c = climate.setdefault(t, [[], []])
        if r["temp"] is not None:
            c[0].append(r["temp"])
        if r["hum"] is not None:
            c[1].append(r["hum"])
    avg = lambda xs: round(sum(xs) / len(xs), 1) if xs else None   # noqa: E731
    return JsonResponse({
        "from": iso(start), "to": iso(end), "bucket_s": bucket,
        "soil": soil,
        "temperature": [[t, avg(v[0])] for t, v in sorted(climate.items())],
        "air_humidity": [[t, avg(v[1])] for t, v in sorted(climate.items())],
    })


@api_view(["GET"])
def irrigations_list(request):
    """Journal des irrigations : ?hours=168 | from/to &zone=Z01 &limit=200"""
    start, end = parse_period(request, default_hours=24 * 7)
    qs = (IrrigationEvent.objects.select_related("zone", "triggered_by")
          .filter(start_time__lte=end).exclude(end_time__lt=start))
    if request.GET.get("zone"):
        qs = qs.filter(zone__code=request.GET["zone"].upper())
    now = timezone.now()
    events = []
    for e in qs.order_by("-start_time")[:200]:
        elapsed = e.duration_seconds if e.end_time else int((now - e.start_time).total_seconds())
        events.append({
            "id": e.id, "zone": e.zone.code, "crop_name": e.zone.crop_name,
            "start_time": iso(e.start_time), "end_time": iso(e.end_time),
            "duration_s": elapsed, "is_active": e.end_time is None,
            "volume_l": e.water_volume if e.end_time else IrrigationEvent.estimate_volume(e.flow_rate, elapsed),
            "flow_rate": e.flow_rate, "mode": e.mode,
            "stop_reason": e.get_stop_reason_display() if e.stop_reason else None,
            "triggered_by": e.triggered_by.get_username() if e.triggered_by_id else None,
        })
    return JsonResponse({"from": iso(start), "to": iso(end), "count": len(events), "irrigations": events})


@api_view(["GET"])
def reading_detail(request, pk):
    return JsonResponse(reading_dict(get_object_or_404(SensorReading.objects.select_related("zone"),
                                                       pk=pk)))


# =============================================================================
#  Alertes : ManageAlerts
# =============================================================================
@api_view(["GET"])
def alerts_list(request):
    """?status=open (défaut) | resolved | all &zone=Z01 &severity=CRITICAL &limit=100"""
    status = request.GET.get("status", "open")
    qs = Alert.objects.select_related("zone", "device", "resolved_by")
    if status == "open":
        qs = qs.filter(is_resolved=False)
    elif status == "resolved":
        qs = qs.filter(is_resolved=True)
    elif status != "all":
        raise ApiError("status doit valoir open, resolved ou all")
    if request.GET.get("zone"):
        qs = qs.filter(zone__code=request.GET["zone"].upper())
    if request.GET.get("severity"):
        qs = qs.filter(severity=request.GET["severity"].upper())
    try:
        limit = min(max(int(request.GET.get("limit", 100)), 1), 1000)
    except ValueError:
        raise ApiError("limit invalide")
    alerts = qs.order_by("-created_at")[:limit]
    return JsonResponse({"count": len(alerts), "alerts": [alert_dict(a) for a in alerts]})


@api_view(["PUT"], perm="irrigation.change_alert")
def alert_resolve(request, pk):
    alert = get_object_or_404(Alert, pk=pk)
    if alert.is_resolved:
        raise ApiError("alerte déjà résolue", status=409)
    alert.resolve(request.user)
    return JsonResponse(alert_dict(alert))


# =============================================================================
#  Statistiques : GetStatistics (V = Q × t)
# =============================================================================
def _event_volume_in_period(event, start, end, now):
    """Volume de la part de l'irrigation comprise dans la période."""
    s = max(event.start_time, start)
    e = min(event.end_time or now, end)
    seconds = max(0, int((e - s).total_seconds()))
    return seconds, IrrigationEvent.estimate_volume(event.flow_rate, seconds)


@api_view(["GET"])
def statistics(request):
    """?from= &to= | &hours=168 (défaut 7 jours) &zone=Z01"""
    start, end = parse_period(request, default_hours=24 * 7)
    now = timezone.now()
    zones = Zone.objects.all()
    if request.GET.get("zone"):
        zones = zones.filter(code=request.GET["zone"].upper())

    readings = SensorReading.objects.filter(timestamp__gte=start, timestamp__lte=end)
    events = IrrigationEvent.objects.filter(start_time__lte=end).exclude(end_time__lt=start)

    per_zone, total_volume, total_duration, total_activations = [], 0.0, 0, 0
    daily = {}
    for zone in zones:
        agg = readings.filter(zone=zone).aggregate(
            avg=Avg("soil_moisture"), min=Min("soil_moisture"), max=Max("soil_moisture"),
            count=Count("id"))
        z_events = list(events.filter(zone=zone))
        activations = sum(1 for e in z_events if e.start_time >= start)
        duration, volume = 0, 0.0
        for e in z_events:
            sec, vol = _event_volume_in_period(e, start, end, now)
            duration += sec
            volume += vol
            day = timezone.localtime(max(e.start_time, start)).date().isoformat()
            daily.setdefault(day, {}).setdefault(zone.code, 0.0)
            daily[day][zone.code] = round(daily[day][zone.code] + vol, 2)
        per_zone.append({
            "zone": zone.code, "crop_name": zone.crop_name,
            "avg_moisture": round(agg["avg"], 1) if agg["avg"] is not None else None,
            "min_moisture": agg["min"], "max_moisture": agg["max"],
            "readings": agg["count"], "activations": activations,
            "total_duration_s": duration, "total_volume_l": round(volume, 2),
        })
        total_volume += volume
        total_duration += duration
        total_activations += activations

    climate = readings.aggregate(avg_temperature=Avg("temperature"),
                                 max_temperature=Max("temperature"),
                                 avg_air_humidity=Avg("air_humidity"))
    return JsonResponse({
        "from": iso(start), "to": iso(end),
        "totals": {"activations": total_activations, "total_duration_s": total_duration,
                   "total_volume_l": round(total_volume, 2)},
        "climate": {k: (round(v, 1) if v is not None else None) for k, v in climate.items()},
        "zones": per_zone,
        "water_by_day": [{"date": d, "volumes": v, "total_l": round(sum(v.values()), 2)}
                         for d, v in sorted(daily.items())],
    })


# =============================================================================
#  ESP32 : GetDeviceStatus  +  synthèse dashboard
# =============================================================================
@api_view(["GET"])
def device_status(request):
    return JsonResponse(device_dict(analysis.get_device()))


@api_view(["GET"])
def dashboard(request):
    """Synthèse pour l'actualisation AJAX du dashboard (KPIs + zones + alertes)."""
    now = timezone.now()
    zones = list(zones_queryset())
    today = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
    water_today = 0.0
    for e in IrrigationEvent.objects.filter(start_time__lte=now).exclude(end_time__lt=today):
        water_today += _event_volume_in_period(e, today, now, now)[1]
    zone_data = [zone_dict(z, now) for z in zones]
    open_alerts = Alert.objects.filter(is_resolved=False)
    moistures = [z.last_moisture for z in zones if z.last_moisture is not None]
    return JsonResponse({
        "server_time": iso(now),
        "device": device_dict(analysis.get_device()),
        "kpis": {
            "pumps_on": sum(1 for z in zones if z.pump_state == PumpState.ON),
            "zones_total": len(zones),
            "zones_auto": sum(1 for z in zones if z.mode == ZoneMode.AUTO),
            "zones_critical": sum(1 for z in zones if z.moisture_state == "CRITICAL"),
            "avg_moisture": round(sum(moistures) / len(moistures), 1) if moistures else None,
            "water_today_l": round(water_today, 2),
            "open_alerts": open_alerts.count(),
            "critical_alerts": open_alerts.filter(severity=Alert.Severity.CRITICAL).count(),
        },
        "zones": zone_data,
        "latest_alerts": [alert_dict(a) for a in open_alerts.select_related(
            "zone", "device", "resolved_by").order_by("-created_at")[:5]],
    })
