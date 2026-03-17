#!/usr/bin/env bash
# Jarvis Assistant - Startup Script
# Usage: ./start.sh [--install-service]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# --- Ensure CUDA is in PATH (Jetson JetPack) ---
if [ -d "/usr/local/cuda/bin" ]; then
    export PATH=/usr/local/cuda/bin:$PATH
    export CUDA_HOME=/usr/local/cuda
fi

# --- Pre-flight checks ---
check_model() {
    local path="$1" label="$2"
    if [ ! -f "$path" ]; then
        echo "ERROR: $label not found at $path"
        echo "       Check config.yaml or download the model."
        return 1
    fi
}

echo "============================================"
echo " Jarvis Assistant - Startup"
echo "============================================"

# Verify venv exists
if [ ! -d "venv" ]; then
    echo "ERROR: Python virtual environment not found."
    echo "       Run ./setup.sh first."
    exit 1
fi

source venv/bin/activate

# Parse model paths from config.yaml
STT_MODEL=$(python3 -c "import yaml; print(yaml.safe_load(open('config.yaml'))['stt']['model_path'])")
LLM_MODEL=$(python3 -c "import yaml; print(yaml.safe_load(open('config.yaml'))['llm']['model_path'])")
TTS_MODEL=$(python3 -c "import yaml; print(yaml.safe_load(open('config.yaml'))['tts']['model_path'])")

MISSING=0
check_model "$STT_MODEL" "Whisper STT model"    || MISSING=1
check_model "$LLM_MODEL" "LLM model"            || MISSING=1
check_model "$TTS_MODEL" "Piper TTS model"      || MISSING=1

if [ "$MISSING" -ne 0 ]; then
    echo ""
    echo "One or more models are missing. Cannot start."
    exit 1
fi

echo "Models OK:"
echo "  STT: $STT_MODEL"
echo "  LLM: $LLM_MODEL"
echo "  TTS: $TTS_MODEL"

# Ensure MQTT broker is running (needed for IoT control)
if systemctl is-active --quiet mosquitto 2>/dev/null; then
    echo "  MQTT: mosquitto running"
else
    echo "  MQTT: mosquitto not running (IoT commands will fail)"
    echo "        Start with: sudo systemctl start mosquitto"
fi

# Set audio levels (P10S USB speaker - volume doesn't persist across reboots)
ALSA_CARD=$(python3 -c "import yaml; print(yaml.safe_load(open('config.yaml')).get('audio',{}).get('alsa_card',''))" 2>/dev/null)
if [ -n "$ALSA_CARD" ]; then
    echo "Setting audio levels on card $ALSA_CARD..."
    amixer -c "$ALSA_CARD" cset numid=4 2048,2048 >/dev/null 2>&1  # PCM Playback Volume
    amixer -c "$ALSA_CARD" cset numid=6 4096,4096 >/dev/null 2>&1  # Mic Capture Volume
fi

# List available audio devices
echo ""
echo "Audio devices:"
python3 -c "
import pyaudio, os, sys
# Suppress ALSA warnings
os.close(2); os.open(os.devnull, os.O_RDWR)
pa = pyaudio.PyAudio()
# Restore stderr
os.dup2(1, 2)
print('  Input devices:')
found = False
for i in range(pa.get_device_count()):
    info = pa.get_device_info_by_index(i)
    if info['maxInputChannels'] > 0:
        print(f'    [{i}] {info[\"name\"]} (channels={info[\"maxInputChannels\"]})')
        found = True
if not found:
    print('    ** NONE FOUND **')
print('  Output devices:')
found = False
for i in range(pa.get_device_count()):
    info = pa.get_device_info_by_index(i)
    if info['maxOutputChannels'] > 0:
        print(f'    [{i}] {info[\"name\"]} (channels={info[\"maxOutputChannels\"]})')
        found = True
if not found:
    print('    ** NONE FOUND **')
pa.terminate()
" || echo "  (could not enumerate audio devices)"
echo ""

# Ensure log directory exists
mkdir -p logs

# --- Install systemd service if requested ---
if [ "${1:-}" = "--install-service" ]; then
    echo ""
    echo "Installing systemd service..."
    sudo cp jarvis.service /etc/systemd/system/jarvis.service
    sudo systemctl daemon-reload
    sudo systemctl enable jarvis
    sudo systemctl start jarvis
    echo "Service installed and started."
    echo "Check status:  sudo systemctl status jarvis"
    echo "View logs:     journalctl -u jarvis -f"
    exit 0
fi

# --- Run Jarvis ---
echo ""
echo "Starting Jarvis..."
echo "Press Ctrl+C to stop."
echo "============================================"

exec python main.py "$@"
