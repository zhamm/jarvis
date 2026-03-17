"""IoT controller using MQTT."""

import json
import logging
import paho.mqtt.client as mqtt

logger = logging.getLogger(__name__)


class IoTController:
    """Controls IoT devices via MQTT."""

    def __init__(self, config: dict):
        mqtt_cfg = config["mqtt"]
        self.broker = mqtt_cfg["broker"]
        self.port = mqtt_cfg["port"]
        self.topic_prefix = mqtt_cfg["topic_prefix"]
        self.devices = mqtt_cfg.get("devices", {})
        self._client = None

    def start(self):
        """Connect to the MQTT broker."""
        self._client = mqtt.Client(client_id="jarvis-assistant")
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        try:
            self._client.connect(self.broker, self.port, keepalive=60)
            self._client.loop_start()
            logger.info("MQTT connected to %s:%d", self.broker, self.port)
        except Exception as e:
            logger.warning("MQTT connection failed: %s (IoT commands will be unavailable)", e)
            self._client = None

    def _on_connect(self, client, userdata, flags, rc):
        if rc == 0:
            logger.info("MQTT broker connected")
        else:
            logger.warning("MQTT connection returned code %d", rc)

    def _on_disconnect(self, client, userdata, rc):
        logger.warning("MQTT disconnected (rc=%d)", rc)

    async def execute(self, device: str, state: str) -> str:
        """Send a command to an IoT device."""
        if self._client is None:
            return "MQTT is not connected. Cannot control IoT devices."

        device_cfg = self.devices.get(device)
        if device_cfg is None:
            # Try with topic prefix as fallback
            topic = f"{self.topic_prefix}/{device}"
            payload = json.dumps({"state": state.upper()})
        else:
            topic = device_cfg["topic"]
            if state == "on":
                payload = device_cfg["on_payload"]
            elif state == "off":
                payload = device_cfg["off_payload"]
            else:
                # Toggle: we don't track state, so just send a toggle payload
                payload = json.dumps({"state": "TOGGLE"})

        result = self._client.publish(topic, payload, qos=1)
        if result.rc == mqtt.MQTT_ERR_SUCCESS:
            logger.info("MQTT published to %s: %s", topic, payload)
            return f"Done. {device.replace('_', ' ')} turned {state}."
        else:
            logger.error("MQTT publish failed (rc=%d)", result.rc)
            return f"Failed to control {device.replace('_', ' ')}."

    def stop(self):
        """Disconnect from the MQTT broker."""
        if self._client is not None:
            self._client.loop_stop()
            self._client.disconnect()
            self._client = None
        logger.info("MQTT disconnected")
