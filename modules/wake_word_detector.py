"""Wake word detection using openwakeword (fully offline, no API key needed)."""

import logging

import numpy as np
from openwakeword.model import Model

logger = logging.getLogger(__name__)

# openwakeword expects 80ms frames at 16kHz = 1280 samples
_FRAME_LENGTH = 1280
_SAMPLE_RATE = 16000


class WakeWordDetector:
    """Listens for the wake word using openwakeword (fully offline)."""

    def __init__(self, config: dict):
        ww_cfg = config["wake_word"]
        self.model_path = ww_cfg.get("model_path")
        self.threshold = ww_cfg.get("threshold", 0.5)
        self._model = None

    def start(self):
        """Initialize the openwakeword engine."""
        kwargs = {"inference_framework": "onnx"}
        if self.model_path:
            kwargs["wakeword_models"] = [self.model_path]
        self._model = Model(**kwargs)
        logger.info(
            "Wake word detector ready (threshold=%.2f, frame_length=%d)",
            self.threshold,
            _FRAME_LENGTH,
        )

    @property
    def frame_length(self) -> int:
        """Number of samples per frame expected by openwakeword."""
        return _FRAME_LENGTH

    @property
    def sample_rate(self) -> int:
        """Sample rate expected by openwakeword."""
        return _SAMPLE_RATE

    def process(self, pcm_bytes: bytes) -> bool:
        """Process a frame of audio. Returns True if wake word detected."""
        if self._model is None:
            raise RuntimeError("openwakeword not started")
        pcm = np.frombuffer(pcm_bytes, dtype=np.int16)
        predictions = self._model.predict(pcm)
        for wake_word, score in predictions.items():
            if score >= self.threshold:
                logger.info("Wake word detected! (%s: %.3f)", wake_word, score)
                self._model.reset()
                return True
        return False

    def stop(self):
        """Release resources."""
        self._model = None
        logger.info("Wake word detector stopped")
