# =============================================================================
#  Smart Irrigation System - Configuration du firmware ESP32 (MicroPython)
#  Fichier : simulation/wokwi/config.py
# =============================================================================

# ---------------------------------------------------------------- Wi-Fi ------
WIFI_SSID = "Wokwi-GUEST"          # réseau virtuel fourni par Wokwi
WIFI_PASSWORD = ""

# ---------------------------------------------------------------- MQTT -------
# Wokwi ne peut pas joindre un broker local : l'ESP32 parle au broker public
# HiveMQ. Le Mosquitto local (Phase 2) est relié à ce broker par un pont.
MQTT_BROKER = "broker.hivemq.com"
MQTT_PORT = 1883
MQTT_USER = None                   # broker public : pas d'identifiants
MQTT_PASSWORD = None
MQTT_KEEPALIVE = 30                # s ; le LWT part après ~1,5 x keepalive

# Préfixe unique pour éviter les collisions sur le broker public.
# Topics réels : sis-bnm26/farm/telemetry, sis-bnm26/farm/status, ...
TOPIC_PREFIX = "sis-bnm26/"

DEVICE_ID = "ESP32_FARM_01"

# ------------------------------------------------------------ Périodes -------
TELEMETRY_PERIOD_S = 5             # publication télémétrie (QoS 0)
PING_PERIOD_S = 15                 # PINGREQ MQTT (< keepalive)

# Sécurité locale de dernier recours (indépendante du serveur) :
# aucune pompe ne reste allumée plus de HARD_MAX_ON_S secondes.
# La durée max "métier" par zone est gérée par Django (Phase 4).
HARD_MAX_ON_S = 30 * 60

# ------------------------------------------------------------- Broches -------
# Capteurs d'humidité du sol : ADC1 uniquement (l'ADC2 est inutilisable
# quand le Wi-Fi est actif).  Pompes : GPIO de sortie sans rôle de boot.
#        zone    ADC   LED
ZONES = [
    ("Z01", 36, 25),   # Tomates          - VP  / D25
    ("Z02", 39, 26),   # Pommes de terre  - VN  / D26
    ("Z03", 34, 27),   # Poivrons         - D34 / D27
    ("Z04", 35, 14),   # Carottes         - D35 / D14
    ("Z05", 32, 13),   # Fraises          - D32 / D13
]

DHT_PIN = 4                        # DHT22 (température / humidité air)
ADC_MAX = 4095                     # résolution 12 bits
