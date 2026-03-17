"""
Jarvis - Jetson Offline AI Assistant
Main event loop: Wake Word → STT → LLM (streaming) → Command Router → TTS
Supports interruption via wake word during response playback.
"""

import asyncio
import logging
import os
import signal
import sys
import struct
import time
import threading

import webrtcvad
import yaml

from modules.audio_capture import AudioCapture
from modules.wake_word_detector import WakeWordDetector
from modules.speech_to_text import SpeechToText
from modules.conversation_engine import ConversationEngine
from modules.command_router import CommandRouter
from modules.script_executor import ScriptExecutor
from modules.database_query import DatabaseQuery
from modules.iot_controller import IoTController
from modules.text_to_speech import TextToSpeech

logger = logging.getLogger("jarvis")


def load_config(path: str = "config.yaml") -> dict:
    """Load configuration from YAML file."""
    with open(path, "r") as f:
        return yaml.safe_load(f)


def setup_logging(config: dict):
    """Configure logging from config."""
    log_cfg = config.get("logging", {})
    level = getattr(logging, log_cfg.get("level", "INFO").upper(), logging.INFO)
    log_file = log_cfg.get("file")

    handlers = [logging.StreamHandler(sys.stdout)]
    if log_file:
        os.makedirs(os.path.dirname(log_file) or ".", exist_ok=True)
        handlers.append(logging.FileHandler(log_file))

    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        handlers=handlers,
    )


def record_utterance(audio: AudioCapture, vad: webrtcvad.Vad, config: dict) -> list[bytes]:
    """Record audio until silence is detected using WebRTC VAD."""
    vad_cfg = config["vad"]
    silence_timeout = vad_cfg["silence_timeout"]
    max_duration = vad_cfg["max_duration"]
    sample_rate = config["audio"]["sample_rate"]
    chunk_size = config["audio"]["chunk_size"]

    frames = []
    last_voice_time = time.time()
    start_time = time.time()
    heard_speech = False

    # VAD requires 10, 20, or 30ms frames at 8000, 16000, 32000, or 48000 Hz
    # For 16kHz, 30ms = 480 samples = 960 bytes
    vad_frame_size = int(sample_rate * 0.03)  # 30ms
    vad_frame_bytes = vad_frame_size * 2  # 16-bit = 2 bytes per sample

    logger.info("Recording... (speak now)")
    buffer = b""

    while True:
        elapsed = time.time() - start_time
        if elapsed > max_duration:
            logger.info("Max recording duration reached")
            break

        chunk = audio.read_chunk()
        frames.append(chunk)
        buffer += chunk

        # Process complete VAD frames from buffer
        while len(buffer) >= vad_frame_bytes:
            vad_frame = buffer[:vad_frame_bytes]
            buffer = buffer[vad_frame_bytes:]

            is_speech = vad.is_speech(vad_frame, sample_rate)
            if is_speech:
                last_voice_time = time.time()
                heard_speech = True

        # Only check silence timeout after we've heard some speech
        if heard_speech and time.time() - last_voice_time > silence_timeout:
            logger.info("Silence detected, stopping recording")
            break

    duration = time.time() - start_time
    logger.info("Recorded %.1f seconds of audio", duration)
    return frames


async def main_loop(config: dict):
    """Main assistant event loop with streaming TTS and interrupt support."""
    # Initialize all modules
    audio = AudioCapture(config)
    wake_word = WakeWordDetector(config)
    stt = SpeechToText(config)
    llm = ConversationEngine(config)
    script_exec = ScriptExecutor(config)
    db_query = DatabaseQuery(config)
    iot = IoTController(config)
    tts = TextToSpeech(config)

    router = CommandRouter(script_exec, db_query, iot)

    # WebRTC VAD
    vad = webrtcvad.Vad(config["vad"]["aggressiveness"])

    # Start all modules
    logger.info("Starting Jarvis modules...")
    audio.start()
    wake_word.start()
    stt.start()
    llm.start()
    iot.start()
    tts.start()
    await db_query.initialize()

    logger.info("=" * 50)
    logger.info("Jarvis is ready. Listening for wake word...")
    logger.info("=" * 50)

    def listen_for_interrupt(stop_event: threading.Event):
        """Background thread: listen for wake word to interrupt response."""
        while not stop_event.is_set():
            try:
                pcm = audio.read_chunk()
                if wake_word.process(pcm):
                    logger.info("Interrupt detected via wake word!")
                    llm.abort()
                    tts.interrupt()
                    return
            except Exception:
                break

    follow_up_timeout = config.get("follow_up_timeout", 5)

    async def handle_utterance() -> bool:
        """Record, transcribe, route, generate, speak. Returns True if a real response was given."""
        frames = record_utterance(audio, vad, config)
        if not frames:
            return False

        text = stt.transcribe(frames)
        if not text:
            return False

        logger.info("User said: %s", text)

        command = router.route(text)
        if command is not None:
            result = await router.execute(command)
            stream = llm.generate_stream(
                f"The user said: '{text}'. The command result was: '{result}'. "
                f"Give a brief spoken response confirming the action."
            )
        else:
            stream = llm.generate_stream(text)

        tts.speak_streamed(stream)
        return True

    def wait_for_follow_up(timeout: float) -> bool:
        """Listen for speech (no wake word needed) within timeout."""
        deadline = time.time() + timeout
        sample_rate = config["audio"]["sample_rate"]
        vad_frame_size = int(sample_rate * 0.03)
        vad_frame_bytes = vad_frame_size * 2
        buffer = b""
        speech_frames = 0

        while time.time() < deadline:
            chunk = audio.read_chunk()
            buffer += chunk
            while len(buffer) >= vad_frame_bytes:
                vad_frame = buffer[:vad_frame_bytes]
                buffer = buffer[vad_frame_bytes:]
                if vad.is_speech(vad_frame, sample_rate):
                    speech_frames += 1
                    if speech_frames >= 3:
                        logger.info("Follow-up speech detected")
                        return True
        return False

    try:
        while True:
            # --- Listen for wake word ---
            pcm = audio.read_chunk()

            if wake_word.process(pcm):
                tts.play_tone(freq=880, duration=0.15)

                spoke = await handle_utterance()

                # Follow-up window: listen without wake word
                while spoke and follow_up_timeout > 0:
                    logger.info("Listening for follow-up (%.0fs)...", follow_up_timeout)
                    if wait_for_follow_up(follow_up_timeout):
                        spoke = await handle_utterance()
                    else:
                        logger.info("No follow-up, back to wake word")
                        break

    except KeyboardInterrupt:
        logger.info("Shutting down...")
    finally:
        audio.stop()
        wake_word.stop()
        stt.stop()
        llm.stop()
        iot.stop()
        tts.stop()


def main():
    """Entry point."""
    config_path = sys.argv[1] if len(sys.argv) > 1 else "config.yaml"
    config = load_config(config_path)
    setup_logging(config)

    logger.info("Jarvis starting up...")
    logger.info("Platform: Jetson Orin Nano 8GB")

    asyncio.run(main_loop(config))


if __name__ == "__main__":
    main()
