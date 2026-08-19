#!/usr/bin/env python3
"""Skrypt testowy serwomechanizmów MG 996R na PCA9685.

Testuje oba serwa szyi robota (PAN i TILT) w bezpieczny sposób,
bez uruchamiania pełnego pipeline'u AI.

Użycie:
    python3 test_servos.py              # Pełny zestaw testów
    python3 test_servos.py --interactive  # Tryb interaktywny (ręczne sterowanie)
"""

import sys
import time
import argparse

# Importuj konfigurację z projektu
import config

# Spróbuj załadować bibliotekę ServoKit
try:
    from adafruit_servokit import ServoKit
    SERVOKIT_AVAILABLE = True
except (ImportError, RuntimeError, NotImplementedError) as e:
    SERVOKIT_AVAILABLE = False
    _SERVOKIT_ERROR = str(e)


def print_header(text):
    print(f"\n{'='*60}")
    print(f"  {text}")
    print(f"{'='*60}")


def print_step(text):
    print(f"  ► {text}", flush=True)


def print_ok(text):
    print(f"  ✓ {text}", flush=True)


def print_err(text):
    print(f"  ✗ {text}", flush=True)


def check_i2c():
    """Sprawdza czy PCA9685 jest widoczny na magistrali I2C."""
    print_header("TEST 1: Wykrywanie PCA9685 na I2C")

    import subprocess
    try:
        result = subprocess.run(
            ["i2cdetect", "-y", "-a", "1"],
            capture_output=True, text=True, timeout=5
        )
        print(result.stdout)

        addr_hex = f"{config.NECK_I2C_ADDRESS:02x}"
        if f" {addr_hex} " in result.stdout or f" {addr_hex}\n" in result.stdout:
            print_ok(f"PCA9685 wykryty na adresie 0x{addr_hex}")
            return True
        else:
            print_err(f"PCA9685 NIE wykryty na adresie 0x{addr_hex}")
            print("    Sprawdź: 1) I2C włączone (sudo raspi-config)")
            print("              2) Grove HAT podłączony")
            print("              3) PWM Driver na magistrali I2C")
            return False
    except FileNotFoundError:
        print_err("Narzędzie i2cdetect nie jest zainstalowane.")
        print("    Zainstaluj: sudo apt install i2c-tools")
        return False
    except Exception as e:
        print_err(f"Błąd wykrywania I2C: {e}")
        return False


def init_servos():
    """Inicjalizuje ServoKit i konfiguruje zakresy impulsów."""
    print_header("TEST 2: Inicjalizacja ServoKit / PCA9685")

    if not SERVOKIT_AVAILABLE:
        print_err(f"Biblioteka ServoKit niedostępna: {_SERVOKIT_ERROR}")
        print("    Na Raspberry Pi zainstaluj: pip install adafruit-circuitpython-servokit RPi.GPIO")
        return None

    try:
        print_step(f"Tworzenie ServoKit (16 kanałów, adres 0x{config.NECK_I2C_ADDRESS:02x})...")
        kit = ServoKit(channels=16, address=config.NECK_I2C_ADDRESS)
        print_ok("ServoKit zainicjalizowany")

        print_step(f"Konfiguracja zakresów impulsów: {config.NECK_SERVO_MIN_PULSE}–{config.NECK_SERVO_MAX_PULSE} µs")
        kit.servo[config.NECK_PAN_CHANNEL].set_pulse_width_range(
            config.NECK_SERVO_MIN_PULSE, config.NECK_SERVO_MAX_PULSE
        )
        kit.servo[config.NECK_TILT_CHANNEL].set_pulse_width_range(
            config.NECK_SERVO_MIN_PULSE, config.NECK_SERVO_MAX_PULSE
        )
        print_ok("Zakresy impulsów skonfigurowane")

        return kit
    except Exception as e:
        print_err(f"Błąd inicjalizacji: {e}")
        return None


def smooth_move(kit, channel, from_angle, to_angle, step_delay=0.012):
    """Płynne przesunięcie serwa z kąta A do kąta B."""
    from_angle = max(0, min(180, int(from_angle)))
    to_angle = max(0, min(180, int(to_angle)))

    step = 1 if to_angle > from_angle else -1
    for angle in range(from_angle, to_angle + step, step):
        kit.servo[channel].angle = angle
        time.sleep(step_delay)


def test_center(kit):
    """Centruje oba serwa."""
    print_header("TEST 3: Centrowanie serw")

    print_step(f"PAN → {config.NECK_PAN_CENTER}° (kanał {config.NECK_PAN_CHANNEL})")
    kit.servo[config.NECK_PAN_CHANNEL].angle = config.NECK_PAN_CENTER
    time.sleep(0.5)
    print_ok(f"PAN ustawiony na {config.NECK_PAN_CENTER}°")

    print_step(f"TILT → {config.NECK_TILT_CENTER}° (kanał {config.NECK_TILT_CHANNEL})")
    kit.servo[config.NECK_TILT_CHANNEL].angle = config.NECK_TILT_CENTER
    time.sleep(0.5)
    print_ok(f"TILT ustawiony na {config.NECK_TILT_CENTER}°")


def test_pan_range(kit):
    """Testuje pełny zakres ruchu PAN (lewo-prawo)."""
    print_header("TEST 4: Zakres PAN (lewo-prawo)")
    ch = config.NECK_PAN_CHANNEL
    center = config.NECK_PAN_CENTER

    # Centrum → prawo (min)
    print_step(f"Ruch: centrum ({center}°) → prawo ({config.NECK_PAN_MIN}°)")
    smooth_move(kit, ch, center, config.NECK_PAN_MIN)
    print_ok(f"Pozycja: {config.NECK_PAN_MIN}° (prawo)")
    time.sleep(0.5)

    # Prawo → lewo (max)
    print_step(f"Ruch: prawo ({config.NECK_PAN_MIN}°) → lewo ({config.NECK_PAN_MAX}°)")
    smooth_move(kit, ch, config.NECK_PAN_MIN, config.NECK_PAN_MAX)
    print_ok(f"Pozycja: {config.NECK_PAN_MAX}° (lewo)")
    time.sleep(0.5)

    # Lewo → centrum
    print_step(f"Ruch: lewo ({config.NECK_PAN_MAX}°) → centrum ({center}°)")
    smooth_move(kit, ch, config.NECK_PAN_MAX, center)
    print_ok(f"Powrót do centrum: {center}°")
    time.sleep(0.3)


def test_tilt_range(kit):
    """Testuje pełny zakres ruchu TILT (góra-dół)."""
    print_header("TEST 5: Zakres TILT (góra-dół)")
    ch = config.NECK_TILT_CHANNEL
    center = config.NECK_TILT_CENTER

    # Centrum → góra (min)
    print_step(f"Ruch: centrum ({center}°) → góra ({config.NECK_TILT_MIN}°)")
    smooth_move(kit, ch, center, config.NECK_TILT_MIN)
    print_ok(f"Pozycja: {config.NECK_TILT_MIN}° (góra)")
    time.sleep(0.5)

    # Góra → dół (max)
    print_step(f"Ruch: góra ({config.NECK_TILT_MIN}°) → dół ({config.NECK_TILT_MAX}°)")
    smooth_move(kit, ch, config.NECK_TILT_MIN, config.NECK_TILT_MAX)
    print_ok(f"Pozycja: {config.NECK_TILT_MAX}° (dół)")
    time.sleep(0.5)

    # Dół → centrum
    print_step(f"Ruch: dół ({config.NECK_TILT_MAX}°) → centrum ({center}°)")
    smooth_move(kit, ch, config.NECK_TILT_MAX, center)
    print_ok(f"Powrót do centrum: {center}°")
    time.sleep(0.3)


def test_nod(kit):
    """Testuje gest kiwnięcia głową (tak)."""
    print_header("TEST 6: Gest kiwnięcia (TAK)")
    ch = config.NECK_TILT_CHANNEL
    center = config.NECK_TILT_CENTER

    print_step("Wykonuję kiwnięcie głową...")
    for i in range(2):
        smooth_move(kit, ch, center, center - 15, step_delay=0.01)
        smooth_move(kit, ch, center - 15, center + 10, step_delay=0.01)
        smooth_move(kit, ch, center + 10, center, step_delay=0.01)
    print_ok("Kiwnięcie wykonane")
    time.sleep(0.3)


def test_shake(kit):
    """Testuje gest kręcenia głową (nie)."""
    print_header("TEST 7: Gest kręcenia głową (NIE)")
    ch = config.NECK_PAN_CHANNEL
    center = config.NECK_PAN_CENTER

    print_step("Wykonuję kręcenie głową...")
    for i in range(2):
        smooth_move(kit, ch, center, center + 20, step_delay=0.01)
        smooth_move(kit, ch, center + 20, center - 20, step_delay=0.01)
        smooth_move(kit, ch, center - 20, center, step_delay=0.01)
    print_ok("Kręcenie wykonane")
    time.sleep(0.3)


def test_combined_movement(kit):
    """Testuje ruch po przekątnej (PAN + TILT jednocześnie)."""
    print_header("TEST 8: Ruch kombinowany (przekątna)")
    pan_ch = config.NECK_PAN_CHANNEL
    tilt_ch = config.NECK_TILT_CHANNEL
    pan_center = config.NECK_PAN_CENTER
    tilt_center = config.NECK_TILT_CENTER

    corners = [
        ("lewy górny", config.NECK_PAN_MAX, config.NECK_TILT_MIN),
        ("prawy górny", config.NECK_PAN_MIN, config.NECK_TILT_MIN),
        ("prawy dolny", config.NECK_PAN_MIN, config.NECK_TILT_MAX),
        ("lewy dolny", config.NECK_PAN_MAX, config.NECK_TILT_MAX),
    ]

    for name, pan_target, tilt_target in corners:
        print_step(f"Ruch do narożnika: {name} (PAN={pan_target}°, TILT={tilt_target}°)")
        # Ruszamy oba serwa "jednocześnie" (krok po kroku naprzemiennie)
        pan_current = kit.servo[pan_ch].angle or pan_center
        tilt_current = kit.servo[tilt_ch].angle or tilt_center

        pan_steps = abs(int(pan_target - pan_current))
        tilt_steps = abs(int(tilt_target - tilt_current))
        total_steps = max(pan_steps, tilt_steps, 1)

        for i in range(total_steps + 1):
            t = i / total_steps
            pan_now = pan_current + (pan_target - pan_current) * t
            tilt_now = tilt_current + (tilt_target - tilt_current) * t
            kit.servo[pan_ch].angle = max(0, min(180, pan_now))
            kit.servo[tilt_ch].angle = max(0, min(180, tilt_now))
            time.sleep(0.01)

        print_ok(f"Pozycja: {name}")
        time.sleep(0.3)

    # Powrót do centrum
    print_step("Powrót do centrum...")
    pan_current = kit.servo[pan_ch].angle or pan_center
    tilt_current = kit.servo[tilt_ch].angle or tilt_center
    pan_steps = abs(int(pan_center - pan_current))
    tilt_steps = abs(int(tilt_center - tilt_current))
    total_steps = max(pan_steps, tilt_steps, 1)

    for i in range(total_steps + 1):
        t = i / total_steps
        kit.servo[pan_ch].angle = max(0, min(180, pan_current + (pan_center - pan_current) * t))
        kit.servo[tilt_ch].angle = max(0, min(180, tilt_current + (tilt_center - tilt_current) * t))
        time.sleep(0.01)

    print_ok("Wycentrowano")


def release_servos(kit):
    """Wyłącza sygnał PWM (serwa się rozluźniają)."""
    print_header("Wyłączanie sygnału PWM")
    try:
        kit.servo[config.NECK_PAN_CHANNEL].angle = None
        kit.servo[config.NECK_TILT_CHANNEL].angle = None
        print_ok("Sygnał PWM wyłączony — serwa rozluźnione")
    except Exception as e:
        print_err(f"Błąd wyłączania PWM: {e}")


def interactive_mode(kit):
    """Tryb interaktywny — ręczne sterowanie serwami z klawiatury."""
    print_header("TRYB INTERAKTYWNY")
    print("""
  Sterowanie:
    a/d  — PAN lewo/prawo (krok 5°)
    w/s  — TILT góra/dół (krok 5°)
    A/D  — PAN lewo/prawo (krok 15°)
    W/S  — TILT góra/dół (krok 15°)
    c    — Wycentruj
    n    — Kiwnij głową (tak)
    m    — Kręć głową (nie)
    p    — Pokaż aktualną pozycję
    r    — Zwolnij PWM (rozluźnij serwa)
    0-9  — Ustaw PAN na 0°-180° (0=0°, 5=90°, 9=180°)
    q    — Wyjście
    """)

    pan = config.NECK_PAN_CENTER
    tilt = config.NECK_TILT_CENTER

    while True:
        try:
            cmd = input("  > ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if not cmd:
            continue

        if cmd == 'q':
            break
        elif cmd == 'a':
            pan = min(config.NECK_PAN_MAX, pan + 5)
        elif cmd == 'd':
            pan = max(config.NECK_PAN_MIN, pan - 5)
        elif cmd == 'A':
            pan = min(config.NECK_PAN_MAX, pan + 15)
        elif cmd == 'D':
            pan = max(config.NECK_PAN_MIN, pan - 15)
        elif cmd == 'w':
            tilt = max(config.NECK_TILT_MIN, tilt - 5)
        elif cmd == 's':
            tilt = min(config.NECK_TILT_MAX, tilt + 5)
        elif cmd == 'W':
            tilt = max(config.NECK_TILT_MIN, tilt - 15)
        elif cmd == 'S':
            tilt = min(config.NECK_TILT_MAX, tilt + 15)
        elif cmd == 'c':
            pan = config.NECK_PAN_CENTER
            tilt = config.NECK_TILT_CENTER
        elif cmd == 'n':
            test_nod(kit)
            continue
        elif cmd == 'm':
            test_shake(kit)
            continue
        elif cmd == 'p':
            real_pan = kit.servo[config.NECK_PAN_CHANNEL].angle
            real_tilt = kit.servo[config.NECK_TILT_CHANNEL].angle
            print(f"    PAN={real_pan}° (target={pan}°), TILT={real_tilt}° (target={tilt}°)")
            continue
        elif cmd == 'r':
            release_servos(kit)
            continue
        elif cmd.isdigit() and len(cmd) == 1:
            pan = int(cmd) * 20
            pan = max(config.NECK_PAN_MIN, min(config.NECK_PAN_MAX, pan))
        else:
            print(f"    Nieznane polecenie: '{cmd}'")
            continue

        # Wykonaj ruch
        smooth_move(kit, config.NECK_PAN_CHANNEL,
                    kit.servo[config.NECK_PAN_CHANNEL].angle or config.NECK_PAN_CENTER, pan,
                    step_delay=0.008)
        smooth_move(kit, config.NECK_TILT_CHANNEL,
                    kit.servo[config.NECK_TILT_CHANNEL].angle or config.NECK_TILT_CENTER, tilt,
                    step_delay=0.008)
        print(f"    PAN={pan}°, TILT={tilt}°")


def run_all_tests():
    """Uruchamia pełny zestaw testów."""
    print_header("TESTY SERWOMECHANIZMÓW ROBOTA")
    print(f"  Konfiguracja:")
    print(f"    I2C adres:        0x{config.NECK_I2C_ADDRESS:02x}")
    print(f"    PAN kanał:        {config.NECK_PAN_CHANNEL}")
    print(f"    TILT kanał:       {config.NECK_TILT_CHANNEL}")
    print(f"    Impulsy:          {config.NECK_SERVO_MIN_PULSE}–{config.NECK_SERVO_MAX_PULSE} µs")
    print(f"    PAN zakres:       {config.NECK_PAN_MIN}°–{config.NECK_PAN_MAX}° (centrum {config.NECK_PAN_CENTER}°)")
    print(f"    TILT zakres:      {config.NECK_TILT_MIN}°–{config.NECK_TILT_MAX}° (centrum {config.NECK_TILT_CENTER}°)")
    print(f"    Krok domyślny:    {config.NECK_STEP_DEGREES}°")

    # Test 1: I2C
    i2c_ok = check_i2c()
    if not i2c_ok:
        print("\n⚠ PCA9685 nie wykryty na I2C — kontynuuję próbę inicjalizacji...\n")

    # Test 2: Inicjalizacja
    kit = init_servos()
    if kit is None:
        print_header("WYNIK: NIEPOWODZENIE")
        print("  Nie udało się zainicjalizować ServoKit.")
        print("  Sprawdź połączenia sprzętowe i biblioteki.")
        return False

    try:
        # Test 3: Centrowanie
        test_center(kit)
        time.sleep(1)

        # Test 4: PAN
        input("\n  Naciśnij Enter, aby rozpocząć test PAN (lewo-prawo)...")
        test_pan_range(kit)
        time.sleep(0.5)

        # Test 5: TILT
        input("\n  Naciśnij Enter, aby rozpocząć test TILT (góra-dół)...")
        test_tilt_range(kit)
        time.sleep(0.5)

        # Test 6: Kiwnięcie
        input("\n  Naciśnij Enter, aby przetestować kiwnięcie głową...")
        test_nod(kit)
        time.sleep(0.5)

        # Test 7: Kręcenie
        input("\n  Naciśnij Enter, aby przetestować kręcenie głową...")
        test_shake(kit)
        time.sleep(0.5)

        # Test 8: Ruch kombinowany
        input("\n  Naciśnij Enter, aby przetestować ruch po przekątnych...")
        test_combined_movement(kit)

        print_header("WYNIK: WSZYSTKIE TESTY ZAKOŃCZONE POMYŚLNIE ✓")
        return True

    except KeyboardInterrupt:
        print("\n\n  Przerwano przez użytkownika (Ctrl+C)")
        return False

    finally:
        # Zawsze centruj i zwolnij serwa na koniec
        print("\n  Centrowanie i wyłączanie serw...", flush=True)
        try:
            smooth_move(kit, config.NECK_PAN_CHANNEL,
                        kit.servo[config.NECK_PAN_CHANNEL].angle or config.NECK_PAN_CENTER,
                        config.NECK_PAN_CENTER, step_delay=0.015)
            smooth_move(kit, config.NECK_TILT_CHANNEL,
                        kit.servo[config.NECK_TILT_CHANNEL].angle or config.NECK_TILT_CENTER,
                        config.NECK_TILT_CENTER, step_delay=0.015)
        except Exception:
            pass
        release_servos(kit)


def main():
    parser = argparse.ArgumentParser(description="Test serwomechanizmów robota Robotek")
    parser.add_argument("--interactive", "-i", action="store_true",
                        help="Tryb interaktywny (ręczne sterowanie z klawiatury)")
    args = parser.parse_args()

    if args.interactive:
        kit = init_servos()
        if kit is None:
            print_err("Nie udało się zainicjalizować ServoKit.")
            sys.exit(1)
        try:
            test_center(kit)
            interactive_mode(kit)
        finally:
            print("\n  Centrowanie i wyłączanie serw...", flush=True)
            try:
                smooth_move(kit, config.NECK_PAN_CHANNEL,
                            kit.servo[config.NECK_PAN_CHANNEL].angle or config.NECK_PAN_CENTER,
                            config.NECK_PAN_CENTER, step_delay=0.015)
                smooth_move(kit, config.NECK_TILT_CHANNEL,
                            kit.servo[config.NECK_TILT_CHANNEL].angle or config.NECK_TILT_CENTER,
                            config.NECK_TILT_CENTER, step_delay=0.015)
            except Exception:
                pass
            release_servos(kit)
    else:
        success = run_all_tests()
        sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
