from common.mqtt import TOPICS


class Broker:
    def __init__(self, signals):
        import paho.mqtt.client as mqtt
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.signals = signals
        self.client.on_connect = self.connect
        self.client.on_disconnect = lambda *_: signals.link.emit(False)
        self.client.on_connect_fail = lambda *_: signals.link.emit(False)
        self.client.on_message = lambda c, u, m: signals.message.emit(m.topic, m.payload, m.retain)
        self.client.reconnect_delay_set(1, 15)

    def connect(self, client, userdata, flags, reason, properties):
        if reason.is_failure:
            self.signals.link.emit(False)
            return
        rc, _ = client.subscribe([(topic, qos) for topic, (kind, qos, _) in TOPICS.items()
                                  if kind != "command"])
        self.signals.link.emit(rc == 0)

    def start(self, cfg):
        self.client.connect_async(cfg["host"], cfg["port"], 15)
        self.client.loop_start()

    def publish(self, topic, payload, qos, retain):
        return self.client.publish(topic, payload, qos, retain).rc == 0

    def close(self):
        self.client.disconnect()
        self.client.loop_stop()
