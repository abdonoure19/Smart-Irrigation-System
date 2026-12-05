"""
Accès MQTT (Paho 2.x) partagé par le service run_mqtt et les vues web.

Les topics canoniques de la conception ("farm/...") sont préfixés par
settings.MQTT["TOPIC_PREFIX"] : vide avec le Mosquitto local + pont,
"sis-bnm26/" en connexion directe au broker public.
"""

import uuid

import paho.mqtt.client as mqtt
from django.conf import settings

# Abonnements du service (topic canonique, QoS)
SUBSCRIPTIONS = [
    ("farm/telemetry", 0),
    ("farm/status", 1),
    ("farm/zone/+/state", 1),
]


def topic(suffix, prefix=None):
    return (settings.MQTT["TOPIC_PREFIX"] if prefix is None else prefix) + suffix


def strip_prefix(full_topic, prefix=None):
    prefix = settings.MQTT["TOPIC_PREFIX"] if prefix is None else prefix
    return full_topic[len(prefix):] if prefix and full_topic.startswith(prefix) else full_topic


def command_topic(zone_code):
    return "farm/zone/%s/command" % zone_code


def make_client(client_id):
    cfg = settings.MQTT
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    if cfg["USERNAME"]:
        client.username_pw_set(cfg["USERNAME"], cfg["PASSWORD"])
    client.reconnect_delay_set(min_delay=1, max_delay=30)
    return client


def publish_once(suffix, payload, qos=1, retain=False):
    """Publication ponctuelle depuis un processus web (connexion courte).

    Lève OSError si le broker est injoignable.
    """
    cfg = settings.MQTT
    client = make_client("%s-web-%s" % (cfg["CLIENT_ID"], uuid.uuid4().hex[:6]))
    client.connect(cfg["HOST"], cfg["PORT"], keepalive=cfg["KEEPALIVE"])   # OSError si injoignable
    client.loop_start()
    try:
        info = client.publish(topic(suffix), payload, qos=qos, retain=retain)
        info.wait_for_publish(timeout=5)          # attend le PUBACK (QoS 1)
        if not info.is_published():
            raise OSError("publication MQTT non acquittée par le broker")
    finally:
        client.disconnect()
        client.loop_stop()
