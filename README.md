# Jarvis — Offline AI Voice Assistant for Jetson

A fully offline, GPU-accelerated voice assistant running on the NVIDIA Jetson Orin Nano 8GB. No cloud services, no API keys, no internet required after setup.

Say **"Hey Jarvis"** and ask a question, control IoT devices, run scripts, or have a conversation — all processed locally on-device.

## Features

- **Fully Offline** — All inference runs on-device. No data leaves your network.
- **GPU-Accelerated LLM** — Llama 3.2 3B runs on the Orin GPU via llama.cpp with CUDA.
- **Streaming Responses** — LLM generates sentence-by-sentence, with TTS pre-synthesizing the next sentence while the current one plays.
- **Wake Word Detection** — Always-on "Hey Jarvis" listener via openwakeword.
- **Follow-Up Conversation** — After a response, Jarvis listens for a follow-up without requiring the wake word again (configurable timeout).
- **IoT Control** — Controls smart devices via MQTT (e.g., "Turn on the dock lights").
- **Script Execution** — Runs whitelisted shell scripts (e.g., system status, camera feeds).
- **Database Queries** — SQLite-backed local data queries.
- **Voice Activity Detection** — WebRTC VAD ensures recording starts when you speak and stops when you're done.
- **Junk Transcription Filtering** — Whisper hallucinations like `[BLANK_AUDIO]` are caught and discarded.

## Architecture

```
┌──────────────┐     ┌─────────────┐     ┌──────────────┐
│  Microphone  │────▶│  Wake Word  │────▶│   Record     │
│  (USB Audio) │     │ (openwakeword)    │  (WebRTC VAD)│
└──────────────┘     └─────────────┘     └──────┬───────┘
                                                │
                                                ▼
                                       ┌──────────────┐
                                       │   Whisper    │
                                       │   STT (CPU)  │
                                       └──────┬───────┘
                                              │
                                              ▼
                                    ┌───────────────────┐
                                    │  Command Router   │
                                    │  (IoT / Script /  │
                                    │   DB / Conversation)
                                    └──────┬────────────┘
                                           │
                                           ▼
                                    ┌──────────────┐
                                    │  Llama 3.2   │
                                    │  LLM (CUDA)  │
                                    │  (streaming)  │
                                    └──────┬───────┘
                                           │ sentences
                                           ▼
                                    ┌──────────────┐     ┌──────────────┐
                                    │  Piper TTS   │────▶│   Speaker    │
                                    │ (pre-synth)  │     │  (USB Audio) │
                                    └──────────────┘     └──────────────┘
```

## Hardware Requirements

| Component | Specification |
|-----------|---------------|
| **Board** | NVIDIA Jetson Orin Nano 8GB (or any Jetson Orin) |
| **OS** | JetPack 6 / L4T 36.x / Ubuntu 22.04 |
| **CUDA** | 12.x (included with JetPack) |
| **Audio** | USB audio device with mic + speaker (e.g., Jabra, Poly P10S) |
| **Storage** | ~4GB for models + dependencies |

## Quick Start

### 1. Clone and Setup

```bash
git clone <your-repo-url> /opt/jarvis
cd /opt/jarvis
chmod +x setup.sh start.sh
./setup.sh
```

The setup script handles everything:
- System dependencies (ALSA, PortAudio, Mosquitto, espeak-ng, etc.)
- Python 3.10 virtual environment
- llama-cpp-python built with CUDA for Orin (sm_87)
- pywhispercpp built from source (CPU-only to avoid CUDA conflicts)
- Whisper STT models (tiny.en + base.en)
- Piper TTS models (high + medium quality)
- GPU permissions (udev rules for `/dev/nvmap`, `/dev/nvhost-*`)
- Systemd service installation

### 2. Download an LLM Model

You need a GGUF-format LLM. Recommended for 8GB Jetson:

```bash
# Example: Llama 3.2 3B Instruct (quantized)
cd /opt/jarvis/models
wget https://huggingface.co/bartowski/Llama-3.2-3B-Instruct-GGUF/resolve/main/Llama-3.2-3B-Instruct-Q4_K_S.gguf
```

Update `config.yaml` → `llm.model_path` if using a different model.

### 3. Configure Audio

Find your audio device:

```bash
arecord -l   # List input devices
aplay -l     # List output devices
```

Update `config.yaml`:

```yaml
audio:
  input_device: "plughw:2,0"   # Your USB mic
  output_device: "plughw:2,0"  # Your USB speaker
  alsa_card: 2                 # Card number from arecord -l
```

### 4. Run

```bash
./start.sh
```

Or run as a systemd service:

```bash
sudo systemctl enable jarvis
sudo systemctl start jarvis
journalctl -u jarvis -f
```

## Project Structure

```
jarvis/
├── main.py                  # Main event loop
├── config.yaml              # All configuration
├── requirements.txt         # Python dependencies
├── setup.sh                 # Full setup script
├── start.sh                 # Startup with pre-flight checks
├── jarvis.service           # Systemd unit file
├── modules/
│   ├── audio_capture.py     # ALSA mic input via PyAudio
│   ├── wake_word_detector.py# openwakeword "Hey Jarvis"
│   ├── speech_to_text.py    # Whisper STT via pywhispercpp
│   ├── conversation_engine.py# Llama.cpp LLM with streaming
│   ├── command_router.py    # Intent detection and routing
│   ├── script_executor.py   # Whitelisted script runner
│   ├── database_query.py    # SQLite query interface
│   ├── iot_controller.py    # MQTT device control
│   └── text_to_speech.py    # Piper TTS with pre-synthesis
├── models/                  # Model files (not in repo)
│   ├── ggml-tiny.en.bin     # Whisper tiny (fast, ~77MB)
│   ├── ggml-base.en.bin     # Whisper base (accurate, ~142MB)
│   ├── en_US-lessac-high.onnx      # Piper high-quality voice
│   ├── en_US-lessac-medium.onnx    # Piper medium voice
│   └── Llama-3.2-3B-Instruct-Q4_K_S.gguf  # LLM
├── scripts/                 # User scripts Jarvis can run
│   ├── system_status.sh
│   └── show_camera.sh
├── data/                    # SQLite database
└── logs/                    # Log files
```

## Configuration Reference

All settings are in `config.yaml`:

### Wake Word

| Key | Default | Description |
|-----|---------|-------------|
| `wake_word.threshold` | `0.5` | Detection confidence threshold (0.0–1.0) |
| `wake_word.model_path` | *(built-in)* | Optional path to custom .onnx wake word model |

### Audio

| Key | Default | Description |
|-----|---------|-------------|
| `audio.input_device` | `"plughw:2,0"` | ALSA input device name |
| `audio.output_device` | `"plughw:2,0"` | ALSA output device name |
| `audio.alsa_card` | `2` | ALSA card number (for volume control) |
| `audio.sample_rate` | `16000` | Recording sample rate (Hz) |
| `audio.chunk_size` | `512` | Audio buffer chunk size (samples) |

### Voice Activity Detection

| Key | Default | Description |
|-----|---------|-------------|
| `vad.aggressiveness` | `2` | WebRTC VAD level: 0 (least) to 3 (most aggressive) |
| `vad.silence_timeout` | `1.5` | Seconds of silence before stopping recording |
| `vad.max_duration` | `30` | Maximum recording duration (seconds) |

### Speech to Text

| Key | Default | Description |
|-----|---------|-------------|
| `stt.model_path` | `"models/ggml-tiny.en.bin"` | Whisper model path |
| `stt.language` | `"en"` | Language code |
| `stt.threads` | `4` | CPU threads for Whisper inference |

### LLM

| Key | Default | Description |
|-----|---------|-------------|
| `llm.model_path` | *(required)* | Path to GGUF model file |
| `llm.context_size` | `2048` | Context window size |
| `llm.gpu_layers` | `-1` | GPU layers to offload (-1 = all) |
| `llm.threads` | `4` | CPU threads |
| `llm.max_tokens` | `96` | Max response tokens (lower = faster) |
| `llm.temperature` | `0.7` | Sampling temperature |
| `llm.system_prompt` | *(see config)* | System prompt for the assistant |

### Text to Speech

| Key | Default | Description |
|-----|---------|-------------|
| `tts.model_path` | `"models/en_US-lessac-high.onnx"` | Piper voice model |
| `tts.speed` | `0.75` | Speech rate (<1.0 = slower/more natural) |
| `tts.volume` | `0.6` | Output volume (0.0–1.0) |

### Follow-Up

| Key | Default | Description |
|-----|---------|-------------|
| `follow_up_timeout` | `5` | Seconds to listen for follow-up after a response (0 = disable) |

### IoT (MQTT)

| Key | Default | Description |
|-----|---------|-------------|
| `mqtt.broker` | `"localhost"` | MQTT broker hostname |
| `mqtt.port` | `1883` | MQTT broker port |
| `mqtt.devices` | *(see config)* | Device name → topic/payload mappings |

### Scripts

| Key | Default | Description |
|-----|---------|-------------|
| `scripts.directory` | `"scripts"` | Script directory path |
| `scripts.allowed` | `[]` | Whitelist of allowed script filenames |

## Voice Commands

### Conversation
> "Hey Jarvis, what's the weather like in March?"
> "Hey Jarvis, tell me a joke."

### IoT Control
> "Hey Jarvis, turn on the dock lights."
> "Hey Jarvis, switch off the front porch."

### Scripts
> "Hey Jarvis, check system status."
> "Hey Jarvis, show the camera."

### Follow-Up (no wake word needed)
> **You:** "Hey Jarvis, what time is it?"
> **Jarvis:** "It's currently 2:30 PM."
> **You:** "And what day is it?" *(no "Hey Jarvis" needed)*
> **Jarvis:** "Today is Monday, March 17th."

## Adding IoT Devices

Add devices to `config.yaml` under `mqtt.devices`:

```yaml
mqtt:
  devices:
    garage_door:
      topic: "jarvis/iot/garage_door"
      on_payload: '{"state": "OPEN"}'
      off_payload: '{"state": "CLOSE"}'
```

Then say: *"Hey Jarvis, open the garage door."*

## Adding Scripts

1. Place the script in `scripts/`
2. Make it executable: `chmod +x scripts/my_script.sh`
3. Add it to the whitelist in `config.yaml`:

```yaml
scripts:
  allowed:
    - "my_script.sh"
```

## Rebuilding Components

If you need to rebuild from-source packages:

```bash
./setup.sh --force-llm   # Rebuild llama-cpp-python with CUDA
./setup.sh --force-stt   # Rebuild pywhispercpp (CPU-only)
```

## Troubleshooting

### GPU not detected / layers on CPU
```bash
# Check GPU permissions
ls -la /dev/nvmap /dev/nvhost-*
# Should show 0666 or your user in video group
groups  # Should include 'video' and 'render'
```

### Audio device not found
```bash
arecord -l  # Find card/device numbers
aplay -l
# Update config.yaml input_device/output_device to match
```

### Whisper transcribes silence as text
The junk transcription filter catches common Whisper hallucinations (`[BLANK_AUDIO]`, etc.). If you see new ones, add them to the `junk` set in `modules/speech_to_text.py`.

### LLM responses are slow
- Ensure `gpu_layers: -1` in config (all layers on GPU)
- Check GPU usage: `jtop` or `tegrastats`
- Reduce `max_tokens` for shorter responses
- Use a smaller/more quantized GGUF model

### TTS sounds robotic
- Use the high-quality model: `models/en_US-lessac-high.onnx`
- Lower `tts.speed` (0.75 is more natural than 1.0)
- Adjust `tts.volume` if clipping

### ALSA errors on startup
The `ALSA lib confmisc` and `Unknown PCM` warnings are harmless — they're ALSA probing all available PCM types. As long as your configured device works, ignore them.

## License

MIT
