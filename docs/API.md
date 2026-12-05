# Web service JSON : Smart Irrigation System

Ce document décrit l'API exposée sous `/api/`. Elle correspond aux 9 services de la conception (§2.5), auxquels s'ajoutent 2 services pour le dashboard.

- **Authentification :** session Django. Connectez-vous d'abord sur `/login/`. Sans session, l'API répond **401**.
- **CSRF :** les requêtes `PUT` et `POST` doivent envoyer l'en-tête `X-CSRFToken` avec la valeur du cookie `csrftoken`. Sinon, l'API répond **403**.
- **Erreurs :** le corps de la réponse est `{"error": "...", "details": {...}}`. Codes possibles :
  - 400 : donnée invalide ;
  - 401 : non connecté ;
  - 403 : permission manquante ;
  - 404 : ressource introuvable ;
  - 405 : méthode non autorisée ;
  - 409 : conflit (mode AUTO, ESP32 hors ligne, alerte déjà résolue) ;
  - 503 : broker MQTT injoignable.
- **Codes de zone :** `Z01` à `Z05`, sans distinction de casse.

## Services

| Service | Méthode et URL | Permission | Corps / paramètres |
|---|---|---|---|
| GetZones | `GET /api/zones` | connecté | – |
| GetZones | `GET /api/zones/{code}` | connecté | – (ajoute les 10 dernières irrigations) |
| SetThresholds | `PUT /api/zones/{code}/thresholds` | `configure_zone` (Administrateur) | `{"min_threshold": 40, "target_threshold": 55, "flow_rate": 4.0, "max_duration": 10}` (tous les champs sont facultatifs, il faut min < cible) |
| SetZoneMode | `PUT /api/zones/{code}/mode` | `control_zone` | `{"mode": "AUTO" \| "MANUAL"}` |
| ControlIrrigation | `POST /api/zones/{code}/irrigation` | `control_zone` | `{"action": "ON" \| "OFF"}` (zone en mode MANUAL uniquement) |
| GetReadings | `GET /api/readings` | connecté | `?zone=Z01&hours=24` ou `?from=2026-12-01&to=2026-12-05`, `&limit=500` (5000 au maximum) |
| GetReadings | `GET /api/readings/{id}` | connecté | – |
| *(graphiques)* | `GET /api/readings/series` | connecté | `?hours=24&zone=Z01&bucket=60` : moyennes par intervalle (300 points au maximum), pour le sol, la température et l'humidité de l'air |
| *(historique)* | `GET /api/irrigations` | connecté | `?hours=168&zone=Z01` : journal des irrigations (durée, volume, mode, motif d'arrêt, auteur) |
| ManageAlerts | `GET /api/alerts` | connecté | `?status=open\|resolved\|all&zone=Z01&severity=CRITICAL&limit=100` |
| ManageAlerts | `PUT /api/alerts/{id}/resolve` | `change_alert` | – |
| GetStatistics | `GET /api/statistics` | connecté | `?hours=168` (7 jours par défaut) ou `from`/`to`, `&zone=Z01` |
| GetDeviceStatus | `GET /api/device/status` | connecté | – |
| *(dashboard)* | `GET /api/dashboard` | connecté | – (indicateurs, 5 zones, 5 dernières alertes) |
| *(urgence)* | `POST /api/emergency-stop` | `control_zone` | – (toutes les zones passent en MANUAL et OFF) |

## Cycle d'une commande (ControlIrrigation)

```
POST /api/zones/Z02/irrigation {"action":"ON"}
  └─► 202 {"status":"pending","cmd_id":"Z02-1796481483-4002","timeout_s":10,...}
        └─► MQTT farm/zone/Z02/command  (QoS 1)
              └─► ESP32 : LED ON, publie farm/zone/Z02/state {cmd_id, pump:"ON"}
                    └─► run_mqtt : pump_state = ON, ouverture d'un IrrigationEvent
```

- Tant que la confirmation n'est pas arrivée, `GET /api/zones/Z02` renvoie `"pending": {"command":"ON",...}` et `"pump_state": "OFF"`.
- Sans confirmation au bout de 10 s, la commande est annulée et une alerte `COMMAND_TIMEOUT` est créée.

## Exemple d'objet zone

```json
{"code":"Z01","crop_name":"Tomates","min_threshold":40.0,"target_threshold":55.0,
 "mode":"AUTO","flow_rate":4.0,"max_duration":10,"pump_state":"ON",
 "moisture_state":"CRITICAL","last_moisture":22.5,"pending":null,
 "irrigation":{"id":7,"start_time":"2026-12-05T15:20:13+01:00","elapsed_s":95,
               "volume_l":6.33,"remaining_s":505},
 "open_alerts":1,"updated_at":"2026-12-05T15:21:48+01:00"}
```

## Tester depuis le navigateur

1. Connectez-vous sur <http://127.0.0.1:8000/login/>.
2. Ouvrez directement les URL `GET`, par exemple <http://127.0.0.1:8000/api/zones>.
3. Pour `PUT` et `POST`, ouvrez la console du navigateur (F12) et lancez :

```js
const csrf = document.cookie.match(/csrftoken=([^;]+)/)[1];
const api = (method, url, body) => fetch(url, {method, headers: {"Content-Type": "application/json",
  "X-CSRFToken": csrf}, body: body && JSON.stringify(body)}).then(r => r.json()).then(console.log);

api("PUT",  "/api/zones/Z02/mode", {mode: "MANUAL"});
api("POST", "/api/zones/Z02/irrigation", {action: "ON"});
api("PUT",  "/api/zones/Z01/thresholds", {min_threshold: 35, target_threshold: 50});
api("PUT",  "/api/alerts/1/resolve");
```
