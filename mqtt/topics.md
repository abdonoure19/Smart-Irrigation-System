# Contrat MQTT : Smart Irrigation System

## Brokers et préfixe

| Côté | Broker | Forme des topics |
|---|---|---|
| ESP32 (Wokwi) | `broker.hivemq.com:1883` | `sis-bnm26/farm/...` |
| Django (Paho) | Mosquitto local `127.0.0.1:1883` | `farm/...` |

Le pont défini dans [mosquitto.conf](mosquitto.conf) ajoute ou retire le préfixe `sis-bnm26/`. Si le Mosquitto local n'est pas disponible, Django pourra se connecter directement à HiveMQ en utilisant le préfixe (variables `MQTT_HOST` et `MQTT_TOPIC_PREFIX`, Phase 4).

## Topics

| Topic (côté Django) | Émetteur | Sens du pont | QoS | Retained | Rôle |
|---|---|---|---|---|---|
| `farm/telemetry` | ESP32 | in | 0 | non | Mesures périodiques (toutes les 5 s) |
| `farm/status` | ESP32 / broker (LWT) | in | 1 | **oui** | `ONLINE` ou `OFFLINE` |
| `farm/zone/Z0x/command` | Django | out | 1 | non | Ordre `ON` ou `OFF` envoyé à une pompe |
| `farm/zone/Z0x/state` | ESP32 | in | 1 | **oui** | Confirmation de l'état réel de la pompe |
| `bridge/hivemq/state` | Mosquitto local | (local) | – | oui | État du pont : `1` connecté, `0` déconnecté |

## Formats JSON

### `farm/telemetry`
```json
{
  "device_id": "ESP32_FARM_01",
  "seq": 12,
  "uptime_s": 63,
  "temperature": 28.5,
  "air_humidity": 42.0,
  "rssi": -60,
  "zones": {
    "Z01": {"soil_moisture": 20.0, "raw": 819, "pump": "OFF"},
    "Z02": {"soil_moisture": 60.0, "raw": 2457, "pump": "OFF"},
    "Z03": {"soil_moisture": 32.0, "raw": 1310, "pump": "OFF"},
    "Z04": {"soil_moisture": 45.0, "raw": 1843, "pump": "OFF"},
    "Z05": {"soil_moisture": 25.0, "raw": 1024, "pump": "OFF"}
  }
}
```

Si le DHT22 ne répond pas, `temperature` et `air_humidity` valent `null`.

Règles de validation appliquées par Django (Phase 4) :
- `soil_moisture` et `air_humidity` doivent être entre 0 et 100 ;
- `temperature` doit être entre −40 et 80 °C ;
- les 5 zones doivent être présentes ;
- tout autre message est rejeté et crée une alerte.

### `farm/status`
```json
{"device_id": "ESP32_FARM_01", "status": "ONLINE"}
```

### `farm/zone/Z0x/command`
```json
{"action": "ON", "cmd_id": "Z01-1733400000-ab12"}
```

`cmd_id` est généré par Django. L'ESP32 accepte aussi le texte brut `ON` ou `OFF`.

### `farm/zone/Z0x/state`
```json
{"device_id": "ESP32_FARM_01", "zone": "Z01", "pump": "ON", "reason": "COMMAND", "cmd_id": "Z01-1733400000-ab12"}
```

| `reason` | Signification |
|---|---|
| `COMMAND` | La commande `cmd_id` a été exécutée |
| `SYNC` | État republié après une (re)connexion de l'ESP32 |
| `HARD_MAX` | Coupure de sécurité locale (30 min) |
| `INVALID_COMMAND` | Commande rejetée, l'état est inchangé |

## Règle de confirmation

1. Une commande n'est **validée** qu'à la réception d'un message `state` qui porte le même `cmd_id` et l'état demandé.
2. Sans confirmation au bout de 10 s, la commande est considérée comme échouée et une alerte est créée (Phase 4).

## Limite connue

Le broker public n'a pas d'authentification : n'importe qui connaissant le préfixe pourrait publier sur `sis-bnm26/farm/...`. C'est acceptable pour une simulation pédagogique.

En production, on utiliserait un broker privé avec TLS (port 8883), un identifiant et un mot de passe, et des ACL. Le pont limite déjà ce qui sort du réseau local : seules les commandes sont envoyées vers l'extérieur.
