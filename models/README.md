# Models Directory

Place your AI models here:

- **Whisper STT**: `ggml-base.en.bin` (downloaded by setup.sh)
- **Piper TTS**: `en_US-lessac-medium.onnx` (downloaded by setup.sh)
- **LLM**: Download a GGUF model manually, e.g.:
  - `TinyLlama-1.1B-Chat-v1.0.Q4_K_M.gguf` (~700MB, fast)
  - `Mistral-7B-Instruct-v0.2.Q4_K_M.gguf` (~4.4GB, better quality)
  
  Rename or update `config.yaml` → `llm.model_path` to match.
