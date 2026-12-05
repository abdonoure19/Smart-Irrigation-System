# Déploiement sur Render (application publique sur Internet)

## Architecture en ligne

```
Wokwi ESP32 ──► broker.hivemq.com (sis-bnm26/farm/...) ◄── Render : run_mqtt + gunicorn (Django) ── SQLite
```

Sur Render, il n'y a pas de Mosquitto local. Le service web se connecte **directement** au broker public HiveMQ avec le préfixe `sis-bnm26/`, exactement comme la simulation Wokwi.

Un seul service Render, lancé par `start.sh`, exécute les deux processus :
- `run_mqtt` en arrière-plan, relancé automatiquement s'il s'arrête ;
- `gunicorn` pour le site web.

Fichiers utilisés par Render :

| Fichier | Rôle |
|---|---|
| `render.yaml` | Blueprint : service web, commandes et variables d'environnement |
| `build.sh` | `pip install` puis `collectstatic` |
| `start.sh` | `migrate`, création du compte admin, `run_mqtt` en arrière-plan, `gunicorn` |
| `.python-version` | Python 3.12.10 |
| `requirements.txt` | Ajoute `gunicorn` (serveur web) et `whitenoise` (fichiers statiques) |

## Étapes

### 1. Créer un compte Render
Allez sur <https://render.com>, cliquez sur **Get Started**, puis connectez-vous avec **GitHub**. Autorisez Render à accéder au dépôt `Smart-Irrigation-System`, ou à tous vos dépôts.

### 2. Créer le service à partir du Blueprint
1. Dans le tableau de bord Render : **New +** → **Blueprint**.
2. Choisissez le dépôt **abdonoure19/Smart-Irrigation-System**, branche `main`.
3. Render lit `render.yaml` et propose le service **smart-irrigation-system** (plan *Free*).
4. Il demande les 3 variables marquées `sync: false`. Elles servent à créer votre compte administrateur :
   - `DJANGO_SUPERUSER_USERNAME` : par exemple `admin` ;
   - `DJANGO_SUPERUSER_PASSWORD` : un mot de passe solide ;
   - `DJANGO_SUPERUSER_EMAIL` : votre e-mail.
5. Cliquez sur **Apply**. Le build démarre et prend environ 2 à 4 minutes.

*Variante sans Blueprint* : **New +** → **Web Service**, puis le dépôt. Renseignez :
- Runtime `Python 3` ;
- Build Command `bash build.sh` ;
- Start Command `bash start.sh` ;
- Instance *Free*.

Dans **Environment**, ajoutez ensuite les mêmes variables que `render.yaml` : `DJANGO_DEBUG=False`, `DJANGO_SECRET_KEY` (une longue valeur aléatoire), `MQTT_HOST=broker.hivemq.com`, `MQTT_PORT=1883`, `MQTT_TOPIC_PREFIX=sis-bnm26/`, ainsi que les trois `DJANGO_SUPERUSER_*`.

### 3. Vérifier le déploiement
1. Onglet **Logs** du service. Vous devez voir :
   - `Applying irrigation.0002_seed...` au premier démarrage ;
   - `Connecté. Abonnements : farm/telemetry, farm/status, farm/zone/+/state` : `run_mqtt` est connecté à HiveMQ ;
   - `Listening at: http://0.0.0.0:10000` : gunicorn tourne.
2. Ouvrez l'URL publique affichée en haut de la page, du type `https://smart-irrigation-system-xxxx.onrender.com`.
3. Connectez-vous avec le compte défini à l'étape 2.

### 4. Arrêter le service MQTT local
Lancez la simulation Wokwi : les mesures arrivent dans l'application en ligne en moins de 5 s.

> ⚠️ Ne laissez **pas** tourner en même temps `run_mqtt` sur votre PC (avec le pont Mosquitto) et l'application Render. Les deux services traiteraient les mêmes messages HiveMQ et enverraient des commandes en double. Arrêtez le service local (Ctrl+C) quand vous utilisez la version en ligne.

### 5. Créer les comptes agriculteurs
Ouvrez `https://…onrender.com/admin/`, puis **Utilisateurs** → **Ajouter**. Placez le compte dans le groupe **Agriculteur**, ou **Administrateur** pour la configuration.

### 6. Installer l'application sur téléphone (PWA)
Le site est en HTTPS : l'installation fonctionne sur téléphone.
- **Android / Chrome** : menu ⋮ → **Installer l'application**, ou le bouton « Installer » de l'application.
- **iPhone / Safari** : bouton Partager → **Sur l'écran d'accueil**.

### 7. Mises à jour
Chaque `git push` sur `main` redéploie automatiquement l'application (`autoDeploy: true`).

Après une modification de CSS ou de JS, incrémentez `?v=2` dans les gabarits, et `CACHE_VERSION` dans `irrigation/pwa.py`, pour forcer les navigateurs et la PWA à recharger les fichiers.

## Limites du plan gratuit (important pour la démonstration)

| Limite | Conséquence | Solution |
|---|---|---|
| **Mise en veille après 15 min sans visite** | Le site et `run_mqtt` s'arrêtent : plus d'irrigation automatique. Le réveil prend environ 1 minute | Ouvrir le site quelques minutes avant la démonstration. Ou passer au plan *Starter* (payant), qui ne se met jamais en veille |
| **Disque éphémère** | La base SQLite est **remise à zéro** à chaque redéploiement ou redémarrage. Les 5 zones, l'ESP32 et le compte admin sont recréés automatiquement, mais l'historique est perdu | Plan *Starter* + **Disk** (Settings → Disks → Mount Path `/var/data`), puis la variable `SQLITE_PATH=/var/data/db.sqlite3` |
| Broker HiveMQ public sans authentification | Quiconque connaît le préfixe peut publier | Acceptable pour un projet pédagogique. En production : broker privé avec TLS et identifiants (`MQTT_USERNAME`, `MQTT_PASSWORD`) |

## Dépannage

| Symptôme | Cause probable |
|---|---|
| `Bad Request (400)` | Nom d'hôte non autorisé : vérifiez que l'URL est bien celle de Render (`RENDER_EXTERNAL_HOSTNAME` est ajouté automatiquement). Pour un domaine personnalisé, ajoutez-le dans `DJANGO_ALLOWED_HOSTS` et `DJANGO_CSRF_TRUSTED_ORIGINS` |
| `CSRF verification failed` au login | Domaine personnalisé absent de `DJANGO_CSRF_TRUSTED_ORIGINS` (avec `https://`) |
| ESP32 toujours `OFFLINE` | Wokwi arrêté, ou `run_mqtt` non connecté : cherchez `Connecté. Abonnements` dans les Logs |
| Style non mis à jour | Cache navigateur ou PWA : incrémentez `?v=` et `CACHE_VERSION`, puis rechargez avec Ctrl+F5 |
