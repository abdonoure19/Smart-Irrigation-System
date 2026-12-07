# Texte de la présentation — Smart Irrigation System

Durée visée : **5 min 00 s** pour les 9 diapos (≈ 624 mots, débit calme d'environ 135 mots/min), puis la démonstration en direct.

Le même texte est dans les notes de l'orateur du fichier PowerPoint : en mode Présentateur (Alt + F5), il s'affiche sous la diapo sur votre écran, pas sur le projecteur.

| Diapo | Sujet | Durée | Repère cumulé |
|---|---|---|---|
| 1 | Titre | 20 s | 0:20 |
| 2 | Problématique et objectifs | 35 s | 0:55 |
| 3 | Architecture IoT | 45 s | 1:40 |
| 4 | Hystérésis et sécurité | 45 s | 2:25 |
| 5 | Réseau et flux MQTT | 40 s | 3:05 |
| 6 | Application Django (MVT) | 40 s | 3:45 |
| 7 | Simulation Wokwi | 30 s | 4:15 |
| 8 | Interface web | 35 s | 4:50 |
| 9 | Passage à la démonstration | 10 s | 5:00 |

## Diapo 1 — Titre (20 s)

*Mots-clés : projet · 5 parcelles · plan*

Bonjour à tous. Je vous présente Smart Irrigation System : un système IoT qui automatise l'irrigation de cinq parcelles agricoles. Je vais suivre la méthodologie IoT du cours : le besoin, l'architecture, la conception, le réseau, l'application, puis une démonstration en direct.

## Diapo 2 — Problématique et objectifs (35 s)

*Mots-clés : 5 cultures · 5 seuils · eau · climat · pilotage · sécurité*

Le point de départ est simple : chaque culture a ses propres besoins en eau. Les tomates demandent au moins 40 % d'humidité du sol, les carottes 30 %, les fraises 50 %. Un réglage unique gaspillerait de l'eau, d'où cinq zones indépendantes. J'ai fixé quatre objectifs : économiser l'eau, avec un volume estimé par V égale Q fois t ; surveiller le climat avec un capteur DHT22 ; piloter les pompes à distance, en automatique ou en manuel ; et garantir la sécurité grâce à des coupures automatiques et des alertes.

## Diapo 3 — Architecture IoT (45 s)

*Mots-clés : 7 composants · de bas en haut · pile Wi-Fi → MQTT / HTTP*

Voici l'architecture, construite sur les sept composants d'un système IoT. On la lit de bas en haut. D'abord les objets : l'ESP32, cinq capteurs d'humidité du sol, un DHT22 et cinq pompes. Ensuite les ressources : le firmware MicroPython et les topics MQTT. Le contrôleur de service fait le lien entre l'ESP32 et le serveur. Les données sont stockées dans SQLite, exposées par une API JSON, puis traitées par le composant d'analyse : hystérésis, alertes et calcul du volume. Tout en haut, l'application Django. À droite, la pile protocolaire : Wi-Fi, IP, TCP, puis MQTT côté objets et HTTP côté web.

## Diapo 4 — Hystérésis et sécurité (45 s)

*Mots-clés : 3 états · min → ON · cible → OFF · cmd_id · OFFLINE · durée max*

Le cœur de la logique est une hystérésis à trois états. Sous le seuil minimal, la zone est critique et la pompe s'allume. Au-dessus du seuil cible, elle est normale et la pompe s'arrête. Entre les deux, on garde l'état actuel : c'est ce qui évite que la pompe s'allume et s'éteigne sans arrêt. Pour les tomates, on arrose à 40 % et on s'arrête à 55 %. La sécurité est intégrée partout : chaque commande doit être confirmée par l'ESP32 en 10 secondes, un chien de garde coupe tout si l'ESP32 passe hors ligne, et une pompe ne dépasse jamais sa durée maximale.

## Diapo 5 — Réseau et flux MQTT (40 s)

*Mots-clés : publish / subscribe · HiveMQ · pont · 4 topics · QoS 1*

Côté réseau, j'utilise le modèle publish / subscribe de MQTT. L'ESP32 simulé dans Wokwi ne peut joindre qu'un broker public : il publie donc sur HiveMQ, et un pont relaie les messages jusqu'à Django, qui les reçoit avec paho-mqtt. Quatre topics suffisent : la télémétrie toutes les 5 secondes, le statut en ligne ou hors ligne grâce au Last Will, les commandes envoyées aux pompes, et l'état réel qui confirme chaque commande. Les messages importants utilisent la QoS 1 pour garantir leur livraison.

## Diapo 6 — Application Django (MVT) (40 s)

*Mots-clés : Models 5 tables · Views 9 API · rôles · Templates 4 écrans*

L'application web suit l'architecture MVT de Django. Les Models décrivent cinq tables SQLite : zones, appareil, mesures, irrigations et alertes. Les Views exposent neuf points d'API en JSON, appliquent l'hystérésis et contrôlent les droits : l'administrateur configure, l'agriculteur pilote les zones. Les Templates affichent quatre écrans rafraîchis toutes les trois secondes, avec des graphiques Chart.js. Et l'application s'installe sur téléphone comme une PWA.

## Diapo 7 — Simulation Wokwi (30 s)

*Mots-clés : ESP32 · 5 potentiomètres · DHT22 · 5 LED · MicroPython*

Pour le matériel, j'ai simulé le montage dans Wokwi : un ESP32, cinq potentiomètres qui jouent le rôle des capteurs d'humidité du sol, un DHT22 pour la température et l'humidité de l'air, et cinq LED qui représentent les pompes des zones Z01 à Z05. Le programme MicroPython lit les capteurs, publie les mesures en MQTT et exécute les commandes reçues.

## Diapo 8 — Interface web (35 s)

*Mots-clés : dashboard · pilotage · arrêt d'urgence · historique*

Voici l'application. Le dashboard donne une vue d'ensemble en temps réel : l'état de l'ESP32, les pompes actives, les zones critiques, l'eau consommée et les dernières alertes. L'écran de gestion passe chaque zone en automatique ou en manuel, allume ou éteint une pompe, et l'arrêt d'urgence coupe tout. Enfin, l'historique montre l'humidité sur plusieurs jours et la consommation d'eau.

## Diapo 9 — Passage à la démonstration (10 s)

*Mots-clés : Wokwi puis Django*

Je vous propose maintenant de voir tout cela en fonctionnement : d'abord la simulation Wokwi, puis l'application Django en direct.

---

Fichier généré par `docs/generate_presentation.py` : modifier le texte dans le dictionnaire `SPEECH` du script, puis relancer `python docs/generate_presentation.py`.
