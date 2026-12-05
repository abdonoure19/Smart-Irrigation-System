# Simulation Wokwi : ESP32 en MicroPython

## Fichiers

| Fichier | Rôle |
|---|---|
| `diagram.json` | Montage : ESP32 DevKit V1, 5 potentiomètres (capteurs de sol), DHT22, 5 LEDs avec résistances de 220 Ω (pompes) |
| `main.py` | Firmware : Wi-Fi, MQTT, télémétrie, commandes, confirmation d'état, sécurités |
| `config.py` | Paramètres : Wi-Fi, broker, préfixe `sis-bnm26/`, broches, périodes |

## Câblage

| Zone | Culture | Capteur (ADC1) | Pompe (LED) | Valeur initiale du potentiomètre |
|---|---|---|---|---|
| Z01 | Tomates | GPIO36 (VP) | GPIO25 | ≈ 20 % |
| Z02 | Pommes de terre | GPIO39 (VN) | GPIO26 | ≈ 60 % |
| Z03 | Poivrons | GPIO34 | GPIO27 | ≈ 32 % |
| Z04 | Carottes | GPIO35 | GPIO14 | ≈ 45 % |
| Z05 | Fraises | GPIO32 | GPIO13 | ≈ 25 % |

Le DHT22 est sur GPIO4 (valeurs initiales : 28,5 °C et 42 %).

## Importer le projet dans Wokwi

1. Ouvrez <https://wokwi.com/projects/new/micropython-esp32>.
2. Remplacez le contenu de `main.py` et de `diagram.json` par celui des fichiers de ce dossier.
3. Créez un fichier `config.py` (flèche à côté de l'onglet, puis « New file ») et collez son contenu.
4. Lancez la simulation (bouton ▶). Pour garder le projet, connectez-vous puis cliquez sur « Save ».

## Topics MQTT (broker `broker.hivemq.com:1883`)

| Topic | Sens | QoS / retained | Contenu |
|---|---|---|---|
| `sis-bnm26/farm/telemetry` | ESP32 → serveur | QoS 0 | Télémétrie JSON envoyée toutes les 5 s |
| `sis-bnm26/farm/status` | ESP32 → serveur | QoS 1, retained, LWT | `{"device_id":"ESP32_FARM_01","status":"ONLINE"}` ou `"OFFLINE"` |
| `sis-bnm26/farm/zone/Z0x/command` | serveur → ESP32 | QoS 1 | `{"action":"ON","cmd_id":"abc"}` (le texte brut `ON` ou `OFF` est aussi accepté) |
| `sis-bnm26/farm/zone/Z0x/state` | ESP32 → serveur | QoS 1, retained | `{"zone":"Z01","pump":"ON","reason":"COMMAND","cmd_id":"abc",...}` |

Exemple de télémétrie :

```json
{"device_id":"ESP32_FARM_01","seq":12,"uptime_s":63,"temperature":28.5,"air_humidity":42.0,"rssi":-60,
 "zones":{"Z01":{"soil_moisture":20.0,"raw":819,"pump":"OFF"}, "...":"..."}}
```

Valeurs possibles de `reason` dans les messages d'état :
- `COMMAND` : la commande a été exécutée ;
- `SYNC` : état republié après une (re)connexion ;
- `HARD_MAX` : coupure de sécurité locale après 30 min ;
- `INVALID_COMMAND` : commande rejetée, l'état est inchangé.

## Sécurités côté ESP32

- Au démarrage, toutes les pompes sont éteintes.
- Si le Wi-Fi ou MQTT est perdu, toutes les pompes sont éteintes. L'ESP32 se reconnecte avec un délai croissant (1, 2, 4… jusqu'à 30 s), puis republie l'état réel des pompes (`SYNC`).
- Si l'ESP32 disparaît, le broker publie le LWT `OFFLINE` sur `farm/status` après environ 45 s (1,5 × keepalive).
- Aucune pompe ne reste allumée plus de 30 min (`HARD_MAX_ON_S`), quel que soit le serveur.

## Tester la Phase 1 (sans Django)

1. Lancez la simulation. La console série doit afficher `[WiFi] connecté`, `[MQTT] connecté`, puis une ligne `[TEL]` toutes les 5 s.
2. Ouvrez le client web HiveMQ (<https://www.hivemq.com/demos/websocket-client/>), cliquez sur **Connect**, puis ajoutez l'abonnement `sis-bnm26/farm/#`.
   - Vous devez recevoir `status` à `ONLINE`, les 5 messages `state` avec `SYNC`, puis la télémétrie.
3. Tournez un potentiomètre : la valeur `soil_moisture` de la zone correspondante change. Cliquez sur le DHT22 pour modifier la température.
4. Publiez sur `sis-bnm26/farm/zone/Z01/command` le message `{"action":"ON","cmd_id":"t1"}`. La LED Z01 s'allume et un message `state` avec `"pump":"ON"` et `"cmd_id":"t1"` arrive. Faites de même avec `OFF`.
5. Publiez `{"action":"FOO"}` : vous recevez un `state` avec `INVALID_COMMAND` et la LED ne change pas.
6. Arrêtez la simulation : environ 45 s plus tard, `farm/status` passe à `OFFLINE`.
