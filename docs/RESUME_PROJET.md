# Smart Irrigation System
## Système IoT d'irrigation intelligente pour 5 zones agricoles

| | |
|---|---|
| **Module** | Internet des Objets (IoT) : mini-projet |
| **Année universitaire** | 2026 / 2027 |
| **Réalisé par** | BENMOSTEFA Abdennour |
| **Dépôt du code** | https://github.com/abdonoure19/Smart-Irrigation-System |
| **Type d'application** | IoT : capteurs → MQTT → serveur web → actionneurs |

---

## Sommaire

1. Présentation du projet
2. Objectifs
3. Architecture générale
4. Technologies et outils utilisés
5. Partie matérielle simulée (Wokwi / ESP32)
6. Communication MQTT
7. Serveur Django : logique métier
8. Base de données
9. Web service JSON (API)
10. Interface web et application mobile (PWA)
11. Sécurité
12. Tests et validation
13. Déploiement
14. Organisation du code
15. Limites et perspectives
16. Conclusion

---

## 1. Présentation du projet

**Smart Irrigation System** est un système IoT qui surveille l'humidité du sol de **5 zones de culture indépendantes** et pilote automatiquement leur irrigation.

Le système suit le principe « capteur → décision → action » :
- un microcontrôleur **ESP32** mesure l'humidité du sol de chaque zone, ainsi que la température et l'humidité de l'air ;
- il envoie ces mesures à un serveur par le protocole **MQTT** ;
- le serveur **Django** analyse les mesures et décide d'allumer ou d'éteindre chaque pompe ;
- il renvoie l'ordre à l'ESP32, qui l'exécute puis **confirme** l'état réel de la pompe.

L'agriculteur suit tout depuis une **application web responsive**, installable sur téléphone comme une application native (PWA). Il peut aussi piloter les pompes manuellement.

Le matériel est **simulé dans Wokwi**. Les 5 zones sont :

| Zone | Culture | Seuil min | Seuil cible | Débit pompe | Durée max |
|---|---|---|---|---|---|
| Z01 | Tomates | 40 % | 55 % | 4 L/min | 10 min |
| Z02 | Pommes de terre | 35 % | 50 % | 4 L/min | 10 min |
| Z03 | Poivrons | 45 % | 60 % | 4 L/min | 10 min |
| Z04 | Carottes | 30 % | 45 % | 4 L/min | 10 min |
| Z05 | Fraises | 50 % | 65 % | 4 L/min | 10 min |

---

## 2. Objectifs

- **Économiser l'eau** : irriguer uniquement quand le sol en a besoin, zone par zone.
- **Automatiser** l'irrigation par une règle d'**hystérésis**, sans intervention humaine.
- **Superviser à distance** : mesures en temps réel, historique, statistiques et alertes.
- **Garantir la sécurité** de l'installation : aucune pompe ne doit rester allumée par erreur.
- **Fiabiliser les commandes** : une commande n'est considérée comme exécutée qu'après confirmation de l'ESP32.
- **Gérer les accès** : rôles Administrateur et Agriculteur, avec des droits différents.

---

## 3. Architecture générale

```
┌──────────────────────┐        ┌────────────────────────┐        ┌──────────────────────────┐
│  ESP32 (Wokwi)       │  MQTT  │  Broker public HiveMQ  │  pont  │  Mosquitto local         │
│  5 capteurs de sol   │◄──────►│  broker.hivemq.com     │◄──────►│  127.0.0.1:1883          │
│  DHT22               │        │  préfixe sis-bnm26/    │        │  (bridge, remap préfixe) │
│  5 pompes (LEDs)     │        └────────────────────────┘        └────────────┬─────────────┘
└──────────────────────┘                                                       │ MQTT (Paho)
                                                                               ▼
                                   ┌───────────────────────────────────────────────────────┐
                                   │  Serveur Django                                       │
                                   │  • run_mqtt : réception, hystérésis, sécurités        │
                                   │  • Web (MVT) : 4 écrans + API JSON + PWA              │
                                   │  • SQLite : zones, mesures, irrigations, alertes      │
                                   └───────────────────────────┬───────────────────────────┘
                                                               │ HTTPS / AJAX
                                                               ▼
                                              Navigateur PC / téléphone (PWA)
```

Le système est organisé en **quatre couches** :

| Couche | Rôle | Réalisation |
|---|---|---|
| Perception | Mesurer et agir | ESP32, capteurs d'humidité, DHT22, pompes |
| Réseau | Transporter les messages | Wi-Fi, MQTT (HiveMQ et Mosquitto) |
| Traitement | Décider, mémoriser, protéger | Django, service `run_mqtt`, SQLite |
| Application | Superviser et piloter | Interface web responsive, PWA, API JSON |

**Pourquoi un pont Mosquitto ?** Wokwi ne peut joindre qu'un broker public sur Internet. Le Mosquitto local relie ce broker public au serveur Django : il retire le préfixe `sis-bnm26/` à l'entrée et le rajoute à la sortie. Côté serveur, les topics restent ainsi simples (`farm/...`). En ligne (Render), Django se connecte directement à HiveMQ.

---

## 4. Technologies et outils utilisés

### 4.1 Matériel et embarqué

| Élément | Utilisation |
|---|---|
| **ESP32 DevKit V1** | Microcontrôleur Wi-Fi, cœur du nœud IoT |
| **MicroPython 1.22** | Langage du firmware |
| **Potentiomètres** (× 5) | Simulent les capteurs d'humidité du sol (entrées analogiques ADC1) |
| **DHT22** | Capteur de température et d'humidité de l'air |
| **LEDs + résistances 220 Ω** (× 5) | Simulent les 5 pompes / électrovannes |
| **Wokwi** | Simulateur en ligne de l'ESP32 et du montage électronique |
| `umqtt.simple` | Bibliothèque client MQTT pour MicroPython |

### 4.2 Communication

| Élément | Utilisation |
|---|---|
| **MQTT** | Protocole publish/subscribe léger, adapté à l'IoT |
| **HiveMQ** (broker public) | Broker joignable depuis Wokwi |
| **Eclipse Mosquitto 2.x** | Broker local avec pont vers HiveMQ |
| **Paho MQTT 2.2** (Python) | Client MQTT côté serveur Django |
| **JSON** | Format de tous les messages |

### 4.3 Serveur et données

| Élément | Utilisation |
|---|---|
| **Python 3.12** | Langage du serveur |
| **Django 5.2** | Framework web, architecture **MVT** (Modèle – Vue – Template) |
| **SQLite** | Base de données relationnelle embarquée |
| **Gunicorn** | Serveur d'application en production |
| **WhiteNoise** | Distribution des fichiers statiques (CSS, JS, icônes) en production |

### 4.4 Interface utilisateur

| Élément | Utilisation |
|---|---|
| **HTML5 / CSS3** | Gabarits Django et design system personnalisé |
| **Bootstrap 5.3** | Grille responsive et composants |
| **Bootstrap Icons** | Icônes de l'interface |
| **Police Inter** | Typographie moderne et lisible |
| **JavaScript (ES2020)** | Actualisation AJAX (Fetch API) toutes les 3 s, sans rechargement |
| **Chart.js 4** | Graphiques de l'historique |
| **PWA** : manifeste et service worker | Installation sur téléphone et page hors ligne |

### 4.5 Outils de développement et de déploiement

| Outil | Utilisation |
|---|---|
| **Éditeur de code et Claude Code** | Écriture du code, développement assisté |
| **Environnement virtuel Python** (`venv`) et **pip** | Isolation et installation des dépendances |
| **Git** et **GitHub** | Gestion de versions et hébergement du code |
| **Render** | Hébergement public de l'application (HTTPS) |
| **unittest** (Django TestCase) | 64 tests unitaires et d'intégration |
| Banc **E2E** maison (`tests_e2e/run_e2e.py`) | Tests de bout en bout TEST-01 à TEST-10 |
| `mosquitto_pub` / `mosquitto_sub`, `test_publish.py` | Tests et observation du trafic MQTT, faux ESP32 |
| **Pillow** | Génération des icônes de l'application depuis le logo |

---

## 5. Partie matérielle simulée (Wokwi / ESP32)

### 5.1 Câblage

| Zone | Capteur de sol (ADC1) | Pompe (LED) |
|---|---|---|
| Z01 | GPIO36 (VP) | GPIO25 |
| Z02 | GPIO39 (VN) | GPIO26 |
| Z03 | GPIO34 | GPIO27 |
| Z04 | GPIO35 | GPIO14 |
| Z05 | GPIO32 | GPIO13 |
| DHT22 | GPIO4 | – |

Les capteurs utilisent uniquement l'**ADC1**, car l'ADC2 de l'ESP32 est inutilisable quand le Wi-Fi est actif.

### 5.2 Fonctionnement du firmware

1. **Connexion** au Wi-Fi (`Wokwi-GUEST`), puis au broker MQTT avec un **LWT** (Last Will and Testament) qui annonce `OFFLINE` en cas de disparition.
2. **Publication** de l'état `ONLINE` (message retained) et de l'état réel des 5 pompes (`SYNC`).
3. **Toutes les 5 s** : lecture des 5 capteurs et du DHT22, puis envoi de la télémétrie JSON.
4. **Réception des commandes** `ON` / `OFF` par zone. L'ESP32 les place dans une file, les exécute, puis publie la confirmation avec le même `cmd_id`.

### 5.3 Sécurités embarquées

- Au démarrage, toutes les pompes sont éteintes.
- En cas de perte du Wi-Fi ou de MQTT, toutes les pompes sont coupées immédiatement. L'ESP32 se reconnecte avec un délai croissant (1, 2, 4… jusqu'à 30 s).
- **Coupure de dernier recours** : aucune pompe ne reste allumée plus de 30 min, même si le serveur ne répond plus.
- Une commande invalide est rejetée et signalée (`INVALID_COMMAND`).

---

## 6. Communication MQTT

### 6.1 Topics

| Topic (côté serveur) | Sens | QoS | Retained | Contenu |
|---|---|---|---|---|
| `farm/telemetry` | ESP32 → serveur | 0 | non | Mesures des 5 zones, température, humidité de l'air, signal Wi-Fi |
| `farm/status` | ESP32 → serveur | 1 | oui | `ONLINE` / `OFFLINE` (LWT) |
| `farm/zone/Z0x/command` | serveur → ESP32 | 1 | non | Ordre `ON` / `OFF` avec un identifiant `cmd_id` |
| `farm/zone/Z0x/state` | ESP32 → serveur | 1 | oui | État réel de la pompe et motif |

Sur le broker public, tous les topics portent le préfixe **`sis-bnm26/`**, pour éviter toute collision avec d'autres utilisateurs.

### 6.2 Exemple de télémétrie

```json
{
  "device_id": "ESP32_FARM_01", "seq": 12, "uptime_s": 63,
  "temperature": 28.5, "air_humidity": 42.0, "rssi": -60,
  "zones": {
    "Z01": {"soil_moisture": 20.0, "raw": 819,  "pump": "OFF"},
    "Z02": {"soil_moisture": 60.0, "raw": 2457, "pump": "OFF"}
  }
}
```

### 6.3 Commande confirmée (accusé de réception applicatif)

```
Django ──command {action:"ON", cmd_id:"Z02-…"}──► ESP32
Django ◄──state {pump:"ON", reason:"COMMAND", cmd_id:"Z02-…"}── ESP32
```

- La commande est **en attente** tant que l'ESP32 n'a pas renvoyé le même `cmd_id`.
- Sans retour **sous 10 s**, la commande est annulée, l'état reste inchangé et une alerte « Commande non confirmée » est créée.
- Motifs possibles dans `state` :
  - `COMMAND` : commande exécutée ;
  - `SYNC` : état republié après une (re)connexion ;
  - `HARD_MAX` : coupure de sécurité après 30 min ;
  - `INVALID_COMMAND` : commande rejetée.

---

## 7. Serveur Django : logique métier

La logique est concentrée dans le composant d'analyse (`services/analysis.py`), appelé par le service **`run_mqtt`**. Ce service est une commande Django lancée dans un processus séparé. Il s'abonne aux topics, traite chaque message et exécute **chaque seconde** les contrôles de sécurité. Un verrou garantit qu'**une seule instance** tourne à la fois.

### 7.1 Mode AUTO : hystérésis

| Humidité mesurée | État de la zone | Action sur la pompe |
|---|---|---|
| ≤ seuil min | **CRITICAL** (critique) | **ON** |
| entre seuil min et seuil cible | **MONITORING** (surveillance) | état **conservé** |
| ≥ seuil cible | **NORMAL** | **OFF** |

L'hystérésis évite les allumages et extinctions répétés de la pompe autour d'un seuil unique.

*Exemple (Z01, seuils 40 / 55 %)* :
1. À 38 % (critique), la pompe s'allume.
2. À 47 % (surveillance), elle reste allumée.
3. À 55 %, la cible est atteinte et elle s'éteint.
4. Si l'humidité redescend à 47 %, elle reste éteinte jusqu'à repasser sous 40 %.

### 7.2 Mode MANUAL

L'agriculteur commande directement chaque pompe (ON / OFF) depuis l'écran « Gestion des zones ». Le mode AUTO n'intervient plus sur cette zone.

### 7.3 Volume d'eau estimé

À la fin de chaque irrigation, le volume consommé est calculé :

> **V = Q × t** (volume en litres = débit en L/min × durée en minutes)

*Exemple* : 4 L/min pendant 4 min 30 s donne V = 4 × 4,5 = **18 L**.

### 7.4 Protections de sécurité

| Situation | Réaction du serveur |
|---|---|
| **Durée maximale dépassée** | Pompe coupée, alerte critique. Le mode AUTO ne relance pas la zone tant que l'alerte n'est pas résolue |
| **Donnée invalide** (JSON illisible, valeur hors plage, zone manquante) | Mesure rejetée, pompe de la zone concernée coupée, alerte |
| **ESP32 hors ligne** (LWT, ou 30 s sans télémétrie) | Toutes les pompes considérées OFF, irrigations clôturées, alerte critique, démarrage impossible |
| **Commande non confirmée** sous 10 s | Commande annulée, alerte |
| **Température ≥ 40 °C** | Alerte d'avertissement |
| **Arrêt d'urgence** (bouton) | Toutes les zones passent en MANUAL et toutes les pompes sont coupées |

### 7.5 Types d'alertes

Humidité critique, Température élevée, Capteur indisponible, Donnée invalide, Durée maximale dépassée, ESP32 déconnecté, Commande non confirmée, Commande rejetée, Arrêt d'urgence.

Chaque alerte a une sévérité : **Info**, **Avertissement** ou **Critique**. Les alertes identiques ne sont pas créées en double.

---

## 8. Base de données

La base est **SQLite**, gérée par l'ORM Django. Elle contient 5 tables métier :

| Table | Contenu principal |
|---|---|
| `zones` | Code, culture, seuils min et cible, mode, débit, durée max, état de la pompe, dernière humidité, commande en attente |
| `sensor_readings` | Historique des mesures : humidité du sol par zone, température, humidité de l'air, horodatage |
| `irrigation_events` | Chaque irrigation : début, fin, durée, débit, **volume**, mode, motif d'arrêt, auteur |
| `alerts` | Type, sévérité, zone ou appareil concerné, message, date, résolution (date et auteur) |
| `devices` | ESP32 : identifiant, statut ONLINE / OFFLINE, dernier signe de vie |

Contraintes et règles :
- le seuil min doit être **strictement inférieur** au seuil cible ;
- les plages de valeurs sont validées ;
- les 5 zones, l'ESP32 et les rôles sont créés automatiquement par les **migrations**.

**Motifs d'arrêt d'une irrigation** : seuil cible atteint, arrêt manuel, durée maximale dépassée, ESP32 hors ligne, arrêt d'urgence, donnée invalide, arrêt signalé par l'ESP32.

---

## 9. Web service JSON (API)

Toutes les routes sont sous `/api/`. Elles sont protégées par la session Django et le jeton **CSRF**.

| Service | Méthode et URL | Droit requis |
|---|---|---|
| Liste et détail des zones | `GET /api/zones`, `GET /api/zones/{code}` | connecté |
| Modifier les seuils | `PUT /api/zones/{code}/thresholds` | Administrateur |
| Changer le mode | `PUT /api/zones/{code}/mode` | pilotage |
| Commander une pompe | `POST /api/zones/{code}/irrigation` | pilotage |
| Mesures | `GET /api/readings`, `GET /api/readings/series` | connecté |
| Journal des irrigations | `GET /api/irrigations` | connecté |
| Alertes | `GET /api/alerts`, `PUT /api/alerts/{id}/resolve` | connecté / résolution |
| Statistiques | `GET /api/statistics` | connecté |
| État de l'ESP32 | `GET /api/device/status` | connecté |
| Tableau de bord | `GET /api/dashboard` | connecté |
| Arrêt d'urgence | `POST /api/emergency-stop` | pilotage |

Codes de réponse :
- **202** : commande acceptée, en attente de confirmation ;
- **400** : donnée invalide ;
- **401** : non connecté ;
- **403** : droit insuffisant ;
- **409** : conflit (zone en AUTO, ESP32 hors ligne) ;
- **503** : broker injoignable.

---

## 10. Interface web et application mobile (PWA)

### 10.1 Les 4 écrans

| Écran | Contenu |
|---|---|
| **Dashboard** | État de l'ESP32 (en ligne, température, humidité, Wi-Fi). 6 indicateurs : pompes actives, zones critiques, humidité moyenne, eau du jour, zones en AUTO, alertes ouvertes. Cartes des 5 zones et dernières alertes |
| **Gestion des zones** | Pour chaque zone : humidité, jauge avec les seuils, état, pompe, mode AUTO / MANUAL, boutons ON / OFF avec suivi de la confirmation, arrêt d'urgence |
| **Historique** | Filtres (zone, 1 h / 6 h / 24 h / 7 j / 30 j, dates). Totaux (eau, activations, durée, température). Graphiques : humidité du sol par zone, température, humidité de l'air, consommation d'eau par jour. Statistiques par zone et journal des irrigations |
| **Configuration** | Seuils, débits et durées max des 5 zones (modifiables par l'Administrateur), gestion des alertes, règles de sécurité |

Les données s'actualisent **toutes les 3 s en AJAX**, sans recharger la page. Une bannière signale toute perte de connexion avec le serveur.

### 10.2 Design

- **Design moderne et professionnel**, aux couleurs du logo :
  - vert profond pour la navigation ;
  - vert feuille pour les actions ;
  - bleu eau pour l'humidité ;
  - vert lime pour les accents.
- **Couleurs d'état réservées** : rouge pour Critique, orange pour Surveillance, vert pour Normal. Chaque état est toujours accompagné d'une icône et d'un libellé.
- **Graphiques** : une couleur fixe par zone, quel que soit le filtre, une légende, et un seul axe vertical par graphique.
- **Responsive** :
  - sur ordinateur, une barre latérale ;
  - sur téléphone, une barre supérieure et une **barre d'onglets en bas d'écran** ;
  - les tableaux deviennent des cartes sur petit écran, et les boutons sont plus grands pour le doigt.

### 10.3 Progressive Web App

- **Installable** sur Android, iPhone et ordinateur, avec l'icône du projet. Elle s'ouvre en plein écran comme une application native.
- **Manifeste** : nom, couleurs, icônes standard et « maskable », raccourcis vers Zones et Historique.
- **Service worker** :
  - met en cache l'interface ;
  - fait toujours passer les **données et les commandes par le réseau**, pour qu'aucune commande de pompe ne soit rejouée depuis un cache ;
  - affiche une page « Vous êtes hors ligne » sans connexion.

---

## 11. Sécurité

| Domaine | Mesure |
|---|---|
| Authentification | Connexion obligatoire sur toutes les pages et l'API (sessions Django) |
| Autorisations | **Administrateur** : tous les droits, y compris la modification des seuils. **Agriculteur** : consultation, pilotage des pompes, résolution des alertes |
| Attaques web | Protection **CSRF** sur les formulaires et l'API, cookies `HttpOnly`, échappement HTML des données affichées |
| Production | `DEBUG` désactivé, clé secrète en variable d'environnement, HTTPS, cookies sécurisés |
| Validation | Toutes les données des capteurs et des formulaires sont vérifiées (types, plages, cohérence des seuils) |
| Sécurité physique | Coupures automatiques côté serveur et côté ESP32 (voir §5.3 et §7.4) |
| Secrets MQTT | Les identifiants restent uniquement côté serveur, jamais dans le navigateur |

---

## 12. Tests et validation

### 12.1 Tests unitaires et d'intégration : 64 tests

Ils couvrent les modèles, l'hystérésis, la validation, les alertes, les sécurités, l'API (codes 401 / 403 / 400 / 409…), les pages, les droits, la configuration et la PWA.

```
python django_app/manage.py test irrigation      →  Ran 64 tests … OK
```

### 12.2 Tests de bout en bout : TEST-01 à TEST-10

Un banc automatique lance une chaîne complète **isolée** :
- un broker Mosquitto dédié ;
- une base temporaire ;
- le vrai service `run_mqtt` ;
- un faux ESP32 qui respecte le contrat MQTT.

Résultat : **10 scénarios sur 10 réussis, 66 vérifications**.

| Test | Exigence vérifiée |
|---|---|
| TEST-01 | Connexion de l'ESP32, statut ONLINE / OFFLINE (LWT) |
| TEST-02 | Collecte périodique des mesures |
| TEST-03 | Hystérésis : ≤ seuil min → pompe ON (Z01, Z03, Z05) |
| TEST-04 | Entre les seuils → état conservé ; ≥ cible → OFF ; volume V = Q × t |
| TEST-05 | Mode MANUAL et commande confirmée |
| TEST-06 | Commande non confirmée → annulée au bout de 10 s |
| TEST-07 | Durée maximale → coupure automatique et alerte |
| TEST-08 | Rejet des données invalides et mise en sécurité |
| TEST-09 | ESP32 hors ligne → alerte critique et pompes OFF |
| TEST-10 | Application sécurisée (authentification, CSRF, rôles) et écrans |

Chaque scénario dispose aussi d'une **procédure manuelle de démonstration dans Wokwi** (fichier `docs/TESTS.md`).

---

## 13. Déploiement

### 13.1 En local (Windows)

Trois terminaux sont nécessaires :
1. le broker Mosquitto avec le pont vers HiveMQ ;
2. le service `run_mqtt` ;
3. le serveur web Django.

On lance ensuite la simulation dans Wokwi.

### 13.2 En ligne (Render)

L'application est publiée sur Internet grâce à **Render** :
- Render construit le projet à partir du dépôt GitHub (`render.yaml`, `build.sh`, `start.sh`) ;
- un seul service web exécute `run_mqtt`, connecté directement à HiveMQ, et le serveur **Gunicorn** ;
- l'URL est publique et en **HTTPS** (`https://…onrender.com`), ce qui permet d'installer la PWA sur téléphone ;
- chaque `git push` redéploie automatiquement l'application.

Principales variables d'environnement :

| Variable | Rôle |
|---|---|
| `DJANGO_SECRET_KEY` et `DJANGO_DEBUG=False` | Mode production |
| `MQTT_HOST`, `MQTT_PORT`, `MQTT_TOPIC_PREFIX` | Connexion au broker HiveMQ |
| `DJANGO_SUPERUSER_USERNAME`, `_PASSWORD`, `_EMAIL` | Création automatique du compte administrateur |
| `SQLITE_PATH` | Emplacement de la base (disque persistant, en option) |

Le guide pas à pas est dans `docs/DEPLOY_RENDER.md`.

---

## 14. Organisation du code

```
Smart-Irrigation-System/
├── simulation/wokwi/        diagram.json, main.py, config.py   (firmware MicroPython)
├── mqtt/                    mosquitto.conf (pont), topics.md, test_publish.py
├── django_app/
│   ├── smart_irrigation/    settings.py, urls.py               (configuration du projet)
│   └── irrigation/
│       ├── models.py        5 tables
│       ├── services/        analysis.py (logique métier), mqtt_client.py
│       ├── management/commands/run_mqtt.py   (service MQTT)
│       ├── api_views.py     web service JSON
│       ├── views.py, forms.py, pwa.py
│       ├── templates/       4 écrans, connexion, page hors ligne, service worker
│       ├── static/          CSS, JavaScript, icônes
│       └── tests/           64 tests
├── tests_e2e/run_e2e.py     banc TEST-01 à TEST-10
├── docs/                    API, tests, résultats, déploiement, ce résumé
├── database/                base SQLite
├── render.yaml, build.sh, start.sh, requirements.txt
└── README.md
```

Le projet compte environ **5 700 lignes** de code (Python, MicroPython, JavaScript, HTML, CSS).

---

## 15. Limites et perspectives

**Limites actuelles**
- Le matériel est simulé : les potentiomètres remplacent de vrais capteurs capacitifs et les LEDs remplacent de vraies pompes.
- Le broker HiveMQ public n'est pas authentifié. C'est acceptable pour un projet pédagogique, mais pas en production.
- Avec le plan gratuit de Render, le service se met en veille après 15 min sans visite et la base SQLite est réinitialisée à chaque redémarrage.

**Améliorations possibles**
- Matériel réel : capteurs capacitifs, relais et électrovannes, alimentation solaire.
- Broker privé avec **TLS**, identifiants et ACL.
- Base **PostgreSQL** pour la production.
- **Notifications push**, SMS ou e-mail sur alerte critique.
- Intégration des **prévisions météo** : ne pas irriguer avant une pluie annoncée.
- Calibration des seuils par type de sol et par culture, et apprentissage des besoins en eau.
- Plusieurs ESP32 et plusieurs exploitations.

---

## 16. Conclusion

Smart Irrigation System met en œuvre une **chaîne IoT complète**, du capteur jusqu'à l'application mobile :
- acquisition des mesures sur ESP32 ;
- transport fiable par MQTT ;
- décision automatique par hystérésis ;
- commandes confirmées et protections de sécurité à plusieurs niveaux ;
- traçabilité dans une base de données ;
- supervision depuis une application web moderne, responsive et installable.

Le système est **testé automatiquement** (64 tests unitaires, 10 scénarios de bout en bout) et **déployable publiquement**. Il constitue une base solide pour une installation réelle d'irrigation intelligente, économe en eau.
