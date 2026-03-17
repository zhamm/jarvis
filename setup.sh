#!/usr/bin/env bash
# Jarvis Assistant - Setup Script for Jetson Orin Nano
# JetPack 6 / Ubuntu 22.04 / L4T 36.x / CUDA 12.x
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "============================================"
echo " Jarvis Assistant - Jetson Setup"
echo "============================================"

# --- CUDA setup ---
if [ -d "/usr/local/cuda/bin" ]; then
    export PATH=/usr/local/cuda/bin:$PATH
    export CUDA_HOME=/usr/local/cuda
    echo "CUDA found: $(nvcc --version 2>/dev/null | grep release || echo 'nvcc in PATH')"
else
    echo "WARNING: /usr/local/cuda not found. LLM GPU offload won't work."
fi

# --- GPU permissions ---
echo "[0/8] Checking GPU permissions..."
if ! groups "$(whoami)" | grep -qw video; then
    echo "  Adding $(whoami) to video and render groups..."
    sudo usermod -aG video,render "$(whoami)"
    echo "  NOTE: You must log out and back in for group changes to take effect."
fi
# Udev rules for Jetson GPU devices
if [ ! -f /etc/udev/rules.d/99-jetson-gpu.rules ]; then
    echo "  Installing udev rules for /dev/nvmap and /dev/nvhost-*..."
    sudo tee /etc/udev/rules.d/99-jetson-gpu.rules > /dev/null <<'EOF'
KERNEL=="nvmap", MODE="0666"
KERNEL=="nvhost-*", MODE="0666"
EOF
    sudo udevadm control --reload-rules
    sudo udevadm trigger
fi

# --- System Dependencies ---
echo "[1/8] Installing system dependencies..."
sudo apt-get update
sudo apt-get install -y \
    python3.10 \
    python3.10-venv \
    python3.10-dev \
    python3-pip \
    portaudio19-dev \
    libasound2-dev \
    alsa-utils \
    mosquitto \
    mosquitto-clients \
    cmake \
    build-essential \
    ffmpeg \
    wget \
    curl \
    git \
    libssl-dev \
    libopenblas-dev \
    espeak-ng

# --- Python Virtual Environment ---
echo "[2/8] Creating Python virtual environment..."
if [ ! -d "venv" ]; then
    python3.10 -m venv venv
fi
source venv/bin/activate

# --- Python Packages ---
echo "[3/8] Installing Python packages..."
pip install --upgrade pip
# Pin setuptools below 81 (v81+ removed pkg_resources needed by webrtcvad)
pip install "setuptools<81" wheel

pip install -r requirements.txt

# --- Build llama-cpp-python with CUDA ---
echo "[4/8] Building llama-cpp-python with CUDA (sm_87 for Orin)..."
if python -c "import llama_cpp" 2>/dev/null; then
    echo "  llama-cpp-python already installed, skipping (use --force-llm to rebuild)"
else
    CMAKE_ARGS="-DGGML_CUDA=on -DCMAKE_CUDA_ARCHITECTURES=87 -DCMAKE_CUDA_COMPILER=/usr/local/cuda/bin/nvcc" \
        pip install llama-cpp-python --no-cache-dir
fi
if [ "${1:-}" = "--force-llm" ]; then
    CMAKE_ARGS="-DGGML_CUDA=on -DCMAKE_CUDA_ARCHITECTURES=87 -DCMAKE_CUDA_COMPILER=/usr/local/cuda/bin/nvcc" \
        pip install llama-cpp-python --no-cache-dir --force-reinstall
fi

# --- Build pywhispercpp (CPU only, CUDA conflicts with llama-cpp-python) ---
echo "[5/8] Building pywhispercpp (CPU-only)..."
if python -c "import pywhispercpp" 2>/dev/null; then
    echo "  pywhispercpp already installed, skipping (use --force-stt to rebuild)"
else
    TMPDIR=$(mktemp -d)
    git clone --recurse-submodules https://github.com/absadiki/pywhispercpp.git "$TMPDIR/pywhispercpp"
    CMAKE_ARGS="-DGGML_CUDA=OFF" pip install "$TMPDIR/pywhispercpp" --no-build-isolation --no-cache-dir
    rm -rf "$TMPDIR"
fi
if [ "${1:-}" = "--force-stt" ]; then
    TMPDIR=$(mktemp -d)
    git clone --recurse-submodules https://github.com/absadiki/pywhispercpp.git "$TMPDIR/pywhispercpp"
    CMAKE_ARGS="-DGGML_CUDA=OFF" pip install "$TMPDIR/pywhispercpp" --no-build-isolation --no-cache-dir --force-reinstall
    rm -rf "$TMPDIR"
fi

# --- Create Directories ---
echo "[6/8] Creating project directories..."
mkdir -p models data logs scripts

# --- Download Models ---
echo "[7/8] Downloading models..."

# Whisper.cpp tiny.en model (fast, for CPU)
if [ ! -f "models/ggml-tiny.en.bin" ]; then
    echo "  Downloading Whisper tiny.en model..."
    wget -q --show-progress -O models/ggml-tiny.en.bin \
        "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-tiny.en.bin"
fi

# Whisper.cpp base.en model (more accurate, optional upgrade)
if [ ! -f "models/ggml-base.en.bin" ]; then
    echo "  Downloading Whisper base.en model..."
    wget -q --show-progress -O models/ggml-base.en.bin \
        "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.en.bin"
fi

# Piper TTS high quality model
if [ ! -f "models/en_US-lessac-high.onnx" ]; then
    echo "  Downloading Piper TTS high-quality model..."
    wget -q --show-progress -O models/en_US-lessac-high.onnx \
        "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/lessac/high/en_US-lessac-high.onnx"
    wget -q --show-progress -O models/en_US-lessac-high.onnx.json \
        "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/lessac/high/en_US-lessac-high.onnx.json"
fi

# Piper TTS medium model (fallback / faster)
if [ ! -f "models/en_US-lessac-medium.onnx" ]; then
    echo "  Downloading Piper TTS medium model..."
    wget -q --show-progress -O models/en_US-lessac-medium.onnx \
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx"
    wget -q --show-progress -O models/en_US-lessac-medium.onnx.json \
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json"
fi

# Piper binary
if ! command -v piper &>/dev/null; then
    echo "  Installing Piper TTS binary..."
    pip install piper-tts
fi

echo ""
echo "  NOTE: You must manually download an LLM model (GGUF format) to models/"
echo "  Recommended for 8GB Jetson: Llama-3.2-3B-Instruct-Q4_K_S.gguf"
echo "  Then set config.yaml → llm.model_path"
echo ""

# --- Install Systemd Service ---
echo "[8/8] Installing systemd service..."
sudo cp jarvis.service /etc/systemd/system/jarvis.service
sudo systemctl daemon-reload
echo "  Service installed. Enable with: sudo systemctl enable jarvis"
echo "  Start with: sudo systemctl start jarvis"

echo ""
echo "============================================"
echo " Setup complete!"
echo ""
echo " Before running:"
echo "   1. Download an LLM model to models/"
echo "   2. Verify audio devices: arecord -l && aplay -l"
echo "   3. Update config.yaml audio device names if needed"
echo ""
echo " Run manually:  ./start.sh"
echo " Run as service: sudo systemctl start jarvis"
echo ""
echo " Rebuild options:"
echo "   ./setup.sh --force-llm   # Rebuild llama-cpp-python"
echo "   ./setup.sh --force-stt   # Rebuild pywhispercpp"
echo "============================================"
