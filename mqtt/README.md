# MQTT : broker local Mosquitto et pont vers HiveMQ

```
Wokwi (ESP32) ──► broker.hivemq.com ◄──pont──► Mosquitto local :1883 ◄── Django (Paho)
                  sis-bnm26/farm/...             farm/...
```

| Fichier | Rôle |
|---|---|
| `mosquitto.conf` | Listener `127.0.0.1:1883` et pont vers HiveMQ qui ajoute ou retire le préfixe `sis-bnm26/` |
| `topics.md` | Contrat MQTT : topics, QoS, messages retained, formats JSON, règle de confirmation |
| `test_publish.py` | Outil de test : écoute, envoi de commandes, télémétrie (y compris invalide), statut, faux ESP32 |

## 1. Une seule fois : libérer le port 1883

Mosquitto a été installé comme **service Windows** qui écoute déjà sur le port 1883 avec la configuration par défaut, donc **sans le pont**. Il faut l'arrêter pour lancer le broker du projet.

Ouvrez PowerShell **en administrateur** et lancez :

```powershell
Stop-Service mosquitto
```

```powershell
Set-Service mosquitto -StartupType Manual
```

La seconde commande empêche le service de redémarrer automatiquement avec Windows.

## 2. Lancer le broker du projet

Depuis la racine du projet, dans un terminal que vous laissez ouvert :

```powershell
& "C:\Program Files\mosquitto\mosquitto.exe" -c mqtt\mosquitto.conf -v
```

La sortie doit contenir `Connecting bridge bridge-hivemq-sis-bnm26 (broker.hivemq.com:1883)`.

## 3. Tests (environnement virtuel activé : `.\.venv\Scripts\Activate.ps1`)

| But | Commande |
|---|---|
| Voir tout le trafic local, y compris l'état du pont | `python mqtt\test_publish.py sub` |
| Commande avec confirmation | `python mqtt\test_publish.py cmd Z01 ON` |
| Faux ESP32, si Wokwi n'est pas lancé | `python mqtt\test_publish.py --target hivemq simulate` |
| Télémétrie personnalisée | `python mqtt\test_publish.py telemetry --zone Z01=15` |
| Télémétrie invalide (TEST-08) | `python mqtt\test_publish.py telemetry --invalid range` (autres valeurs : `missing`, `type`, `json`) |
| Simuler un statut | `python mqtt\test_publish.py status OFFLINE` |

Scénario de validation de la Phase 2, avec Wokwi lancé :

1. Lancez `sub` : vous devez voir `bridge/hivemq/state 1`, le statut `farm/status` `ONLINE` marqué `[retained]`, puis `farm/telemetry` toutes les 5 s.
2. Lancez `cmd Z01 ON` : la LED Z01 s'allume dans Wokwi et le terminal affiche `COMMANDE VALIDÉE`.
3. Arrêtez Wokwi, puis relancez `cmd Z02 ON` : le terminal affiche `ÉCHEC : aucune confirmation après 10 s`. Environ 45 s plus tard, `sub` affiche `farm/status` `OFFLINE`.
