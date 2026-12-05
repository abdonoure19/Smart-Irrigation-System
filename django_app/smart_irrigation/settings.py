"""
Smart Irrigation System - Paramètres Django (MVT + SQLite + Paho MQTT).

Les valeurs sensibles ou dépendantes de l'environnement sont lues dans les
variables d'environnement (voir .env.example à la racine du projet).
"""

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent          # django_app/
PROJECT_ROOT = BASE_DIR.parent                              # SmartIrrigation/


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    return env(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


# ------------------------------------------------------------ Sécurité -------
# Clé de développement uniquement : définir DJANGO_SECRET_KEY en production.
SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-insecure-sis-bnm26-change-me-in-production")
DEBUG = env_bool("DJANGO_DEBUG", True)
ALLOWED_HOSTS = [h for h in env("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",") if h]
CSRF_TRUSTED_ORIGINS = [o for o in env("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o]

# Render fournit automatiquement le nom d'hôte public du service.
RENDER_EXTERNAL_HOSTNAME = env("RENDER_EXTERNAL_HOSTNAME")
if RENDER_EXTERNAL_HOSTNAME:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)
    CSRF_TRUSTED_ORIGINS.append("https://" + RENDER_EXTERNAL_HOSTNAME)

if not DEBUG:
    # Derrière le proxy HTTPS de Render
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

# ------------------------------------------------------------ Applications ---
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "irrigation.apps.IrrigationConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",       # fichiers statiques en production
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "smart_irrigation.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "smart_irrigation.wsgi.application"

# ------------------------------------------------------------ Base SQLite ----
# Stockée dans le dossier database/ de l'architecture (conception §2.8).
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": Path(env("SQLITE_PATH", PROJECT_ROOT / "database" / "db.sqlite3")),
        # Le service run_mqtt et le serveur web écrivent en parallèle.
        "OPTIONS": {"timeout": 20},
    }
}

# ------------------------------------------------------------ Authentification
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = False      # lu par le JavaScript AJAX (en-tête X-CSRFToken)

# ------------------------------------------------------------ Langue / heure -
LANGUAGE_CODE = "fr-fr"
TIME_ZONE = env("DJANGO_TIME_ZONE", "Africa/Algiers")
USE_I18N = True
USE_TZ = True

# ------------------------------------------------------------ Fichiers statiques
STATIC_URL = "static/"
STATIC_ROOT = PROJECT_ROOT / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    # Compression gzip/brotli ; les URLs gardent leur nom (cache géré par ?v=N)
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ------------------------------------------------------------ MQTT -----------
# Les identifiants MQTT restent exclusivement côté serveur (conception §2.1).
# Par défaut : Mosquitto local avec pont vers HiveMQ (préfixe vide).
# Sans Mosquitto : MQTT_HOST=broker.hivemq.com et MQTT_TOPIC_PREFIX=sis-bnm26/
MQTT = {
    "HOST": env("MQTT_HOST", "127.0.0.1"),
    "PORT": int(env("MQTT_PORT", "1883")),
    "USERNAME": env("MQTT_USERNAME") or None,
    "PASSWORD": env("MQTT_PASSWORD") or None,
    "TOPIC_PREFIX": env("MQTT_TOPIC_PREFIX", ""),
    "CLIENT_ID": env("MQTT_CLIENT_ID", "sis-bnm26-django"),
    "KEEPALIVE": 30,
    # Verrou d'instance unique de run_mqtt (un port local par base de données)
    "LOCK_PORT": int(env("MQTT_LOCK_PORT", "47883")),
}

# ------------------------------------------------------------ Règles métier --
IRRIGATION = {
    "DEVICE_ID": "ESP32_FARM_01",
    "COMMAND_TIMEOUT_S": 10,          # délai max de confirmation sur state
    "DEVICE_TIMEOUT_S": 30,           # sans télémétrie => OFFLINE
    "HIGH_TEMPERATURE_C": 40.0,       # alerte température élevée
    "SOIL_RANGE": (0.0, 100.0),
    "AIR_HUMIDITY_RANGE": (0.0, 100.0),
    "TEMPERATURE_RANGE": (-40.0, 80.0),
}

# ------------------------------------------------------------ Journalisation -
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "%(asctime)s [%(levelname)s] %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "simple"}},
    # Silencieux pendant "manage.py test" pour garder une sortie lisible.
    "loggers": {"irrigation": {"handlers": ["console"],
                               "level": "CRITICAL" if "test" in sys.argv[1:2] else "INFO"}},
}
