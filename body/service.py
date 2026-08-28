"""Główny serwis Ciała robota (Body Service).

Odpowiada za sterowanie elementami fizycznymi i wizualnymi robota:
1. Oczy robota (2x okrągłe wyświetlacze GC9A01 przez SPI).
2. Usta robota i wyświetlanie obrazów (ekran DSI przez Pygame / KMSDRM).
3. Szyja robota (2x serwa MG 996R przez sterownik PCA9685 I2C).
4. Odtwarzacz wideo YouTube (mpv / yt-dlp).
5. Serwer IPC nasłuchujący poleceń od Mózgu (Brain).
"""

import asyncio
import os
import signal
import subprocess
import sys
import threading
import time
from typing import Any, Dict, Optional

# Automatyczne wykrywanie środowiska graficznego (X11 vs framebuffer)
if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
    os.environ.setdefault("SDL_VIDEODRIVER", "kmsdrm")
else:
    os.environ.setdefault("DISPLAY", ":0")

import config
from common.ipc import BodyServer
from media.eyes_controller import EyesController
from media.virtual_mouth import VirtualMouth
from media.neck_controller import NeckController
from media.media_player import MediaPlayer


class BodyService:
    """Zarządza wszystkimi urządzeniami wykonawczymi i serwerem IPC Ciała."""

    def __init__(
        self,
        enable_eyes: bool = True,
        enable_mouth: bool = True,
        enable_neck: bool = True,
        enable_media: bool = True,
        socket_path: str = config.IPC_SOCKET_PATH,
    ):
        self.enable_eyes = enable_eyes
        self.enable_mouth = enable_mouth
        self.enable_neck = enable_neck
        self.enable_media = enable_media
        self.socket_path = socket_path

        self.eyes: Optional[EyesController] = None
        self.virtual_mouth: Optional[VirtualMouth] = None
        self.neck: Optional[NeckController] = None
        self.media_player: Optional[MediaPlayer] = None
        self.ipc_server = BodyServer(socket_path=self.socket_path)

        self._running = False
        self._shutdown_event = asyncio.Event()
        self._shutdown_os = False
        self._loop = None

    async def start(self):
        """Inicjalizuje sprzęt i uruchamia serwer IPC."""
        self._loop = asyncio.get_running_loop()
        self._running = True

        print("\n" + "=" * 60)
        print("  🤖 [Body] Uruchamianie Ciała Robota (Wyświetlacze & Serwa)...")
        print("=" * 60 + "\n", flush=True)

        # 1. Inicjalizacja Oczu (SPI GC9A01)
        if self.enable_eyes:
            try:
                print("[Body] Inicjalizacja wyświetlaczy oczu (SPI 0 & SPI 1)...", flush=True)
                self.eyes = EyesController()
                self.eyes.start()
                print("[Body] Oczy zainicjalizowane.", flush=True)
            except Exception as e:
                print(f"[Body] ⚠️ Błąd inicjalizacji oczu: {e}", flush=True)
                self.eyes = None

        # 2. Inicjalizacja Ust (Pygame / DSI)
        if self.enable_mouth:
            try:
                print("[Body] Inicjalizacja ekranu ust (DSI / Pygame)...", flush=True)
                self.virtual_mouth = VirtualMouth(on_ctrl_x=self._trigger_shutdown_from_thread)
                self.virtual_mouth.start()
                print("[Body] Ekran ust zainicjalizowany.", flush=True)
            except Exception as e:
                print(f"[Body] ⚠️ Błąd inicjalizacji ust: {e}", flush=True)
                self.virtual_mouth = None

        # 3. Inicjalizacja Szyi (PCA9685 I2C)
        if self.enable_neck:
            try:
                print("[Body] Inicjalizacja serwomechanizmów szyi (PCA9685 I2C)...", flush=True)
                self.neck = NeckController()
                self.neck.start()
                print("[Body] Szyja zainicjalizowana.", flush=True)
            except Exception as e:
                print(f"[Body] ⚠️ Błąd inicjalizacji szyi: {e}", flush=True)
                self.neck = None

        # 4. Inicjalizacja Odtwarzacza Multimediów
        if self.enable_media:
            self.media_player = MediaPlayer(virtual_mouth_instance=self.virtual_mouth)
            print("[Body] Odtwarzacz multimediów gotowy.", flush=True)

        # 5. Konfiguracja i uruchomienie serwera IPC
        self._setup_ipc_handlers()
        await self.ipc_server.start()

        # Obsługa sygnałów zamknięcia
        def handle_signal():
            print("\n[Body] Otrzymano sygnał zamknięcia...", flush=True)
            self._trigger_shutdown_from_thread()

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                self._loop.add_signal_handler(sig, handle_signal)
            except (NotImplementedError, ValueError):
                pass

        cleanup_stdin = setup_stdin_listener(handle_signal)

        print("\n" + "=" * 60)
        print("  🟢 Ciało robota (Body) jest aktywne i czeka na polecenia z Brain!")
        print("  Gniazdo IPC:", self.socket_path)
        print("=" * 60 + "\n", flush=True)

        # Czekaj do momentu żądania zamknięcia
        try:
            await self._shutdown_event.wait()
        finally:
            if cleanup_stdin:
                cleanup_stdin()
            await self.stop()

    def _setup_ipc_handlers(self):
        """Rejestruje handlery komend IPC odbieranych od Brain."""

        # Lip sync — natychmiastowa zmiana otwartości ust
        def handle_lip_sync(openness: float):
            if self.virtual_mouth:
                self.virtual_mouth.mouth_openness = openness

        self.ipc_server.set_lip_sync_callback(handle_lip_sync)

        # Ruchy głowy
        async def handle_move_head(params: Dict[str, Any]) -> Dict[str, Any]:
            if not self.neck:
                return {"status": "error", "message": "Moduł szyi jest wyłączony."}

            direction = params.get("direction", "center")
            amount = params.get("amount", None)

            if direction == "nod":
                return self.neck.nod()
            elif direction == "shake":
                return self.neck.shake()
            else:
                return self.neck.move_head(direction, amount)

        # Wideo
        async def handle_play_video(params: Dict[str, Any]) -> Dict[str, Any]:
            topic = params.get("topic", "default_learning")
            if self.media_player:
                self.media_player.play_video(topic)
                return {"status": "success", "message": f"Wideo '{topic}' uruchomione."}
            return {"status": "error", "message": "MediaPlayer nie jest dostępny."}

        # Obraz
        async def handle_show_image(params: Dict[str, Any]) -> Dict[str, Any]:
            topic = params.get("topic", "default_image")
            duration = float(params.get("duration", 20.0))
            if self.media_player:
                self.media_player.show_image(topic, duration=duration)
                return {"status": "success", "message": f"Obraz '{topic}' wyświetlony."}
            return {"status": "error", "message": "MediaPlayer nie jest dostępny."}

        # Ukrycie mediów / przywrócenie ust
        async def handle_hide_media(params: Dict[str, Any]) -> Dict[str, Any]:
            if self.media_player:
                self.media_player.stop()
            if self.virtual_mouth:
                self.virtual_mouth.mouth_openness = 0.0
            return {"status": "success", "message": "Media ukryte, usta przywrócone."}

        # Kontrola zasilania / wyłączenie
        async def handle_system_control(params: Dict[str, Any]) -> Dict[str, Any]:
            action = params.get("action")
            if action == "stop_app":
                print("[Body] Polecenie stop_app — planowanie zamknięcia...", flush=True)
                asyncio.create_task(self._delayed_shutdown_trigger(delay=4.0, shutdown_os=False))
                return {"status": "success", "message": "Robot kończy działanie aplikacji."}
            elif action == "shutdown_os":
                print("[Body] Polecenie shutdown_os — planowanie wyłączenia systemu...", flush=True)
                asyncio.create_task(self._delayed_shutdown_trigger(delay=4.0, shutdown_os=True))
                return {"status": "success", "message": "Robot wyłącza system operacyjny."}
            return {"status": "error", "message": f"Nieznana akcja system_control: {action}"}

        # Status / ping
        async def handle_ping(params: Dict[str, Any]) -> Dict[str, Any]:
            return {
                "status": "ok",
                "eyes": bool(self.eyes and getattr(self.eyes, "running", False)),
                "mouth": bool(self.virtual_mouth and getattr(self.virtual_mouth, "running", False)),
                "neck": bool(self.neck and getattr(self.neck, "_running", False)),
            }

        self.ipc_server.register_handler("move_head", handle_move_head)
        self.ipc_server.register_handler("play_video", handle_play_video)
        self.ipc_server.register_handler("show_image", handle_show_image)
        self.ipc_server.register_handler("hide_media", handle_hide_media)
        self.ipc_server.register_handler("system_control", handle_system_control)
        self.ipc_server.register_handler("ping", handle_ping)

    def _trigger_shutdown_from_thread(self):
        if self._loop and not self._shutdown_event.is_set():
            self._loop.call_soon_threadsafe(self._shutdown_event.set)

    async def _delayed_shutdown_trigger(self, delay: float, shutdown_os: bool = False):
        await asyncio.sleep(delay)
        self._shutdown_os = shutdown_os
        self._shutdown_event.set()

    async def stop(self):
        """Bezpieczne zwalnianie zasobów sprzętowych."""
        if not self._running:
            return
        self._running = False
        print("\n[Body] Bezpieczne zatrzymywanie podzespołów Ciała...", flush=True)

        await self.ipc_server.stop()

        if self.media_player:
            try:
                self.media_player.stop()
            except Exception:
                pass

        if self.eyes:
            try:
                print("[Body] Wyłączanie ekranów oczu...", flush=True)
                self.eyes.stop()
            except Exception as e:
                print(f"[Body] Błąd wyłączania oczu: {e}", flush=True)

        if self.virtual_mouth:
            try:
                print("[Body] Zamykanie ekranu ust...", flush=True)
                self.virtual_mouth.stop()
            except Exception as e:
                print(f"[Body] Błąd wyłączania ust: {e}", flush=True)

        if self.neck:
            try:
                print("[Body] Centrowanie i wyłączanie serw szyi...", flush=True)
                self.neck.stop()
            except Exception as e:
                print(f"[Body] Błąd wyłączania szyi: {e}", flush=True)

        print("[Body] Wszystkie zasoby Ciała zostały zwolnione.", flush=True)

        if self._shutdown_os:
            print("[Body] Inicjowanie zamknięcia systemu operacyjnego (sudo shutdown now)...", flush=True)
            subprocess.Popen(['sudo', 'shutdown', 'now'])


def setup_stdin_listener(on_exit_callback):
    """Nasłuchuje klawiszy wyjścia w terminalu."""
    if not sys.stdin.isatty():
        return None

    import termios
    import tty

    fd = sys.stdin.fileno()
    try:
        old_settings = termios.tcgetattr(fd)
        old_blocking = os.get_blocking(fd)
    except Exception:
        return None

    tty.setcbreak(fd)
    os.set_blocking(fd, False)

    loop = asyncio.get_running_loop()

    def on_stdin_readable():
        try:
            data = os.read(fd, 1024)
            if not data:
                loop.remove_reader(fd)
                return
            if any(b in data for b in (b'\x18', b'\x03', b'x', b'X', b'\x1b', b'q', b'Q')):
                on_exit_callback()
        except Exception:
            pass

    loop.add_reader(fd, on_stdin_readable)

    def cleanup():
        try:
            loop.remove_reader(fd)
        except Exception:
            pass
        try:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
            os.set_blocking(fd, old_blocking)
        except Exception:
            pass

    return cleanup


async def run_body(enable_eyes=True, enable_mouth=True, enable_neck=True, enable_media=True):
    service = BodyService(
        enable_eyes=enable_eyes,
        enable_mouth=enable_mouth,
        enable_neck=enable_neck,
        enable_media=enable_media,
    )
    await service.start()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="RobotL - Body Service (Wyświetlacze, Serwa, Media)")
    parser.add_argument("--no-eyes", action="store_true", help="Wyłącz sterownik oczu SPI")
    parser.add_argument("--no-mouth", action="store_true", help="Wyłącz ekran ust Pygame")
    parser.add_argument("--no-neck", action="store_true", help="Wyłącz sterownik serw szyi")
    parser.add_argument("--no-media", action="store_true", help="Wyłącz odtwarzacz mediów mpv")
    args = parser.parse_args()

    try:
        asyncio.run(run_body(
            enable_eyes=not args.no_eyes,
            enable_mouth=not args.no_mouth,
            enable_neck=not args.no_neck,
            enable_media=not args.no_media,
        ))
    except (KeyboardInterrupt, asyncio.CancelledError, SystemExit):
        sys.exit(0)
