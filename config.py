import os
from dotenv import load_dotenv

load_dotenv()

# API Keys
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
VOICE_ID = os.getenv("GEMINI_VOICE_ID", "Puck")

# ── Konfiguracja Modeli Lokalnych STT i TTS oraz LLM ──────────────────
# Model STT (Whisper): tiny, base, small (base = świetny kompromis szybkości i jakości)
STT_MODEL = os.getenv("WHISPER_MODEL", "base")
STT_LANGUAGE = os.getenv("WHISPER_LANGUAGE", "pl")

# Model TTS (Piper): np. pl_PL-darkman-medium, pl_PL-gosia-medium, pl_PL-mc_speech-medium
TTS_VOICE = os.getenv("PIPER_VOICE", "pl_PL-darkman-medium")
PIPER_MODELS_DIR = os.getenv("PIPER_MODELS_DIR", "/home/czerneckig/RobotL/models/piper")

# Model LLM (Google Gemini): gemini-2.5-flash, gemini-2.0-flash, gemini-1.5-flash
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

# ── Konfiguracja IPC (Komunikacja Brain <-> Body) ──────────────────────
IPC_SOCKET_PATH = os.getenv("ROBOT_IPC_SOCKET", "/tmp/robotl_body.sock")

# ── Konfiguracja Audio / Buffer ───────────────────────────────────────
# Wejście mikrofonu: 16000 Hz dla Whisper i Silero VAD
AUDIO_IN_SAMPLE_RATE = 16000
# Wyjście głośnika: 22050 Hz (natywne dla Piper TTS pl_PL-darkman-medium) lub 24000 Hz
AUDIO_OUT_SAMPLE_RATE = 22050
# Rozmiar bufora odtwarzania (liczba próbek na klatkę PyAudio)
AUDIO_OUT_BUFFER_FRAMES = 1024
# Minimalna liczba milisekund audio do zbuforowania przed rozpoczęciem odtwarzania
AUDIO_JITTER_PREBUFFER_MS = 60

# ── Konfiguracja Piny BCM - Ekran 1 (SPI 0) ────────────────────────────
EYE1_DC = 25
EYE1_RST = 27
EYE1_BL = 22
EYE1_BUS = 0
EYE1_DEVICE = 0

# ── Konfiguracja Piny BCM - Ekran 2 (SPI 1) ────────────────────────────
EYE2_DC = 26
EYE2_RST = 13
EYE2_BL = 6
EYE2_BUS = 1
EYE2_DEVICE = 0

# ── Konfiguracja Szyi (2x MG 996R na Grove 16-Ch PWM Driver / PCA9685) ──

# Adres I2C sterownika Grove / PCA9685 (domyślnie 0x7F)
NECK_I2C_ADDRESS = 0x7F

# Kanały PCA9685 dla serw szyi (dla portów P1 i P2 na płytce Grove)
NECK_PAN_CHANNEL = 0     # Serwo lewo-prawo (kanał 1 / P1)
NECK_TILT_CHANNEL = 1    # Serwo góra-dół (kanał 2 / P2)

# Zakres impulsów MG 996R (µs) — dopasuj do swojego serwa
NECK_SERVO_MIN_PULSE = 500    # Minimalna szerokość impulsu (µs)
NECK_SERVO_MAX_PULSE = 2500   # Maksymalna szerokość impulsu (µs)

# Pozycja centralna serw (stopnie)
NECK_PAN_CENTER = 90     # Centrum osi lewo-prawo
NECK_TILT_CENTER = 90    # Centrum osi góra-dół

# Limity bezpieczeństwa — zakres ruchu (stopnie)
NECK_PAN_MIN = 30        # Maksymalnie w prawo
NECK_PAN_MAX = 150       # Maksymalnie w lewo
NECK_TILT_MIN = 60       # Maksymalnie w górę
NECK_TILT_MAX = 120      # Maksymalnie w dół

# Krok ruchu (stopnie na jedno polecenie)
NECK_STEP_DEGREES = 25


def validate_config():
    missing = []

    if not GEMINI_API_KEY:
        missing.append("GEMINI_API_KEY")
    if missing:
        raise ValueError(f"Brakujące klucze API w zmiennych środowiskowych: {', '.join(missing)}")
