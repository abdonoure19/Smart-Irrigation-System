# Smart Irrigation System

Système IoT d'irrigation intelligente pour **5 zones indépendantes** (Z01 à Z05). Il est simulé sous **Wokwi** (ESP32 en MicroPython) et piloté par un serveur **Django (MVT)** avec **SQLite**, en communiquant par **MQTT** (Mosquitto et Paho).

Il s'agit d'un mini-projet du module Internet des Objets (IoT), 2026/2027. Le document de conception est [Conception IoT - Smart Irrigation System (BENMOSTEFA ABDENNOUR).pdf](<Conception IoT - Smart Irrigation System (BENMOSTEFA ABDENNOUR) (2).pdf>).

```
Wokwi ESP32 ──► broker.hivemq.com ◄──pont──► Mosquitto local ◄── run_mqtt (Paho) ─┐
(5 sols, DHT22,  sis-bnm26/farm/...          farm/...                             ├─ SQLite
 5 LEDs-pompes)                                                     Django web ───┘
                                                     (Dashboard, Zones, Historique, Configuration)
```

## Arborescence

| Dossier / fichier | Contenu |
|---|---|
| `simulation/wokwi/` | `diagram.json`, firmware `main.py` et `config.py` (MicroPython) |
| `mqtt/` | `mosquitto.conf` (pont HiveMQ), `topics.md` (contrat MQTT), `test_publish.py` (outil de test et faux ESP32) |
| `django_app/` | Projet `smart_irrigation` et application `irrigation` |
| ├ `irrigation/models.py` | Les 5 tables : `zones`, `sensor_readings`, `irrigation_events`, `alerts`, `devices` |
| ├ `irrigation/services/analysis.py` | Hystérésis, validation, alertes, V = Q × t, protections de sécurité |
| ├ `irrigation/management/commands/run_mqtt.py` | Service MQTT (abonnements, contrôles chaque seconde) |
| ├ `irrigation/api_views.py` | Web service JSON : les 9 services de la conception, plus dashboard et arrêt d'urgence |
| ├ `irrigation/views.py`, `templates/`, `static/` | Les 4 écrans (Bootstrap 5, AJAX, Chart.js), responsive mobile |
| └ `irrigation/pwa.py` | PWA : manifeste, service worker, page hors ligne |
| `database/` | `db.sqlite3` |
| `tests_e2e/run_e2e.py` | Banc de tests de bout en bout TEST-01 à TEST-10 |
| `docs/` | [RESUME_PROJET.md](docs/RESUME_PROJET.md) (résumé complet), [API.md](docs/API.md), [TESTS.md](docs/TESTS.md), [TESTS_RESULTS.md](docs/TESTS_RESULTS.md), [DEPLOY_RENDER.md](docs/DEPLOY_RENDER.md) |

## Installation (Windows, une seule fois)

Prérequis : Python 3.12 et Eclipse Mosquitto 2.x installé dans `C:\Program Files\mosquitto`.

1. Créer l'environnement virtuel :
```powershell
python -m venv .venv
```
2. Installer les dépendances :
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```
3. Créer la base, les 5 zones, `ESP32_FARM_01` et les rôles :
```powershell
.\.venv\Scripts\python.exe django_app\manage.py migrate
```
4. Créer le compte administrateur :
```powershell
.\.venv\Scripts\python.exe django_app\manage.py createsuperuser
```
5. Arrêter le service Mosquitto par défaut, qui occupe le port 1883 sans le pont. Dans un PowerShell **administrateur** :
```powershell
Stop-Service mosquitto; Set-Service mosquitto -StartupType Manual
```

Pour créer un compte agriculteur : dans `/admin` > Utilisateurs, ajoutez l'utilisateur au groupe **Agriculteur**. Le groupe **Administrateur** donne en plus la modification des seuils.

## Lancement (3 terminaux, depuis `D:\SmartIrrigation`)

1. Broker et pont vers HiveMQ :
```powershell
& "C:\Program Files\mosquitto\mosquitto.exe" -c mqtt\mosquitto.conf -v
```
2. Service MQTT : réception, hystérésis et sécurité. Une seule instance est autorisée.
```powershell
.\.venv\Scripts\python.exe django_app\manage.py run_mqtt
```
3. Application web, accessible sur <http://127.0.0.1:8000> :
```powershell
.\.venv\Scripts\python.exe django_app\manage.py runserver
```

Lancez ensuite la simulation sur Wokwi : collez `diagram.json`, `main.py` et `config.py` (voir [simulation/wokwi/README.md](simulation/wokwi/README.md)).

Sans Wokwi, lancez à la place un faux ESP32 :
```powershell
.\.venv\Scripts\python.exe mqtt\test_publish.py --target hivemq simulate
```

## Interface et application mobile (PWA)

- **Design** : barre latérale sur ordinateur, barre supérieure et barre d'onglets en bas d'écran sur téléphone. Toutes les pages s'adaptent à partir de 360 px de large.
- **Installation** : l'application s'installe comme une app native (bouton « Installer l'application », ou menu du navigateur > *Installer* / *Ajouter à l'écran d'accueil*). Elle s'ouvre alors en plein écran avec le logo du projet.
- **Hors ligne** : un service worker (`/sw.js`) met en cache l'interface. Les données et les commandes (`/api/`) passent **toujours** par le réseau : aucune commande de pompe n'est rejouée depuis un cache. Sans connexion, une page « Vous êtes hors ligne » s'affiche.
- Les icônes (`static/irrigation/icons/`) sont générées depuis `logo pwa.png`.
- Un service worker exige HTTPS, sauf sur `localhost` / `127.0.0.1`. Pour tester l'installation sur un téléphone, il faut donc servir le site en HTTPS (par exemple via un tunnel).

## Fonctionnement

| Zone | Culture | Seuil min | Seuil cible | Débit | Durée max |
|---|---|---|---|---|---|
| Z01 | Tomates | 40 % | 55 % | 4 L/min | 10 min |
| Z02 | Pommes de terre | 35 % | 50 % | 4 L/min | 10 min |
| Z03 | Poivrons | 45 % | 60 % | 4 L/min | 10 min |
| Z04 | Carottes | 30 % | 45 % | 4 L/min | 10 min |
| Z05 | Fraises | 50 % | 65 % | 4 L/min | 10 min |

- **Mode AUTO (hystérésis)** :
  - humidité ≤ seuil min (`CRITICAL`) → ON ;
  - entre les deux seuils (`MONITORING`) → état conservé ;
  - humidité ≥ seuil cible (`NORMAL`) → OFF.
- **Mode MANUAL** : l'agriculteur pilote chaque pompe depuis « Gestion des zones ».
- **Commande confirmée** : Django publie sur `farm/zone/Z0x/command` (QoS 1) avec un `cmd_id`. La commande n'est validée qu'au retour de ce `cmd_id` sur `farm/zone/Z0x/state`. Sans retour sous 10 s, elle est annulée et une alerte est créée.
- **Protections** :
  - durée max dépassée, donnée invalide, ESP32 `OFFLINE` (LWT ou 30 s sans données) → pompe(s) OFF et alerte critique ;
  - arrêt d'urgence manuel ;
  - côté ESP32 : toutes les pompes sont coupées à chaque perte de connexion, avec une limite locale de 30 min.
- **Volume estimé** : V = Q × t (débit en L/min × durée), calculé à la fin de chaque irrigation.

## Déploiement en ligne (Render)

L'application peut être publiée sur Internet avec Render (`render.yaml`, `build.sh`, `start.sh`). Le guide pas à pas est dans [docs/DEPLOY_RENDER.md](docs/DEPLOY_RENDER.md).

## Tests

1. Tests unitaires et d'intégration Django (64 tests) :
```powershell
.\.venv\Scripts\python.exe django_app\manage.py test irrigation
```
2. Tests de bout en bout TEST-01 à TEST-10 (environ 1 min 30, chaîne isolée sur le port 1886) :
```powershell
.\.venv\Scripts\python.exe tests_e2e\run_e2e.py
```

La procédure de démonstration Wokwi pour chaque test est décrite dans [docs/TESTS.md](docs/TESTS.md).

## Variables d'environnement (facultatives)

Voir [.env.example](.env.example).

- `MQTT_HOST`, `MQTT_PORT`, `MQTT_TOPIC_PREFIX` : pour se passer du Mosquitto local, utilisez `broker.hivemq.com` avec le préfixe `sis-bnm26/`.
- `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `SQLITE_PATH`.
