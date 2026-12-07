"""
Génère un historique réaliste (par défaut les 35 derniers jours) pour que
l'écran Historique et les statistiques aient des données à afficher.

    python manage.py seed_history                 # 35 jours, mesure toutes les 10 min
    python manage.py seed_history --days 60
    python manage.py seed_history --if-empty      # ne fait rien si des mesures existent (Render)
    python manage.py seed_history --clear         # supprime l'historique généré puis régénère

Simulation minute par minute de chaque zone :
- le sol sèche selon la température (cycle jour / nuit) et la culture ;
- quelques pluies ré-humidifient toutes les zones ;
- l'hystérésis de l'application décide des irrigations (≤ seuil min → ON,
  ≥ seuil cible → OFF), qui sont enregistrées avec V = Q × t.

Les données sont générées uniquement AVANT la première mesure réelle : les
mesures reçues de l'ESP32 ne sont jamais modifiées. Le générateur est
déterministe (--seed) pour obtenir le même jeu de données à chaque fois.
"""

import math
import random
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from irrigation.models import IrrigationEvent, MoistureState, PumpState, SensorReading, Zone, ZoneMode

# Vitesse de séchage de base (% par minute à 25 °C) et apport d'eau (% par minute de pompe)
DRYING = {"Z01": 0.020, "Z02": 0.014, "Z03": 0.022, "Z04": 0.012, "Z05": 0.025}
WATERING = 3.0


def classify(zone, m):
    if m <= zone.min_threshold:
        return MoistureState.CRITICAL
    if m >= zone.target_threshold:
        return MoistureState.NORMAL
    return MoistureState.MONITORING


class Command(BaseCommand):
    help = "Remplit l'historique (mesures et irrigations) sur les derniers jours."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=35)
        parser.add_argument("--step", type=int, default=10, help="minutes entre deux mesures enregistrées")
        parser.add_argument("--seed", type=int, default=2026)
        parser.add_argument("--if-empty", action="store_true", help="ne rien faire si des mesures existent")
        parser.add_argument("--clear", action="store_true", help="vider d'abord mesures et irrigations closes")

    @transaction.atomic
    def handle(self, *args, **o):
        if o["if_empty"] and SensorReading.objects.exists():
            self.stdout.write("Historique déjà présent : rien à générer.")
            return
        if o["clear"]:
            SensorReading.objects.all().delete()
            IrrigationEvent.objects.filter(end_time__isnull=False).delete()

        rng = random.Random(o["seed"])
        now = timezone.now().replace(second=0, microsecond=0)
        first_real = SensorReading.objects.order_by("timestamp").values_list("timestamp", flat=True).first()
        end = (first_real - timedelta(minutes=1)) if first_real else now
        start = (now - timedelta(days=o["days"])).replace(hour=0, minute=0)
        if end <= start:
            self.stdout.write("Aucune période libre avant les mesures existantes.")
            return

        zones = list(Zone.objects.order_by("code"))
        moisture = {z.code: (z.min_threshold + z.target_threshold) / 2 + rng.uniform(-3, 3) for z in zones}
        pump_on = {z.code: None for z in zones}            # début de l'irrigation en cours
        rain_days = {d for d in range(o["days"] + 1) if rng.random() < 0.15}
        readings, events = [], []

        t, minute = start, 0
        while t <= end:
            local = timezone.localtime(t)
            day = (t - start).days
            hour = local.hour + local.minute / 60
            # Température : 18-34 °C selon l'heure (max vers 15 h) et la journée
            day_offset = math.sin(day * 0.9) * 2.5
            temp = 26 + day_offset + 7 * math.sin((hour - 9) / 24 * 2 * math.pi) + rng.gauss(0, 0.3)
            air = max(15.0, min(95.0, 85 - (temp - 18) * 2.4 + rng.gauss(0, 1.5)))
            raining = day in rain_days and 4 <= local.hour < 7

            for z in zones:
                c = z.code
                if pump_on[c] is not None:
                    moisture[c] += WATERING * rng.uniform(0.6, 1.2)
                else:
                    moisture[c] -= DRYING[c] * max(0.2, (temp - 10) / 15) * rng.uniform(0.8, 1.2)
                if raining:
                    moisture[c] += 0.06
                moisture[c] = max(5.0, min(95.0, moisture[c]))

                # Hystérésis (mode AUTO)
                if pump_on[c] is None and moisture[c] <= z.min_threshold:
                    pump_on[c] = t
                elif pump_on[c] is not None and (moisture[c] >= z.target_threshold
                                                 or t - pump_on[c] >= timedelta(minutes=z.max_duration)):
                    reason = (IrrigationEvent.StopReason.TARGET_REACHED if moisture[c] >= z.target_threshold
                              else IrrigationEvent.StopReason.MAX_DURATION)
                    secs = int((t - pump_on[c]).total_seconds())
                    events.append(IrrigationEvent(
                        zone=z, start_time=pump_on[c], end_time=t, duration_seconds=secs,
                        water_volume=IrrigationEvent.estimate_volume(z.flow_rate, secs),
                        mode=ZoneMode.AUTO, flow_rate=z.flow_rate, stop_reason=reason))
                    pump_on[c] = None

                if minute % o["step"] == 0:
                    m = round(moisture[c] + rng.gauss(0, 0.2), 1)
                    readings.append(SensorReading(
                        zone=z, soil_moisture=max(0.0, min(100.0, m)), temperature=round(temp, 1),
                        air_humidity=round(air, 1), moisture_state=classify(z, m),
                        pump_state=PumpState.ON if pump_on[c] is not None else PumpState.OFF, timestamp=t))
            t += timedelta(minutes=1)
            minute += 1

        # Une irrigation encore « en cours » à la fin de la période est close à cet instant
        for z in zones:
            if pump_on[z.code] is not None:
                secs = int((end - pump_on[z.code]).total_seconds())
                events.append(IrrigationEvent(
                    zone=z, start_time=pump_on[z.code], end_time=end, duration_seconds=secs,
                    water_volume=IrrigationEvent.estimate_volume(z.flow_rate, secs), mode=ZoneMode.AUTO,
                    flow_rate=z.flow_rate, stop_reason=IrrigationEvent.StopReason.TARGET_REACHED))

        SensorReading.objects.bulk_create(readings, batch_size=2000)
        IrrigationEvent.objects.bulk_create(events, batch_size=1000)
        total = sum(e.water_volume for e in events)
        self.stdout.write(self.style.SUCCESS(
            "Historique généré du %s au %s : %d mesures, %d irrigations, %.1f L."
            % (timezone.localtime(start).strftime("%d/%m/%Y"), timezone.localtime(end).strftime("%d/%m/%Y %H:%M"),
               len(readings), len(events), total)))
