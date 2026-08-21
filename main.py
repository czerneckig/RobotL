import asyncio
import os
import subprocess
import sys


# Automatyczne wykrywanie środowiska graficznego (X11 vs framebuffer)
if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
    # Ubuntu Server / brak X11 — Pygame musi używać KMSDRM (framebuffer DRM)
    os.environ.setdefault("SDL_VIDEODRIVER", "kmsdrm")
else:
    os.environ.setdefault("DISPLAY", ":0")

import ctypes
# Trwała globalna referencja do handlera błędów ALSA zapobiega usunięciu obiektu
# przez Garbage Collector, co powodowało Segmentation Fault (SIGSEGV) przy kolejnych inicjalizacjach PyAudio.
try:
    _ALSA_ERROR_HANDLER_FUNC = ctypes.CFUNCTYPE(None, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p)
    def _py_alsa_error_handler(filename, line, function, err, fmt):
        pass
    _c_alsa_error_handler = _ALSA_ERROR_HANDLER_FUNC(_py_alsa_error_handler)
    _asound = ctypes.cdll.LoadLibrary("libasound.so.2")
    _asound.snd_lib_error_set_handler(_c_alsa_error_handler)
except Exception:
    pass

import config

from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineTask
from pipecat.frames.frames import LLMMessagesAppendFrame, LLMMessagesUpdateFrame
from pipecat.services.google.gemini_live.llm import GeminiLiveLLMService, GeminiModalities
from pipecat.transports.local.audio import LocalAudioTransport, LocalAudioTransportParams
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair
from pipecat.frames.frames import LLMContextFrame

from pipecat.processors.frame_processor import FrameProcessor
from pipecat.frames.frames import (
    TranscriptionFrame,
    InterruptionFrame,
    UserStartedSpeakingFrame,
    VADUserStartedSpeakingFrame
)


class ReconnectAwareLLM(GeminiLiveLLMService):
    """Subklasa GeminiLiveLLMService wykrywająca reconnekty.
    
    Po ponownym połączeniu z Gemini Live wysyła prompt, który sprawia,
    że robot przeprasza użytkownika za chwilowe zerwanie połączenia.
    """

    def __init__(self, *args, on_reconnect_callback=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._initial_connection_done = False
        self._on_reconnect_callback = on_reconnect_callback

    async def _handle_session_ready(self, session):
        """Nadpisanie — po reconnekcie wyślij prompt przepraszający."""
        await super()._handle_session_ready(session)

        if not self._initial_connection_done:
            # Pierwsze połączenie — zapamiętaj i nie reaguj
            self._initial_connection_done = True
        else:
            # Reconnekt — zaplanuj powiadomienie z opóźnieniem, żeby sesja się ustabilizowała
            # WAŻNE: Nie wywołujemy callbacku synchronicznie, bo sesja nie jest jeszcze
            # w pełni gotowa i wysłanie promptu mogłoby spowodować kolejny 1011.
            print("[System] Wykryto reconnekt sesji Gemini Live — czekam na stabilizację...", flush=True)
            if self._on_reconnect_callback:
                asyncio.get_event_loop().create_task(self._delayed_reconnect_notify())

    async def _delayed_reconnect_notify(self):
        """Poczekaj na stabilizację sesji, potem wyślij powiadomienie."""
        await asyncio.sleep(3.0)  # Daj Gemini czas na ustabilizowanie sesji
        # Sprawdź czy sesja nadal jest aktywna (nie zerwała się ponownie)
        if getattr(self, "_session", None) and self._on_reconnect_callback:
            print("[System] Sesja ustabilizowana — wysyłanie powiadomienia o reconnekcie...", flush=True)
            try:
                await self._on_reconnect_callback()
            except Exception as e:
                print(f"[System] Błąd wysyłania powiadomienia o reconnekcie: {e}", flush=True)

from ai.prompts import SYSTEM_PROMPT
from ai.tools import TOOLS
from media.media_player import MediaPlayer
from media.virtual_mouth import VirtualMouth
from media.eyes_controller import EyesController
from media.neck_controller import NeckController
from processors.virtual_lip_sync import VirtualLipSyncProcessor

class MediaCleanupProcessor(FrameProcessor):
    """Zatrzymuje multimedia, gdy użytkownik zaczyna mówić.
    
    WAŻNE: Reagujemy TYLKO na TranscriptionFrame z niepustą treścią,
    ignorując InterruptionFrame — bo Gemini VAD generuje przerwania
    również na echo/szum, co natychmiast ubijało dopiero co wyświetlone
    obrazki i filmy zanim użytkownik zdążył je zobaczyć.
    """
    def __init__(self, media_player_instance, virtual_mouth_instance=None):
        super().__init__()
        self.media_player = media_player_instance
        self.virtual_mouth = virtual_mouth_instance

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        # Zatrzymaj media TYLKO gdy użytkownik rzeczywiście coś powiedział
        # (nie na InterruptionFrame, który jest wyzwalany przez VAD na echo/szum)
        if isinstance(frame, TranscriptionFrame):
            text = getattr(frame, 'text', '').strip().strip('.')
            if text:  # Ignoruj puste transkrypcje i same kropki (szum)
                print(f"[MediaCleanup] Użytkownik mówi: '{text}' — zatrzymuję media", flush=True)
                self.media_player.stop()
                if self.virtual_mouth:
                    self.virtual_mouth.mouth_openness = 0.0
        await self.push_frame(frame, direction)

def get_respeaker_indices():
    try:
        import pyaudio
        p = pyaudio.PyAudio()
        in_idx, out_idx = None, None

        # 1. Szukamy urządzeń ALSA/PulseAudio wygenerowanych przez PipeWire/PulseAudio dla ReSpeaker
        for i in range(p.get_device_count()):
            try:
                info = p.get_device_info_by_index(i)
                name = info.get("name", "")
                if "respeaker" in name.lower() or "seeed" in name.lower():
                    if "alsa_input" in name and info.get("maxInputChannels", 0) > 0 and in_idx is None:
                        in_idx = i
                    elif "alsa_output" in name and info.get("maxOutputChannels", 0) > 0 and out_idx is None:
                        out_idx = i
            except Exception:
                pass

        # 2. Szukamy urządzeń bez "hw:" (unikanie bezpośredniego blokowania ALSA przez hw:1,0)
        if in_idx is None or out_idx is None:
            for i in range(p.get_device_count()):
                try:
                    info = p.get_device_info_by_index(i)
                    name = info.get("name", "")
                    if ("respeaker" in name.lower() or "seeed" in name.lower()) and not name.startswith("hw:") and "hw:" not in name:
                        if info.get("maxInputChannels", 0) > 0 and in_idx is None:
                            in_idx = i
                        if info.get("maxOutputChannels", 0) > 0 and out_idx is None:
                            out_idx = i
                except Exception:
                    pass

        # 3. Fallback na dowolne urządzenie ReSpeaker
        if in_idx is None or out_idx is None:
            for i in range(p.get_device_count()):
                try:
                    info = p.get_device_info_by_index(i)
                    name = info.get("name", "")
                    if "respeaker" in name.lower() or "seeed" in name.lower():
                        if info.get("maxInputChannels", 0) > 0 and in_idx is None:
                            in_idx = i
                        if info.get("maxOutputChannels", 0) > 0 and out_idx is None:
                            out_idx = i
                except Exception:
                    pass

        # 4. Fallback na pulse / default
        if in_idx is None:
            for i in range(p.get_device_count()):
                try:
                    info = p.get_device_info_by_index(i)
                    if info.get("name") in ("pulse", "default") and info.get("maxInputChannels", 0) > 0:
                        in_idx = i
                        break
                except Exception:
                    pass

        if out_idx is None:
            for i in range(p.get_device_count()):
                try:
                    info = p.get_device_info_by_index(i)
                    if info.get("name") in ("pulse", "default") and info.get("maxOutputChannels", 0) > 0:
                        out_idx = i
                        break
                except Exception:
                    pass

        p.terminate()
        return in_idx, out_idx
    except Exception as e:
        print(f"[System] Błąd szukania ReSpeaker: {e}")
        return None, None

async def main():
    # Walidacja kluczy API przy starcie
    config.validate_config()

    # 1. Start sprzętowy - Oczy (SPI 0 & SPI 1)
    eyes = EyesController()
    eyes.start()

    # 2. Start sprzętowy - Usta (DSI)
    virtual_mouth = VirtualMouth()
    virtual_mouth.start()

    # 3. Start sprzętowy - Szyja (2x MG 996R na Grove 16-Ch PWM Driver / PCA9685)
    neck = NeckController()
    neck.start()

    # 4. Odtwarzacz Wideo/Obrazów (zsynchronizowany z ekranem ust DSI)
    media_player = MediaPlayer(virtual_mouth_instance=virtual_mouth)

    try:
        # Wykrywanie urządzeń ReSpeaker Lite
        in_idx, out_idx = get_respeaker_indices()
        print(f"[System] Urządzenia audio ReSpeaker Lite: Wejście (mikrofon) index={in_idx}, Wyjście (głośnik) index={out_idx}")

        # 4. Usługi Pipecat AI - Urządzenie audio ReSpeaker Lite
        # audio_out_10ms_chunks=10 (100ms bufor) zapobiega zacinaniu się mowy robota (eliminacja underruns/jitter)
        transport = LocalAudioTransport(
            params=LocalAudioTransportParams(
                audio_in_enabled=True,
                audio_out_enabled=True,
                audio_out_10ms_chunks=10,
                input_device_index=in_idx,
                output_device_index=out_idx,
            )
        )
        
        # Gemini Live w trybie AUDIO (model gemini-2.5-flash-native-audio-preview-12-2025):
        # bezpośrednia dwukierunkowa synteza audio (STT -> LLM -> TTS)
        # WAŻNE: Używamy bezpośrednich parametrów (nie Settings()) — pipecat 1.7
        # sam tworzy Settings z domyślnym modelem audio i trybem AUDIO.
        # ReconnectAwareLLM rozszerza GeminiLiveLLMService o wykrywanie reconnektów
        # i komunikowanie tego użytkownikowi głosowo.

        # Callback wywoływany po reconnekcie — robot poinformuje użytkownika głosowo
        async def on_reconnect():
            """Po reconnekcie wyślij prompt, żeby robot przeprosił za przerwę."""
            # task jest zdefiniowany poniżej, ale callback jest wywoływany dopiero w trakcie
            # działania pipeline'u, kiedy task już istnieje
            try:
                await task.queue_frames([
                    LLMMessagesAppendFrame(
                        messages=[
                            {
                                "role": "user",
                                "content": "Przeproś użytkownika krótko po polsku i po angielsku — powiedz, że miałeś chwilowy problem z połączeniem, ale już jesteś z powrotem i słuchasz. Bądź wesoły i uspokajający."
                            }
                        ],
                        run_llm=True
                    )
                ])
            except Exception as e:
                print(f"[System] Błąd wysyłania powiadomienia o reconnekcie: {e}", flush=True)

        llm = ReconnectAwareLLM(
            api_key=config.GEMINI_API_KEY,
            voice_id=config.VOICE_ID,
            system_instruction=SYSTEM_PROMPT[0]["content"],
            tools=TOOLS,
            on_reconnect_callback=on_reconnect,
        )
        
        # Rejestracja narzędzi (wideo, obraz, schowaj media, zasilanie)
        llm.register_function("play_video", create_video_handler(media_player))
        llm.register_function("show_image", create_image_handler(media_player))
        llm.register_function("hide_media", create_hide_media_handler(media_player))
        llm.register_function("system_control", create_system_control_handler())
        llm.register_function("move_head", create_move_head_handler(neck))

        # 5. Kontekst konwersacji i agregatory
        context = LLMContext()
        user_aggregator, assistant_aggregator = LLMContextAggregatorPair(context)

        # 6. Synchronizacja i automatyczne usuwanie multimediów przy mowie użytkownika
        lip_sync = VirtualLipSyncProcessor(virtual_mouth_instance=virtual_mouth)
        media_cleanup = MediaCleanupProcessor(media_player_instance=media_player, virtual_mouth_instance=virtual_mouth)

        # 7. Połączenie Rurociągu (Pipeline)
        pipeline = Pipeline([
            transport.input(),
            media_cleanup,
            user_aggregator,
            llm,
            assistant_aggregator,
            lip_sync,
            transport.output()
        ])

        # WAŻNE: idle_timeout_secs=None wyłącza timeout — robot czeka w nieskończoność.
        # Wartość 0 powodowała natychmiastowe zamknięcie pipeline'u!
        task = PipelineTask(pipeline, idle_timeout_secs=None)

        # 7. Po starcie pipeline'u — przedstawienie się robota
        @task.event_handler("on_pipeline_started")
        async def on_pipeline_started(worker, frame):
            print("\n" + "="*60)
            print("  Robotek jest włączony i gotowy do rozmowy!")
            print("  Naciśnij [Ctrl+X] lub [x] lub [Ctrl+C], aby wyłączyć robota.")
            print("="*60 + "\n", flush=True)

            # Poczekaj na nawiązanie połączenia z usługą Gemini Live (maks. 15 s)
            for _ in range(150):
                if getattr(llm, "_session", None):
                    break
                await asyncio.sleep(0.1)

            if getattr(llm, "_session", None):
                # Dodatkowe opóźnienie — daj sesji Gemini Live czas na stabilizację,
                # żeby uniknąć błędu 1011 przy natychmiastowym wysyłaniu promptu.
                print("[System] Sesja wykryta, czekam na stabilizację (3s)...", flush=True)
                await asyncio.sleep(3.0)
                print("[System] Sesja ustabilizowana, wysyłanie przedstawienia robota...", flush=True)
                try:
                    await task.queue_frames([
                        LLMMessagesAppendFrame(
                            messages=[
                                {
                                    "role": "user",
                                    "content": "Przedstaw się użytkownikowi po polsku i po angielsku. Powiedz wyraźnie, że nazywasz się Robotek i jesteś nauczycielem języka angielskiego."
                                }
                            ],
                            run_llm=True
                        )
                    ])
                except Exception as e:
                    print(f"[System] Błąd wysyłania przedstawienia robota: {e}", flush=True)
            else:
                print("[System] Ostrzeżenie: Sesja Gemini Live nie zgłosiła gotowości w ciągu 15 sekund.", flush=True)

        runner = PipelineRunner()

        loop = asyncio.get_running_loop()
        triggered = False
        shutdown_requested = False

        def handle_ctrl_x():
            """Obsługa Ctrl+X — wyłączenie aplikacji i opcjonalne zamknięcie robota."""
            nonlocal triggered, shutdown_requested
            if triggered:
                return
            triggered = True
            print("\n[System] Naciśnięto klawisz wyłączenia (Ctrl+X / x) — zamykanie robota...", flush=True)
            asyncio.run_coroutine_threadsafe(runner.cancel(reason="Ctrl+X"), loop)

        # Signal handlers (SIGINT / SIGTERM)
        import signal
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, handle_ctrl_x)
            except NotImplementedError:
                pass

        virtual_mouth.on_ctrl_x = lambda: loop.call_soon_threadsafe(handle_ctrl_x)
        cleanup_ctrl_x = setup_ctrl_x_listener(handle_ctrl_x)
        try:
            await runner.run(task)
        finally:
            if cleanup_ctrl_x:
                cleanup_ctrl_x()
    finally:
        # Bezpieczne zatrzymanie wątków i procesów (wyłączenie ekranów/podświetlenia)
        print("[System] Zamykanie zasobów robota...")
        if hasattr(eyes, 'stop'):
            eyes.stop()
        if hasattr(virtual_mouth, 'stop'):
            virtual_mouth.stop()
        if hasattr(neck, 'stop'):
            neck.stop()
        if hasattr(media_player, 'stop'):
            media_player.stop()
        if shutdown_requested:
            print("[System] Inicjowanie zamknięcia systemu operacyjnego (sudo shutdown now)...")
            subprocess.Popen(['sudo', 'shutdown', 'now'])

# Funkcje pomocnicze
def setup_ctrl_x_listener(on_ctrl_x):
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

    def on_stdin_readable():
        try:
            data = os.read(fd, 1024)
            if not data:
                loop.remove_reader(fd)
                return
            # Obsługa Ctrl+X (\x18), Ctrl+C (\x03), 'x', 'X', Esc (\x1b), 'q', 'Q'
            if any(b in data for b in (b'\x18', b'\x03', b'x', b'X', b'\x1b', b'q', b'Q')):
                on_ctrl_x()
        except Exception:
            pass

    loop = asyncio.get_running_loop()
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

def create_video_handler(media_player_instance):
    async def handler(params):
        topic = params.arguments.get("topic", "default_learning")
        media_player_instance.play_video(topic)
        await params.result_callback({"status": "success", "message": f"Video {topic} is playing."})
    return handler

def create_image_handler(media_player_instance):
    async def handler(params):
        topic = params.arguments.get("topic", "default_image")
        media_player_instance.show_image(topic)
        await params.result_callback({"status": "success", "message": f"Image {topic} is shown."})
    return handler

def create_hide_media_handler(media_player_instance):
    async def handler(params):
        media_player_instance.stop()
        await params.result_callback({"status": "success", "message": "Media closed, mouth is back on screen."})
    return handler

def create_system_control_handler():
    async def handler(params):
        action = params.arguments.get("action")
        if action == "stop_app":
            await params.result_callback({"status": "success", "message": "Robot is saying goodbye and stopping app now."})
            asyncio.create_task(delayed_exit(code=0, delay=4.0))
        elif action == "shutdown_os":
            await params.result_callback({"status": "success", "message": "Robot is saying goodbye and shutting down OS now."})
            asyncio.create_task(delayed_shutdown(delay=4.0))
    return handler

def create_move_head_handler(neck_controller_instance):
    async def handler(params):
        direction = params.arguments.get("direction", "center")
        amount = params.arguments.get("amount", None)

        # Obsługa gestów (kiwnięcie / kręcenie)
        if direction == "nod":
            result = neck_controller_instance.nod()
        elif direction == "shake":
            result = neck_controller_instance.shake()
        else:
            result = neck_controller_instance.move_head(direction, amount)

        await params.result_callback(result)
    return handler

async def delayed_exit(code=0, delay=4.0):
    await asyncio.sleep(delay)
    raise SystemExit(code)

async def delayed_shutdown(delay=4.0):
    await asyncio.sleep(delay)
    # Popen zamiast run — nie blokuje jeśli sudo poprosi o hasło
    subprocess.Popen(['sudo', 'shutdown', 'now'])

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, asyncio.CancelledError, SystemExit):
        print("[System] Zamykanie aplikacji...")
        sys.exit(0)