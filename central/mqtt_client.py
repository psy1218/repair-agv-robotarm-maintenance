import os
from common.mqtt import TOPICS


class Broker:
    def __init__(self, signals):
        import paho.mqtt.client as mqtt
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.signals = signals
        self.client.on_connect = self.connect
        self.client.on_subscribe = self.subscribed
        self.subscriptions = [(topic, qos) for topic, (kind, qos, _) in TOPICS.items()
                              if kind != "command"]
        self.client.on_disconnect = lambda *_: signals.link.emit(False)
        self.client.on_connect_fail = lambda *_: signals.link.emit(False)
        self.client.on_message = lambda c, u, m: signals.message.emit(m.topic, m.payload, m.retain)
        self.client.reconnect_delay_set(1, 15)

    def connect(self, client, userdata, flags, reason, properties):
        if reason.is_failure:
            self.signals.link.emit(False)
            return
        rc, self.mid = client.subscribe(self.subscriptions)
        if rc:
            self.signals.link.emit(False)

    def subscribed(self, client, userdata, mid, reasons, properties):
        granted = [reason.value for reason in reasons]
        expected = [qos for _, qos in self.subscriptions]
        self.signals.link.emit(mid == self.mid and granted == expected)

    def start(self, cfg):
        if cfg.get("ca_file"):
            self.client.tls_set(ca_certs=cfg["ca_file"])
        if cfg.get("username"):
            if cfg["host"] not in ("localhost", "127.0.0.1", "::1") and not cfg.get("ca_file"):
                raise ValueError("Remote credentials require TLS")
            self.client.username_pw_set(cfg["username"], os.environ["REPAIR_MQTT_PASSWORD"])
        self.client.connect_async(cfg["host"], cfg["port"], 15)
        self.client.loop_start()

    def publish(self, topic, payload, qos, retain):
        return self.client.publish(topic, payload, qos, retain).rc == 0

    def close(self):
        self.client.disconnect()
        self.client.loop_stop()
