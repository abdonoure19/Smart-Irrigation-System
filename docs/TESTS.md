# Plan de tests : TEST-01 à TEST-10

La conception (§2.9) prévoit de valider l'intégration de bout en bout par 10 scénarios. Chaque scénario est vérifié de deux façons :

1. **Automatiquement**, par le banc [`tests_e2e/run_e2e.py`](../tests_e2e/run_e2e.py).
   - Il lance une chaîne complète **isolée** : un broker Mosquitto sur le port 1886, une base SQLite temporaire, le **vrai** service `run_mqtt` et un faux ESP32 qui respecte le même contrat MQTT que le firmware.
   - Il n'affecte ni votre base ni votre broker.
   - Durée : environ 1 min 30. Le rapport est écrit dans [TESTS_RESULTS.md](TESTS_RESULTS.md).
2. **Manuellement avec Wokwi**, pour la démonstration, en suivant les procédures ci-dessous.

S'y ajoutent **64 tests unitaires Django**, lancés avec `manage.py test irrigation` : modèles, analyse, API, pages, configuration.

```powershell
.\.venv\Scripts\python.exe tests_e2e\run_e2e.py
```
```powershell
.\.venv\Scripts\python.exe django_app\manage.py test irrigation
```

## Préparation de la démonstration Wokwi

Ouvrez trois terminaux dans `D:\SmartIrrigation` :

| Terminal | Commande |
|---|---|
| 1. Broker et pont | `& "C:\Program Files\mosquitto\mosquitto.exe" -c mqtt\mosquitto.conf -v` |
| 2. Service MQTT | `.\.venv\Scripts\python.exe django_app\manage.py run_mqtt` |
| 3. Serveur web | `.\.venv\Scripts\python.exe django_app\manage.py runserver` |

Ensuite :
- lancez la simulation Wokwi (`simulation/wokwi/`) ;
- ouvrez <http://127.0.0.1:8000> ;
- en option, dans un 4e terminal, lancez `.\.venv\Scripts\python.exe mqtt\test_publish.py sub` pour voir tout le trafic MQTT.

## Scénarios

| ID | Exigence de la conception | Procédure Wokwi (manuelle) | Résultat attendu |
|---|---|---|---|
| **TEST-01** | Connexion ESP32, statut `ONLINE`/`OFFLINE` (LWT) | Lancer la simulation | Console série : `[WiFi] connecté` puis `[MQTT] connecté`. Dashboard : **ESP32 ONLINE**. `farm/status` est marqué retained |
| **TEST-02** | Collecte périodique (5 sols + DHT22), QoS 0 | Attendre 10 s, tourner un potentiomètre, modifier le DHT22 | Une ligne `[TEL]` toutes les 5 s. Les valeurs changent sur le Dashboard en moins de 3 s. Les mesures apparaissent dans `/admin` > Mesures |
| **TEST-03** | Hystérésis : ≤ seuil min → ON | Valeurs de départ des potentiomètres (20/60/32/45/25 %) | Les LEDs **Z01, Z03 et Z05 s'allument**, Z02 et Z04 restent éteintes (tableau de la conception, p. 1). Les cartes affichent « Critique » et « Pompe ON » |
| **TEST-04** | Hystérésis : entre les seuils → état conservé ; ≥ cible → OFF, V = Q × t | Tourner Z01 vers 47 %, puis au-delà de 55 % | À 47 % : la LED reste allumée (« Surveillance »). À ≥ 55 % : la LED s'éteint. L'Historique affiche le motif « Seuil cible atteint » et le volume |
| **TEST-05** | Mode MANUAL, commande confirmée | Gestion des zones : Z02 → MANUAL → ON, puis OFF | Les boutons ON/OFF sont désactivés en AUTO. Après ON : « en attente de confirmation », puis la LED Z02 s'allume et la notification « confirmée par l'ESP32 » apparaît |
| **TEST-06** | Une commande n'est validée qu'après confirmation sur `state` | Mettre Wokwi en **pause** (⏸), puis Z02 ON | La carte reste « en attente ». Au bout de 10 s, la commande est annulée, l'état reste OFF et une alerte « Commande non confirmée » est créée |
| **TEST-07** | Durée maximale d'irrigation | Configuration : durée max de Z02 = 1 min ; Z02 MANUAL → ON | Au bout d'environ 60 s, la pompe est coupée automatiquement. Alerte critique « Durée maximale dépassée » et motif MAX_DURATION. En AUTO, la zone ne redémarre pas tant que l'alerte n'est pas résolue |
| **TEST-08** | Rejet des données invalides et mise en sécurité | `python mqtt\test_publish.py --target hivemq telemetry --invalid range` (puis `json`, `missing`, `type`) | Alerte « Donnée invalide ». Aucune mesure n'est enregistrée pour la zone fautive. Si sa pompe était ON, elle est coupée |
| **TEST-09** | ESP32 `OFFLINE` → alerte critique et mise en sécurité | Arrêter la simulation (■) pendant qu'une pompe est ON | Environ 30 à 45 s plus tard : ESP32 **OFFLINE**, alerte critique, toutes les pompes OFF, irrigations clôturées. Le bouton ON est inactif. Au redémarrage : ONLINE, puis états `SYNC` |
| **TEST-10** | Application web sécurisée (auth, CSRF, rôles), 4 écrans, Chart.js | Se déconnecter puis ouvrir `/zones/`. Se connecter en Agriculteur, puis en Administrateur | Sans connexion : redirection vers la page de connexion. L'Agriculteur pilote les zones mais voit la Configuration en lecture seule. L'Administrateur modifie les seuils (min ≥ cible refusé). Les graphiques et les statistiques de l'Historique sont cohérents |

## Ce que vérifie le banc automatique

Le détail des 66 vérifications figure dans [TESTS_RESULTS.md](TESTS_RESULTS.md). Les plus importantes :

- **TEST-01** : `Device` passe ONLINE ; les 5 états `SYNC` sont reçus.
- **TEST-03** : exactement Z01, Z03 et Z05 sont à ON, confirmées par l'ESP32, avec 3 irrigations ouvertes.
- **TEST-04** : aucune commande n'est envoyée en MONITORING ; à l'arrêt, le volume vaut exactement débit × durée.
- **TEST-06** : la commande est encore en attente au bout de 3 s, puis expire à 10 s, sans changer l'état réel.
- **TEST-07** : la pompe est coupée entre 58 et 70 s, avec une alerte critique.
- **TEST-08** : JSON illisible, appareil inconnu, valeur hors plage et zone manquante sont rejetés, la pompe concernée est coupée et les zones valides sont conservées.
- **TEST-09** : coupure TCP brutale, LWT reçu, pompes OFF, commande ON refusée (409), puis reconnexion.
- **TEST-10** : 401 sans session, 403 sans jeton CSRF, 403 pour un rôle insuffisant, 400 pour un seuil invalide, 4 pages en 200, statistiques égales à la somme des irrigations.

## Limites connues

- Dans le banc, l'ESP32 est **simulé** : le firmware MicroPython lui-même se valide avec la procédure Wokwi ci-dessus.
- Le broker public HiveMQ n'a pas d'authentification : n'importe qui connaissant le préfixe `sis-bnm26/` peut publier. C'est acceptable pour une simulation pédagogique, à remplacer en production par TLS, identifiants et ACL (voir `mqtt/topics.md`).
- La durée max ne peut pas descendre sous 1 min : c'est volontaire, et c'est pourquoi TEST-07 attend 60 s.
