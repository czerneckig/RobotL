"""Testowy skrypt — uruchamia tylko oczy (SPI) i usta (Pygame) bez AI."""
import time
import math
from media.eyes_controller import EyesController
from media.virtual_mouth import VirtualMouth

if __name__ == "__main__":
    print("[Test] Uruchamiam oczy (SPI)...")
    eyes = EyesController()
    # Diagnostyka: sprawdź stan inicjalizacji oczu
    from media.eyes_controller import HAS_SPIDEV, HAS_GPIO
    print(f"[Test]   spidev dostępny: {HAS_SPIDEV}")
    print(f"[Test]   gpiod dostępny:  {HAS_GPIO}")
    print(f"[Test]   SPI0 (lewe oko): {'OK' if eyes.spi0 else 'BRAK / BŁĄD'}")
    print(f"[Test]   SPI1 (prawe oko): {'OK' if eyes.spi1 else 'BRAK / BŁĄD'}")
    if not eyes.spi0 and not eyes.spi1:
        print("[Test]   ⚠️  Oba ekrany SPI niedostępne — oczy nie będą widoczne!")
    eyes.start()

    print("[Test] Uruchamiam usta (Pygame/DSI)...")
    mouth = VirtualMouth()
    mouth.start()

    print("[Test] Działam! Symuluję ruch ust sinusoidą. Ctrl+C aby zakończyć.")
    try:
        t = 0.0
        while True:
            # Symulacja lip sync — sinusoida 0.0-1.0
            mouth.mouth_openness = (math.sin(t) + 1.0) / 2.0
            t += 0.15
            time.sleep(0.05)
    except KeyboardInterrupt:
        print("\n[Test] Zamykanie...")
        eyes.stop()
        mouth.stop()
        print("[Test] Gotowe.")
