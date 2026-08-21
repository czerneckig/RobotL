import os
from dotenv import load_dotenv

load_dotenv()

# API Keys
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
VOICE_ID = os.getenv("GEMINI_VOICE_ID", "Puck")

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
# Ogranicz, żeby szyja nie przekręciła się za daleko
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
