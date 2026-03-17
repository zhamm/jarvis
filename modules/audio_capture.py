"""Audio capture module using ALSA via PyAudio."""

import logging
import pyaudio
import numpy as np
from scipy.signal import resample_poly
from math import gcd

logger = logging.getLogger(__name__)


class AudioCapture:
    """Captures audio from a USB microphone via ALSA.

    Opens the hardware at its native sample rate and channels, then
    converts to the target rate/mono in software.
    """

    def __init__(self, config: dict):
        self.target_rate = config["audio"]["sample_rate"]
        self.channels = config["audio"]["channels"]
        self.chunk_size = config["audio"]["chunk_size"]
        self.device_name = config["audio"]["input_device"]
        self._pa = None
        self._stream = None
        self._hw_rate = None
        self._hw_channels = None
        self._hw_chunk = None

    def start(self):
        """Open the audio input stream at native hardware rate."""
        self._pa = pyaudio.PyAudio()
        device_index = self._find_device(self.device_name)

        # Query device's native capabilities
        info = self._pa.get_device_info_by_index(
            device_index if device_index is not None else self._pa.get_default_input_device_info()["index"]
        )
        self._hw_rate = int(info["defaultSampleRate"])
        self._hw_channels = min(int(info["maxInputChannels"]), 2)  # cap at stereo

        # Scale chunk size to match hardware rate
        self._hw_chunk = int(self.chunk_size * self._hw_rate / self.target_rate)

        # Try target rate first; fall back to native rate
        try:
            self._stream = self._pa.open(
                format=pyaudio.paInt16,
                channels=self.channels,
                rate=self.target_rate,
                input=True,
                input_device_index=device_index,
                frames_per_buffer=self.chunk_size,
            )
            self._hw_rate = self.target_rate
            self._hw_channels = self.channels
            self._hw_chunk = self.chunk_size
            logger.info("Audio capture started at target rate (rate=%d, chunk=%d)",
                        self.target_rate, self.chunk_size)
        except OSError:
            logger.info("Device doesn't support %dHz/%dch, using native %dHz/%dch",
                        self.target_rate, self.channels, self._hw_rate, self._hw_channels)
            self._stream = self._pa.open(
                format=pyaudio.paInt16,
                channels=self._hw_channels,
                rate=self._hw_rate,
                input=True,
                input_device_index=device_index,
                frames_per_buffer=self._hw_chunk,
            )
            logger.info("Audio capture started (hw_rate=%d, hw_chunk=%d, target_rate=%d)",
                        self._hw_rate, self._hw_chunk, self.target_rate)

    def read_chunk(self) -> bytes:
        """Read one chunk of raw PCM audio, resampled to target rate/mono."""
        if self._stream is None:
            raise RuntimeError("Audio stream not started")
        raw = self._stream.read(self._hw_chunk, exception_on_overflow=False)

        # If already at target format, return directly
        if self._hw_rate == self.target_rate and self._hw_channels == self.channels:
            return raw

        pcm = np.frombuffer(raw, dtype=np.int16)

        # Stereo to mono
        if self._hw_channels == 2 and self.channels == 1:
            pcm = ((pcm[0::2].astype(np.int32) + pcm[1::2].astype(np.int32)) // 2).astype(np.int16)

        # Resample if needed
        if self._hw_rate != self.target_rate:
            g = gcd(self._hw_rate, self.target_rate)
            up = self.target_rate // g
            down = self._hw_rate // g
            pcm = resample_poly(pcm, up, down).astype(np.int16)

        return pcm.tobytes()

    def read_chunk_np(self) -> np.ndarray:
        """Read one chunk as a numpy int16 array."""
        raw = self.read_chunk()
        return np.frombuffer(raw, dtype=np.int16)

    def stop(self):
        """Close the audio stream."""
        if self._stream is not None:
            self._stream.stop_stream()
            self._stream.close()
            self._stream = None
        if self._pa is not None:
            self._pa.terminate()
            self._pa = None
        logger.info("Audio capture stopped")

    def _find_device(self, name: str):
        """Find ALSA device index by name, or return None for default.

        Supports ALSA device strings like 'plughw:2,0' or 'hw:2,0'
        as well as substring matches against PyAudio device names.
        """
        if name == "default":
            return None
        # If it's a hw:/plughw: style name, match by card number
        if name.startswith(("hw:", "plughw:")):
            # Extract card number from e.g. "plughw:2,0"
            card_str = name.split(":")[1].split(",")[0]
            # PyAudio lists plughw/hw devices with the card name;
            # search for matching device by checking the ALSA name
            for i in range(self._pa.get_device_count()):
                info = self._pa.get_device_info_by_index(i)
                if info["maxInputChannels"] > 0 and name in info["name"]:
                    logger.info("Using input device: %s (index %d)", info["name"], i)
                    return i
            # Fallback: try to match by card number in the device name
            for i in range(self._pa.get_device_count()):
                info = self._pa.get_device_info_by_index(i)
                if info["maxInputChannels"] > 0 and f"hw:{card_str}" in info["name"]:
                    logger.info("Using input device: %s (index %d)", info["name"], i)
                    return i
        # Substring match against device names
        available = []
        for i in range(self._pa.get_device_count()):
            info = self._pa.get_device_info_by_index(i)
            if info["maxInputChannels"] > 0:
                available.append((i, info["name"]))
                if name in info["name"]:
                    logger.info("Using input device: %s (index %d)", info["name"], i)
                    return i
                    return i
        if available:
            logger.warning(
                "Device '%s' not found. Available input devices: %s",
                name,
                ", ".join(f"[{i}] {n}" for i, n in available),
            )
        else:
            logger.error("No input audio devices found! Connect a USB microphone.")
        return None
