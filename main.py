#!/usr/bin/env python3
"""RobotL - Główny program uruchomieniowy (Orchestrator).

Uruchamia dwa całkowicie odseparowane procesy:
1. 🤖 BODY  (Ciało: wyświetlacze oczu, ekran ust, serwa szyi, odtwarzacz wideo, serwer IPC)
2. 🧠 BRAIN (Mózg: Gemini Live LLM, synteza mowy, buforowany transport audio, klient IPC)

Rozdzielenie na dwa niezależne procesy systemu operacyjnego:
- Całkowicie eliminuje blokowanie GIL przez Pygame/SPI/I2C podczas mowy.
- Eliminuje zacinanie się dźwięku i mowy robota (ALSA buffer underruns / jitter).
- Umożliwia niezależny restart i testowanie modułów.

Użycie:
    python main.py              # Pełny start (Ciało + Mózg)
    python main.py --brain-only # Uruchom tylko Mózg
    python main.py --body-only  # Uruchom tylko Ciało
    python main.py --no-eyes    # Pełny start bez wyświetlaczy oczu SPI
    python main.py --no-neck    # Pełny start bez serwomechanizmów szyi
"""

import argparse
import os
import signal
import subprocess
import sys
import time

import config


def wait_for_ipc_socket(socket_path: str, timeout: float = 8.0) -> bool:
    """Czeka na pojawienie się gniazda IPC serwera Body."""
    start_time = time.time()
    while time.time() - start_time < timeout:
        if os.path.exists(socket_path):
            return True
        time.sleep(0.1)
    return False


def main():
    parser = argparse.ArgumentParser(description="RobotL - Główny launcher robota")
    parser.add_argument("--brain-only", action="store_true", help="Uruchom tylko moduł Brain (AI/Audio)")
    parser.add_argument("--body-only", action="store_true", help="Uruchom tylko moduł Body (Wyświetlacze/Serwa)")
    parser.add_argument("--no-eyes", action="store_true", help="Wyłącz wyświetlacze oczu SPI")
    parser.add_argument("--no-mouth", action="store_true", help="Wyłącz ekran ust Pygame")
    parser.add_argument("--no-neck", action="store_true", help="Wyłącz serwomechanizmy szyi")
    parser.add_argument("--no-media", action="store_true", help="Wyłącz odtwarzacz wideo mpv")
    parser.add_argument("--legacy-brain", action="store_true", help="Użyj starego mózgu w Pythonie (Pipecat)")
    parser.add_argument("--rust-body", action="store_true", help="Użyj modułu Body w Rust")
    args = parser.parse_args()

    python_bin = sys.executable

    # Detekcja skompilowanej binarki Rust Brain
    rust_brain_candidates = [
        os.path.join(os.path.dirname(__file__), "brain_rust", "target", "release", "robotl-brain"),
        os.path.join(os.path.dirname(__file__), "brain_rust", "target", "debug", "robotl-brain"),
    ]
    rust_bin = next((p for p in rust_brain_candidates if os.path.exists(p)), None)

    brain_cmd = [python_bin, "brain.py"]
    if not args.legacy_brain and rust_bin:
        brain_cmd = [rust_bin, "--brain-only"]
        print(f"[Launcher] Wykryto zoptymalizowany moduł Rust Brain: {rust_bin}", flush=True)

    # 1. Tryb tylko Brain
    if args.brain_only:
        print(f"[Launcher] Uruchamianie tylko modułu BRAIN ({'Rust' if brain_cmd[0] != python_bin else 'Python'})...", flush=True)
        proc = subprocess.Popen(brain_cmd)
        try:
            proc.wait()
        except KeyboardInterrupt:
            proc.terminate()
            proc.wait()
        return

    # 2. Tryb tylko Body
    if args.body_only:
        print("[Launcher] Uruchamianie tylko modułu BODY...", flush=True)
        body_cmd = [python_bin, "body.py"]
        if args.no_eyes: body_cmd.append("--no-eyes")
        if args.no_mouth: body_cmd.append("--no-mouth")
        if args.no_neck: body_cmd.append("--no-neck")
        if args.no_media: body_cmd.append("--no-media")

        proc = subprocess.Popen(body_cmd)
        try:
            proc.wait()
        except KeyboardInterrupt:
            proc.terminate()
            proc.wait()
        return

    # 3. Tryb Pełny: Uruchomienie BODY oraz BRAIN w osobnych procesach
    print("=" * 65)
    print("  🚀 ROBOTL - Startowanie architektury wieloprocesowej")
    print("     Proces 1: [BODY]  Wyświetlacze (Oczy/Usta), Serwa szyi, Media")
    print("     Proces 2: [BRAIN] Gemini Live LLM, Płynne Audio, Rozpoznawanie")
    print("=" * 65 + "\n", flush=True)

    # Przygotuj polecenie dla Body
    body_cmd = [python_bin, "body.py"]
    if args.no_eyes: body_cmd.append("--no-eyes")
    if args.no_mouth: body_cmd.append("--no-mouth")
    if args.no_neck: body_cmd.append("--no-neck")
    if args.no_media: body_cmd.append("--no-media")

    # Usuń ewentualne stare gniazdo IPC
    if os.path.exists(config.IPC_SOCKET_PATH):
        try:
            os.unlink(config.IPC_SOCKET_PATH)
        except OSError:
            pass

    body_proc = None
    brain_proc = None

    try:
        # Krok 1: Uruchomienie procesu Body
        print("[Launcher] 1/2 Uruchamianie procesu BODY...", flush=True)
        body_proc = subprocess.Popen(body_cmd)

        # Krok 2: Oczekiwanie na gotowość serwera IPC Body
        print("[Launcher] Oczekiwanie na gotowość gniazda IPC...", flush=True)
        if wait_for_ipc_socket(config.IPC_SOCKET_PATH, timeout=10.0):
            print("[Launcher] Gniazdo IPC gotowe!", flush=True)
        else:
            print("[Launcher] ⚠️ Ostrzeżenie: Przekroczono limit czasu oczekiwania na IPC Body. Kontynuuję start Brain...", flush=True)

        # Krok 3: Uruchomienie procesu Brain
        print(f"[Launcher] 2/2 Uruchamianie procesu BRAIN ({'Rust' if brain_cmd[0] != python_bin else 'Python'})...", flush=True)
        brain_proc = subprocess.Popen(brain_cmd)

        # Krok 4: Nadzorowanie procesów
        while True:
            # Sprawdź czy któryś proces zakończył działanie
            body_ret = body_proc.poll()
            brain_ret = brain_proc.poll()

            if body_ret is not None or brain_ret is not None:
                print("\n[Launcher] Jeden z procesów zakończył działanie — zamykanie całości...", flush=True)
                break

            time.sleep(0.5)

    except (KeyboardInterrupt, SystemExit):
        print("\n[Launcher] Otrzymano sygnał zamknięcia (Ctrl+C / Ctrl+X)...", flush=True)

    finally:
        print("[Launcher] Zamykanie procesów potomnych...", flush=True)

        # Wyślij sygnał SIGINT/SIGTERM do obu procesów
        for p, name in ((brain_proc, "BRAIN"), (body_proc, "BODY")):
            if p and p.poll() is None:
                try:
                    p.send_signal(signal.SIGINT)
                except Exception:
                    pass

        # Poczekaj na bezpieczne zamknięcie
        time.sleep(1.0)
        for p, name in ((brain_proc, "BRAIN"), (body_proc, "BODY")):
            if p and p.poll() is None:
                try:
                    p.terminate()
                    p.wait(timeout=2.0)
                except Exception:
                    try:
                        p.kill()
                    except Exception:
                        pass

        # Usunięcie gniazda IPC
        if os.path.exists(config.IPC_SOCKET_PATH):
            try:
                os.unlink(config.IPC_SOCKET_PATH)
            except OSError:
                pass

        print("[Launcher] Wszystkie procesy robota zostały bezpiecznie zakończone.", flush=True)


if __name__ == "__main__":
    main()
