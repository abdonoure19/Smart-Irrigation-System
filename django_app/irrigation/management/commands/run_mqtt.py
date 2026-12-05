"""
Service MQTT de Smart Irrigation System (contrôleur de service, conception §1.3).

    python manage.py run_mqtt                 # Mosquitto local + pont (défaut)
    python manage.py run_mqtt --host broker.hivemq.com --prefix sis-bnm26/

- s'abonne à farm/telemetry, farm/status, farm/zone/+/state ;
- délègue le traitement au composant d'analyse (services/analysis.py) ;
- exécute chaque seconde les contrôles de sécurité (confirmation, durée max,
  chien de garde ESP32).

Lancé dans un processus séparé de runserver (pas de double client MQTT avec
l'auto-reload de Django).
"""

import logging
import os
import socket
import sys
import threading
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from irrigation.services import analysis
from irrigation.services.mqtt_client import SUBSCRIPTIONS, make_client

log = logging.getLogger("irrigation.mqtt")


class Command(BaseCommand):
    help = "Lance le client MQTT (Paho) et la logique d'irrigation automatique."

    def add_arguments(self, parser):
        parser.add_argument("--host", help="broker MQTT (défaut : settings.MQTT['HOST'])")
        parser.add_argument("--port", type=int)
        parser.add_argument("--prefix", help="préfixe de topics, ex. sis-bnm26/")
        parser.add_argument("--tick", type=float, default=1.0,
                            help="période des contrôles de sécurité (s)")

    # ------------------------------------------------------------------ setup
    def acquire_single_instance(self):
        """Une seule instance : deux services traiteraient chaque message deux fois
        (mesures en double, commandes répétées). Verrou = port TCP local réservé."""
        lock_port = settings.MQTT["LOCK_PORT"]
        self._lock_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self._lock_socket.bind(("127.0.0.1", lock_port))
        except OSError:
            raise CommandError("Un service run_mqtt est déjà en cours d'exécution "
                               "(verrou 127.0.0.1:%d). Arrêtez-le avant d'en lancer un autre."
                               % lock_port)

    def handle(self, *args, **opts):
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        self.acquire_single_instance()
        cfg = settings.MQTT
        self.host = opts["host"] or cfg["HOST"]
        self.port = opts["port"] or cfg["PORT"]
        self.prefix = cfg["TOPIC_PREFIX"] if opts["prefix"] is None else opts["prefix"]
        self.lock = threading.Lock()          # traitements sérialisés

        self.client = make_client("%s-%d" % (cfg["CLIENT_ID"], os.getpid()))
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message

        log.info("Connexion au broker %s:%s (préfixe '%s')", self.host, self.port, self.prefix)
        while True:
            try:
                self.client.connect(self.host, self.port, keepalive=cfg["KEEPALIVE"])
                break
            except OSError as exc:
                log.error("Broker injoignable (%s), nouvel essai dans 5 s", exc)
                time.sleep(5)
        self.client.loop_start()

        try:
            while True:
                time.sleep(opts["tick"])
                self.run_safely(analysis.periodic_checks, self.publish)
        except KeyboardInterrupt:
            log.info("Arrêt du service MQTT")
        finally:
            self.client.loop_stop()
            self.client.disconnect()

    # ------------------------------------------------------------------ MQTT
    def publish(self, suffix, payload, qos=0, retain=False):
        info = self.client.publish(self.prefix + suffix, payload, qos=qos, retain=retain)
        if info.rc != 0:
            raise OSError("publication refusée (rc=%s)" % info.rc)

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.error("Connexion refusée : %s", reason_code)
            return
        client.subscribe([(self.prefix + t, qos) for t, qos in SUBSCRIPTIONS])
        log.info("Connecté. Abonnements : %s", ", ".join(t for t, _ in SUBSCRIPTIONS))

    def on_disconnect(self, client, userdata, flags, reason_code, properties):
        log.warning("Déconnecté du broker (%s) - reconnexion automatique", reason_code)

    def on_message(self, client, userdata, msg):
        topic = msg.topic[len(self.prefix):] if msg.topic.startswith(self.prefix) else msg.topic
        if topic == "farm/telemetry":
            result = self.run_safely(analysis.process_telemetry, msg.payload, self.publish)
            if result and result.get("accepted"):
                log.info("TELEMETRIE OK%s", (" - actions : %s" % result["actions"])
                         if result["actions"] else "")
            elif result:
                log.warning("TELEMETRIE REJETEE : %s", result.get("error"))
        elif topic == "farm/status":
            self.run_safely(analysis.process_status, msg.payload, self.publish)
        elif topic.startswith("farm/zone/") and topic.endswith("/state"):
            zone_code = topic.split("/")[2]
            self.run_safely(analysis.process_state, zone_code, msg.payload)

    def run_safely(self, func, *args):
        """Sérialise les traitements et isole les erreurs (le service ne s'arrête pas)."""
        with self.lock:
            close_old_connections()
            try:
                return func(*args)
            except Exception:                       # noqa: BLE001
                log.exception("Erreur pendant %s", func.__name__)
                return None
