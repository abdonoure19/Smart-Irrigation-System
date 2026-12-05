# Résultats des tests de bout en bout (TEST-01 à TEST-10)

*Généré par `tests_e2e/run_e2e.py` le 05/12/2026 à 16:12.*

Chaîne testée : broker Mosquitto, faux ESP32 (même contrat MQTT que le firmware Wokwi), service `run_mqtt`, web service et pages Django, base SQLite. L'ESP32 est simulé par le banc ; la procédure Wokwi manuelle est décrite dans [TESTS.md](TESTS.md).

**Bilan : 10/10 scénarios réussis.**

| Test | Scénario | Résultat | Durée |
|---|---|---|---|
| TEST-01 | Connexion ESP32 au broker, statut ONLINE (retained) et LWT configuré | ✅ PASS | 0.3 s |
| TEST-02 | Télémétrie JSON reçue, validée et stockée (5 zones + DHT22) | ✅ PASS | 0.3 s |
| TEST-03 | Hystérésis AUTO : humidité ≤ seuil min => pompe ON confirmée (Z01, Z03, Z05) | ✅ PASS | 0.0 s |
| TEST-04 | Hystérésis : MONITORING conserve l'état, seuil cible => OFF + volume V = Q × t | ✅ PASS | 1.4 s |
| TEST-05 | Mode MANUAL depuis le web : ON/OFF confirmés par l'ESP32 ; refus en AUTO | ✅ PASS | 0.5 s |
| TEST-06 | Commande non confirmée : reste en attente puis expire (alerte), état inchangé | ✅ PASS | 10.8 s |
| TEST-07 | Durée maximale : arrêt de sécurité automatique + alerte critique | ✅ PASS | 61.4 s |
| TEST-08 | Données invalides rejetées (JSON, plage, zone manquante, appareil inconnu) + mise en sécurité | ✅ PASS | 1.9 s |
| TEST-09 | Perte de l'ESP32 : LWT OFFLINE, alerte critique, pompes en sécurité, reprise | ✅ PASS | 1.6 s |
| TEST-10 | Application web : authentification, CSRF, rôles, validation, pages et statistiques | ✅ PASS | 0.2 s |

## TEST-01 — Connexion ESP32 au broker, statut ONLINE (retained) et LWT configuré

- ✅ Device ESP32_FARM_01 passe ONLINE
- ✅ GET /api/device/status = ONLINE
- ✅ états SYNC reçus : 5 pompes OFF

## TEST-02 — Télémétrie JSON reçue, validée et stockée (5 zones + DHT22)

- ✅ 5 mesures enregistrées dans sensor_readings
- ✅ Z01 : humidité 20.0 % enregistrée
- ✅ Z02 : humidité 60.0 % enregistrée
- ✅ Z03 : humidité 32.0 % enregistrée
- ✅ Z04 : humidité 45.0 % enregistrée
- ✅ Z05 : humidité 25.0 % enregistrée
- ✅ température / humidité air stockées

## TEST-03 — Hystérésis AUTO : humidité ≤ seuil min => pompe ON confirmée (Z01, Z03, Z05)

- ✅ Z01, Z03, Z05 ON ; Z02, Z04 OFF (tableau de la conception)
- ✅ LEDs du faux ESP32 allumées
- ✅ 3 irrigations ouvertes
- ✅ états CRITICAL / NORMAL calculés

## TEST-04 — Hystérésis : MONITORING conserve l'état, seuil cible => OFF + volume V = Q × t

- ✅ Z01 à 47 % : MONITORING
- ✅ aucune commande : pompe reste ON
- ✅ Z01 à 56 % (≥ 55) : pompe OFF confirmée
- ✅ motif d'arrêt TARGET_REACHED
- ✅ volume 0.07 L = 4.0 L/min × 1 s

## TEST-05 — Mode MANUAL depuis le web : ON/OFF confirmés par l'ESP32 ; refus en AUTO

- ✅ commande manuelle refusée en mode AUTO (409)
- ✅ Z02 passe en MANUAL
- ✅ POST ON : 202 en attente de confirmation
- ✅ Z02 ON confirmé par l'ESP32
- ✅ irrigation MANUAL attribuée à l'utilisateur
- ✅ Z02 OFF confirmé
- ✅ motif d'arrêt MANUAL

## TEST-06 — Commande non confirmée : reste en attente puis expire (alerte), état inchangé

- ✅ commande publiée (202)
- ✅ après 3 s : toujours en attente, pompe non validée
- ✅ après 10 s : commande expirée
- ✅ état réel conservé (OFF)
- ✅ alerte COMMAND_TIMEOUT

## TEST-07 — Durée maximale : arrêt de sécurité automatique + alerte critique

- ✅ durée max de Z04 réglée à 1 min (Administrateur)
- ✅ Z04 ON confirmé
- ✅ Z04 coupée automatiquement après 1 min
- ✅ motif MAX_DURATION, durée 60 s, volume 4.0 L
- ✅ alerte critique MAX_DURATION

## TEST-08 — Données invalides rejetées (JSON, plage, zone manquante, appareil inconnu) + mise en sécurité

- ✅ pré-condition : Z05 en cours d'irrigation
- ✅ messages illisibles / appareil inconnu : rejetés + alerte INVALID_DATA
- ✅ aucune mesure enregistrée pour ces messages
- ✅ Z05 (150 %) : pompe mise en sécurité OFF
- ✅ irrigation Z05 clôturée (INVALID_DATA)
- ✅ Z03 absente : alerte critique
- ✅ les 3 zones valides restent enregistrées

## TEST-09 — Perte de l'ESP32 : LWT OFFLINE, alerte critique, pompes en sécurité, reprise

- ✅ pré-condition : Z01 ON (AUTO)
- ✅ LWT reçu : ESP32 OFFLINE
- ✅ alerte critique DEVICE_OFFLINE
- ✅ toutes les pompes OFF
- ✅ irrigation Z01 clôturée (DEVICE_OFFLINE)
- ✅ commande ON refusée tant que l'ESP32 est hors ligne (409)
- ✅ reconnexion : ESP32 de nouveau ONLINE

## TEST-10 — Application web : authentification, CSRF, rôles, validation, pages et statistiques

- ✅ / : redirection vers la connexion sans session
- ✅ /zones/ : redirection vers la connexion sans session
- ✅ /historique/ : redirection vers la connexion sans session
- ✅ /configuration/ : redirection vers la connexion sans session
- ✅ API sans session : 401
- ✅ PUT sans jeton CSRF : 403
- ✅ Agriculteur : modification des seuils interdite (403)
- ✅ seuil min ≥ seuil cible refusé (400)
- ✅ page / accessible (200)
- ✅ page /zones/ accessible (200)
- ✅ page /historique/ accessible (200)
- ✅ page /configuration/ accessible (200)
- ✅ /api/dashboard cohérent
- ✅ statistiques : 14.28 L = somme des irrigations (14.28 L)
- ✅ séries de graphiques disponibles pour les 5 zones
- ✅ résolution d'une alerte
