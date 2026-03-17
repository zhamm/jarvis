"""Text to speech using Piper TTS."""

import logging
import struct
import subprocess
import tempfile
import os
import math
import threading
import queue

import numpy as np

logger = logging.getLogger(__name__)


def _generate_tone(freq=880, duration=0.15, sample_rate=48000, volume=0.5):
    """Generate a short sine wave tone as 16-bit stereo PCM WAV bytes."""
    n_samples = int(sample_rate * duration)
    t = np.arange(n_samples, dtype=np.float64) / sample_rate
    fade = int(sample_rate * 0.005)
    envelope = np.ones(n_samples, dtype=np.float64)
    envelope[:fade] = np.linspace(0, 1, fade)
    envelope[-fade:] = np.linspace(1, 0, fade)
    mono = (np.sin(2 * math.pi * freq * t) * envelope * volume * 32767).astype(np.int16)
    stereo = np.column_stack((mono, mono)).flatten()
    data = stereo.tobytes()
    header = struct.pack(
        '<4sI4s4sIHHIIHH4sI',
        b'RIFF', 36 + len(data), b'WAVE',
        b'fmt ', 16, 1, 2, sample_rate, sample_rate * 4, 4, 16,
        b'data', len(data),
    )
    return header + data


class TextToSpeech:
    """Converts text to speech using Piper and plays via ALSA.

    Uses a background synthesis thread to pre-generate audio for the next
    sentence while the current sentence plays, reducing inter-sentence gaps.
    Pipes Piper raw output directly to aplay to avoid temp file I/O.
    """

    def __init__(self, config: dict):
        tts_cfg = config["tts"]
        self.model_path = tts_cfg["model_path"]
        self.speed = tts_cfg.get("speed", 1.0)
        self.volume = tts_cfg.get("volume", 0.7)
        self.output_device = config["audio"]["output_device"]
        self._play_proc = None
        self._lock = threading.Lock()
        self._interrupted = False
        # Pre-synthesis queue: background thread synthesizes ahead
        self._synth_queue = queue.Queue(maxsize=2)
        self._synth_thread = None
        self._synth_stop = threading.Event()

    def start(self):
        """Verify Piper is available."""
        try:
            subprocess.run(["piper", "--help"], capture_output=True, check=False)
            logger.info("Piper TTS ready (model=%s)", self.model_path)
        except FileNotFoundError:
            logger.warning("Piper not found in PATH - TTS will not work until installed")

    def _synthesize(self, text: str) -> bytes | None:
        """Synthesize text to WAV bytes using Piper. Returns None on failure."""
        length_scale = 1.0 / self.speed if self.speed > 0 else 1.0
        piper_cmd = [
            "piper",
            "--model", self.model_path,
            "--output_file", "-",
            "--length_scale", str(length_scale),
            "--noise_scale", "0.667",
            "--noise_w", "0.8",
        ]
        try:
            proc = subprocess.run(
                piper_cmd,
                input=text.encode("utf-8"),
                capture_output=True,
                timeout=30,
            )
            if proc.returncode != 0:
                logger.error("Piper failed: %s", proc.stderr.decode())
                return None
            return proc.stdout
        except (subprocess.TimeoutExpired, FileNotFoundError) as e:
            logger.error("Piper synthesis error: %s", e)
            return None

    def _apply_volume(self, wav_data: bytes) -> bytes:
        """Scale WAV audio volume. Assumes 16-bit PCM WAV."""
        if self.volume >= 1.0 or len(wav_data) < 44:
            return wav_data
        header = wav_data[:44]
        pcm = np.frombuffer(wav_data[44:], dtype=np.int16)
        pcm = (pcm.astype(np.float32) * self.volume).clip(-32768, 32767).astype(np.int16)
        return header + pcm.tobytes()

    def _play_wav(self, wav_data: bytes):
        """Play WAV data via aplay."""
        wav_data = self._apply_volume(wav_data)
        play_cmd = ["aplay", "-t", "wav"]
        if self.output_device != "default":
            play_cmd.extend(["-D", self.output_device])

        with self._lock:
            self._play_proc = subprocess.Popen(
                play_cmd, stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
        try:
            self._play_proc.stdin.write(wav_data)
            self._play_proc.stdin.close()
            self._play_proc.wait(timeout=60)
        except (subprocess.TimeoutExpired, BrokenPipeError):
            pass
        finally:
            with self._lock:
                self._play_proc = None

    def speak(self, text: str):
        """Synthesize and play a single sentence."""
        if not text or self._interrupted:
            return

        logger.info("Speaking: %s", text[:100])
        wav_data = self._synthesize(text)
        if wav_data and not self._interrupted:
            self._play_wav(wav_data)

    def _synth_worker(self, sentences):
        """Background worker: synthesize sentences and queue the PCM data."""
        for text in sentences:
            if self._synth_stop.is_set() or self._interrupted:
                break
            pcm = self._synthesize(text)
            if self._synth_stop.is_set() or self._interrupted:
                break
            # Put (text, pcm) pair; blocks if queue is full (backpressure)
            self._synth_queue.put((text, pcm))
        # Sentinel to signal end
        self._synth_queue.put(None)

    def speak_streamed(self, sentence_iter):
        """Speak sentences from an iterator with look-ahead pre-synthesis.

        Collects sentences from the LLM stream, synthesizes them in a
        background thread, and plays them in order. This overlaps synthesis
        of the next sentence with playback of the current one.
        Returns True if interrupted, False if completed normally.
        """
        self._interrupted = False
        self._synth_stop.clear()

        # Collect sentences in a thread-safe way for the background worker
        sentences = []
        sentence_ready = threading.Event()
        all_done = threading.Event()

        def feed_worker():
            """Feed sentences from the LLM stream to the synth worker."""
            for sentence in sentence_iter:
                if self._interrupted:
                    break
                sentences.append(sentence)
                sentence_ready.set()
            all_done.set()
            sentence_ready.set()  # Unblock if waiting

        def synth_worker():
            """Synthesize sentences as they arrive, queue PCM data."""
            idx = 0
            while True:
                # Wait for a sentence to be available
                while idx >= len(sentences) and not all_done.is_set():
                    sentence_ready.wait(timeout=0.1)
                    sentence_ready.clear()

                if self._interrupted or self._synth_stop.is_set():
                    break
                if idx >= len(sentences) and all_done.is_set():
                    break

                text = sentences[idx]
                idx += 1
                logger.info("Pre-synthesizing: %s", text[:80])
                pcm = self._synthesize(text)
                if self._interrupted or self._synth_stop.is_set():
                    break
                self._synth_queue.put((text, pcm))

            self._synth_queue.put(None)  # Sentinel

        feed_thread = threading.Thread(target=feed_worker, daemon=True)
        synth_thread = threading.Thread(target=synth_worker, daemon=True)
        feed_thread.start()
        synth_thread.start()

        try:
            while True:
                item = self._synth_queue.get(timeout=30)
                if item is None:
                    break
                text, pcm = item
                if self._interrupted:
                    break
                if pcm:
                    logger.info("Playing: %s", text[:80])
                    self._play_wav(pcm)
        except queue.Empty:
            logger.warning("TTS queue timed out waiting for synthesis")
        finally:
            self._synth_stop.set()
            feed_thread.join(timeout=2.0)
            synth_thread.join(timeout=2.0)
            # Drain queue
            while not self._synth_queue.empty():
                try:
                    self._synth_queue.get_nowait()
                except queue.Empty:
                    break

        return self._interrupted

    def interrupt(self):
        """Stop any current playback immediately."""
        self._interrupted = True
        self._synth_stop.set()
        with self._lock:
            if self._play_proc and self._play_proc.poll() is None:
                self._play_proc.terminate()
                logger.info("TTS playback interrupted")

    @property
    def is_interrupted(self) -> bool:
        return self._interrupted

    def play_tone(self, freq=880, duration=0.15):
        """Play a short acknowledgment tone."""
        try:
            wav_data = _generate_tone(freq=freq, duration=duration)
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                tmp.write(wav_data)
                tmp_path = tmp.name
            play_cmd = ["aplay", tmp_path]
            if self.output_device != "default":
                play_cmd = ["aplay", "-D", self.output_device, tmp_path]
            subprocess.run(play_cmd, capture_output=True, timeout=5)
            os.unlink(tmp_path)
        except Exception as e:
            logger.warning("Tone playback failed: %s", e)

    def stop(self):
        """Cleanup."""
        logger.info("TTS stopped")
