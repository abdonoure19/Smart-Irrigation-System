"""
Données initiales (conception, tableau page 1) :
5 zones pré-remplies + le nœud ESP32_FARM_01.
Seuil cible = seuil min + 15 % (validé lors de la planification).
"""

from django.db import migrations

ZONES = [
    # code, culture,          min,  cible
    ("Z01", "Tomates",         40.0, 55.0),
    ("Z02", "Pommes de terre", 35.0, 50.0),
    ("Z03", "Poivrons",        45.0, 60.0),
    ("Z04", "Carottes",        30.0, 45.0),
    ("Z05", "Fraises",         50.0, 65.0),
]
DEFAULT_FLOW_RATE = 4.0       # L/min  (exemple conception : 4 L/min × 5 min = 20 L)
DEFAULT_MAX_DURATION = 10     # min


def seed(apps, schema_editor):
    Zone = apps.get_model("irrigation", "Zone")
    Device = apps.get_model("irrigation", "Device")
    for code, crop, min_t, target_t in ZONES:
        Zone.objects.update_or_create(
            code=code,
            defaults={
                "crop_name": crop,
                "min_threshold": min_t,
                "target_threshold": target_t,
                "mode": "AUTO",
                "flow_rate": DEFAULT_FLOW_RATE,
                "max_duration": DEFAULT_MAX_DURATION,
            },
        )
    Device.objects.update_or_create(
        device_id="ESP32_FARM_01",
        defaults={"name": "ESP32 DevKit V1 (Wokwi) - Ferme", "status": "OFFLINE"},
    )


def unseed(apps, schema_editor):
    apps.get_model("irrigation", "Zone").objects.filter(code__in=[z[0] for z in ZONES]).delete()
    apps.get_model("irrigation", "Device").objects.filter(device_id="ESP32_FARM_01").delete()


class Migration(migrations.Migration):

    dependencies = [
        ("irrigation", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed, unseed),
    ]
