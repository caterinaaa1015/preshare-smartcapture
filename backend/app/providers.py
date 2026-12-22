import json
import math
import os
import threading
import time
from typing import Protocol

import paho.mqtt.client as mqtt
from .config import THRESHOLDS as cfg

TOPICS = ("sensor/light", "sensor/distance", "led/status", "device/status")


class SensorProvider(Protocol):
    def latest(self) -> dict: ...


class LightingController(Protocol):
    def command(self, level: int, auto: bool): ...


class MockLightingController:
    def __init__(self):
        self.level = 0

    def command(self, level, auto):
        self.level = min(100, max(0, int(level)))


class MockSensorProvider:
    def __init__(self):
        self.lamp = MockLightingController()
        self.lux, self.distance, self.gain = 500, 55, cfg.simulated_led_max_lux
        self.fault = ""

    def latest(self):
        online = self.fault != "offline"
        lux = self.lux if online and self.fault != "light" else None
        distance = self.distance if online and self.fault != "distance" else None
        ack = online and self.fault != "led"
        level = self.lamp.level if ack else 0
        return dict(online=online, ambient=lux, distance=distance, ack=ack,
                    actual=level if ack else None, seq=None, distance_seq=None,
                    measured=None if lux is None else round(lux + level*self.gain/100, 1))


class HardwareLightingController:
    def __init__(self, client):
        self.client = client
        self.level = 0
        self.sent = 0

    def command(self, level, auto):
        self.level = min(100, max(0, int(level)))
        self.sent = time.time()
        if self.client.is_connected():
            payload = dict(mode="auto" if auto else "manual", enabled=self.level > 0, brightness=self.level)
            self.client.publish("preshare/led/control", json.dumps(payload), retain=False)


class MQTTSensorProvider:
    def __init__(self):
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.lamp = HardwareLightingController(self.client)
        self.cache = {}
        self.lock = threading.Lock()
        self.client.on_message = self.receive
        self.client.on_connect = self.connected
        self.client.on_disconnect = self.disconnected
        self.client.reconnect_delay_set(1, 15)
        self.device = os.getenv("MQTT_DEVICE_ID", "AMB82_01")
        self.client.connect_async(os.getenv("MQTT_BROKER", "localhost"), int(os.getenv("MQTT_PORT", "1883")))
        self.client.loop_start()

    def connected(self, client, userdata, flags, reason, props):
        if reason == 0:
            client.subscribe([("preshare/"+topic, 0) for topic in TOPICS])
            self.lamp.command(0, True)

    def disconnected(self, *args):
        with self.lock:
            self.cache.clear()

    def receive(self, client, userdata, msg):
        topic = msg.topic.removeprefix("preshare/")
        if msg.retain or topic not in TOPICS:
            return
        try:
            data = json.loads(msg.payload)
            if data["device_id"] != self.device or data.get("source") != "hardware":
                return
            ts = float(data["timestamp"])
            if not -1 <= time.time()-ts <= cfg.data_stale_seconds:
                return
            with self.lock:
                if ts > self.cache.get(topic, {}).get("timestamp", 0):
                    self.cache[topic] = dict(data, timestamp=ts)
        except (KeyError, ValueError, TypeError, OverflowError):
            with self.lock:
                self.cache.pop(topic, None)

    def latest(self):
        with self.lock:
            light, dist, led, device = [d if time.time()-d.get("timestamp", 0) <= cfg.data_stale_seconds else {}
                                         for d in (self.cache.get(k, {}) for k in TOPICS)]
        online = self.client.is_connected() and device.get("online") is True

        def value(d, name, low, high):
            x = d.get(name)
            if online and type(x) in (float, int) and low <= x <= high and math.isfinite(x):
                return x
            return None

        level = value(led, "brightness", 0, 100)
        ack = (level == self.lamp.level and led.get("timestamp", 0) >= self.lamp.sent
               and led.get("enabled") is (level != 0))
        return dict(online=online, ambient=value(light, "ambient_light_lux", 0, 200000) if light.get("sensor_valid") is True else None,
                    measured=value(light, "light_lux", 0, 200000) if light.get("sensor_valid") is True else None,
                    distance=value(dist, "distance_cm", 2, 400) if dist.get("sensor_valid") is True else None,
                    seq=light.get("timestamp"), distance_seq=dist.get("timestamp"), ack=ack, actual=level)

    def close(self):
        self.lamp.command(0, True)
        self.client.disconnect()
        self.client.loop_stop()
