import os
from dotenv import load_dotenv

load_dotenv()

# API Keys
DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "EXAVITQu4vr4xnSDxMaL")

# Konfiguracja Piny BCM - Ekran 1 (SPI 0)
EYE1_DC = 25
EYE1_RST = 27
EYE1_BL = 22
EYE1_BUS = 0
EYE1_DEVICE = 0

# Konfiguracja Piny BCM - Ekran 2 (SPI 1)
EYE2_DC = 26
EYE2_RST = 13
EYE2_BL = 6
EYE2_BUS = 1
EYE2_DEVICE = 0

def validate_config():
    missing = []
    if not DEEPGRAM_API_KEY:
        missing.append("DEEPGRAM_API_KEY")
    if not GEMINI_API_KEY:
        missing.append("GEMINI_API_KEY")
    if not ELEVENLABS_API_KEY:
        missing.append("ELEVENLABS_API_KEY")
    if missing:
        raise ValueError(f"Brakujące klucze API w zmiennych środowiskowych: {', '.join(missing)}")