# Jetson Offline Jarvis Assistant
## Target Platform
NVIDIA Jetson Orin Nano 8GB (JetPack 6 / Ubuntu 22.04)

The system provides a fully offline AI assistant capable of:

- Wake word detection
- Speech recognition
- Conversational AI
- Text to speech
- Script execution
- Local database queries
- IoT device control
- No cloud services

The assistant runs continuously and responds to the wake phrase.

Example interaction:

User: "Jarvis, what is the weather at the marina?"  
Jarvis: queries local weather API or database and speaks response.

User: "Jarvis, show the front gate camera"  
Jarvis: executes script that opens RTSP stream.

User: "Jarvis, turn on dock lights"  
Jarvis: sends MQTT command.

The architecture is modular and designed for reliability on Jetson hardware.

---

# SYSTEM ARCHITECTURE

Mic → Wake Word → Speech To Text → LLM → Command Router → TTS → Speaker

Modules:

- audio_capture
- wake_word_detector
- speech_to_text
- conversation_engine
- command_router
- script_executor
- database_query
- iot_controller
- text_to_speech

All modules communicate through a central Python event loop.

---

# HARDWARE

Compute  
Jetson Orin Nano 8GB

Audio Input  
ReSpeaker USB Mic Array OR any USB microphone

Audio Output  
USB speaker OR USB audio interface

Optional  
MQTT IoT devices  
Local SQLite databases  
RTSP cameras

---

# SOFTWARE STACK

| Component | Software |
|---|---|
| Wake Word | Porcupine |
| Speech Recognition | Whisper.cpp |
| LLM | llama.cpp |
| Text to Speech | Piper |
| Voice Activity Detection | WebRTC VAD |
| Audio | ALSA |
| IoT | MQTT |
| Database | SQLite |
| Language | Python 3.10 |

---

# SYSTEM DIRECTORY STRUCTURE
