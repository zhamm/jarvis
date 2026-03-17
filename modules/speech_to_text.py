"""Speech to text using whisper.cpp via pywhispercpp."""

import logging
import tempfile
import wave
import numpy as np
from pywhispercpp.model import Model as WhisperModel

logger = logging.getLogger(__name__)


class SpeechToText:
    """Transcribes recorded audio using whisper.cpp."""

    def __init__(self, config: dict):
        stt_cfg = config["stt"]
        self.model_path = stt_cfg["model_path"]
        self.language = stt_cfg["language"]
        self.threads = stt_cfg["threads"]
        self.sample_rate = config["audio"]["sample_rate"]
        self._model = None

    def start(self):
        """Load the Whisper model."""
        self._model = WhisperModel(
            self.model_path,
            n_threads=self.threads,
            language=self.language,
        )
        logger.info("Whisper model loaded from %s", self.model_path)

    def transcribe(self, audio_frames: list[bytes]) -> str:
        """Transcribe a list of raw PCM audio frames to text."""
        if self._model is None:
            raise RuntimeError("Whisper model not loaded")

        # Combine frames into a single numpy array
        raw = b"".join(audio_frames)
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0

        segments = self._model.transcribe(samples)
        text = " ".join(seg.text for seg in segments).strip()
        logger.info("Transcribed: %s", text)

        # Filter out Whisper hallucinations on silence/noise
        junk = {"[BLANK_AUDIO]", "(silence)", "[silence]", "(blank audio)",
                "(no speech)", "[no speech]", "...", "", "[inaudible]"}
        if text.lower().strip("[] ()") in {j.lower().strip("[] ()") for j in junk} or not text:
            logger.info("Filtered junk transcription")
            return ""
        return text

    def stop(self):
        """Release model resources."""
        self._model = None
        logger.info("Whisper model released")
