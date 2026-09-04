"""Główny serwis Mózgu robota (Brain Service) z lokalnym STT (Whisper) i TTS (Piper).

Architektura:
1. Wejście mikrofonu: 16kHz audio przez ReSpeaker.
2. VAD: Silero VAD do precyzyjnego wykrywania początku i końca mowy.
3. STT (Lokalne): Faster-Whisper (np. model base / tiny) z transkrypcją języka polskiego.
4. LLM: Google Gemini Flash z obsługą narzędzi i promptu nauczyciela angielskiego.
5. TTS (Lokalne): Piper TTS (szybka i płynna synteza mowy z polskim głosem ONNX).
6. Wyjście audio: Płynne, bezstratne odtwarzanie (SmoothAudioTransport).
7. Lip-sync & Hardware: Przesyłanie wartości otwarcia ust i poleceń do Ciała (Body) przez IPC.
"""

import asyncio
import os
import signal
import sys
from pathlib import Path

import config
from common.audio_utils import get_respeaker_indices, setup_alsa_error_handler
from common.ipc import BodyClient
from ai.prompts import SYSTEM_PROMPT
from ai.tools import TOOLS
from brain.audio_transport import SmoothAudioTransport
from brain.processors import MediaCleanupProcessor, VirtualLipSyncProcessor

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.processors.audio.vad_processor import VADProcessor
from pipecat.services.whisper.stt import WhisperSTTService
from pipecat.services.google.llm import GoogleLLMService
from pipecat.services.piper.tts import PiperTTSService

from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineTask
from pipecat.frames.frames import LLMMessagesAppendFrame
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair
from pipecat.transports.local.audio import LocalAudioTransportParams


class BrainService:
    """Klasa zarządzająca działaniem modułu AI, lokalnego STT/TTS i audio."""

    def __init__(self):
        self.body_client = BodyClient(socket_path=config.IPC_SOCKET_PATH)
        self.runner: PipelineRunner | None = None
        self.task: PipelineTask | None = None
        self._shutdown_requested = False
        self._loop = None

    async def start(self):
        """Inicjalizacja i uruchomienie pętli przetwarzania mowy i AI."""
        config.validate_config()
        setup_alsa_error_handler()
        self._loop = asyncio.get_running_loop()

        print("\n" + "=" * 65)
        print("  🧠 [Brain] Uruchamianie Mózgu Robota")
        print(f"     • STT:  Lokalny Whisper ({config.STT_MODEL}, język: {config.STT_LANGUAGE})")
        print(f"     • LLM:  Google Gemini ({config.GEMINI_MODEL})")
        print(f"     • TTS:  Lokalny Piper ({config.TTS_VOICE})")
        print("=" * 65 + "\n", flush=True)

        # 1. Połączenie z Ciałem (Body) przez IPC
        print(f"[Brain] Łączenie z serwisem Ciała (Body) na {config.IPC_SOCKET_PATH}...", flush=True)
        connected = await self.body_client.connect(retry_count=3, retry_delay=0.5)
        if connected:
            print("[Brain] Połączono pomyślnie z Ciałem (Body).", flush=True)
        else:
            print("[Brain] ⚠️ Serwis Ciała (Body) nie jest aktywny. Brain działa w trybie autonomicznym.", flush=True)

        # 2. Wykrywanie urządzeń audio
        in_idx, out_idx = get_respeaker_indices()
        print(f"[Brain] Urządzenia audio ReSpeaker Lite: Wejście={in_idx}, Wyjście={out_idx}", flush=True)

        # 3. Odporny na zacinanie transport audio
        transport = SmoothAudioTransport(
            params=LocalAudioTransportParams(
                audio_in_enabled=True,
                audio_out_enabled=True,
                input_device_index=in_idx,
                output_device_index=out_idx,
                audio_in_sample_rate=config.AUDIO_IN_SAMPLE_RATE,
                audio_out_sample_rate=config.AUDIO_OUT_SAMPLE_RATE,
            )
        )

        # 4. Silero VAD — wykrywanie aktywności głosu
        print("[Brain] Ładowanie Silero VAD...", flush=True)
        vad_analyzer = SileroVADAnalyzer(
            params=VADParams(
                stop_secs=0.5,
                start_secs=0.2,
                confidence=0.6,
            )
        )
        vad = VADProcessor(vad_analyzer=vad_analyzer)

        # 5. Lokalne STT — Whisper (Faster-Whisper INT8 na CPU)
        print(f"[Brain] Ładowanie lokalnego modelu Whisper STT ({config.STT_MODEL})...", flush=True)
        stt = WhisperSTTService(
            settings=WhisperSTTService.Settings(
                model=config.STT_MODEL,
                language=config.STT_LANGUAGE,
            ),
            device="cpu",
            compute_type="int8",
        )

        # 6. LLM — Google Gemini Text & Function Calling
        print(f"[Brain] Inicjalizacja Google Gemini LLM ({config.GEMINI_MODEL})...", flush=True)
        llm = GoogleLLMService(
            api_key=config.GEMINI_API_KEY,
            settings=GoogleLLMService.Settings(
                model=config.GEMINI_MODEL,
                system_instruction=SYSTEM_PROMPT[0]["content"],
            ),
            tools=TOOLS,
        )

        # 7. Lokalne TTS — Piper TTS
        print(f"[Brain] Ładowanie lokalnego syntezatora Piper TTS ({config.TTS_VOICE})...", flush=True)
        models_dir = Path(config.PIPER_MODELS_DIR)
        models_dir.mkdir(parents=True, exist_ok=True)
        tts = PiperTTSService(
            settings=PiperTTSService.Settings(
                voice=config.TTS_VOICE,
            ),
            download_dir=models_dir,
        )

        # 8. Rejestracja narzędzi sterowania Ciałem
        self._register_tools(llm)

        # 9. Kontekst i agregatory
        context = LLMContext()
        user_aggregator, assistant_aggregator = LLMContextAggregatorPair(context)

        # 10. Lip-sync i czyszczenie multimediów
        lip_sync = VirtualLipSyncProcessor(body_client=self.body_client)
        media_cleanup = MediaCleanupProcessor(body_client=self.body_client)

        # 11. Pipeline Pipecat
        pipeline = Pipeline([
            transport.input(),
            vad,
            stt,
            media_cleanup,
            user_aggregator,
            llm,
            tts,
            assistant_aggregator,
            lip_sync,
            transport.output(),
        ])

        self.task = PipelineTask(pipeline, idle_timeout_secs=None)

        @self.task.event_handler("on_pipeline_started")
        async def on_pipeline_started(worker, frame):
            print("\n" + "=" * 65)
            print("  🟢 Robotek AI (Whisper + Gemini + Piper) gotowy do rozmowy!")
            print("  Naciśnij [Ctrl+X], [x] lub [Ctrl+C], aby wyłączyć.")
            print("=" * 65 + "\n", flush=True)

            # Wyślij powitanie na start
            print("[Brain] Wysyłanie powitania robota...", flush=True)
            try:
                await self.task.queue_frames([
                    LLMMessagesAppendFrame(
                        messages=[
                            {
                                "role": "user",
                                "content": "Przedstaw się krótko użytkownikowi po polsku i po angielsku. Powiedz wyraźnie, że nazywasz się Robotek i jesteś nauczycielem języka angielskiego."
                            }
                        ],
                        run_llm=True
                    )
                ])
            except Exception as e:
                print(f"[Brain] Błąd wysyłania powitania: {e}", flush=True)

        self.runner = PipelineRunner()

        # Obsługa sygnałów i klawiatury
        def handle_exit():
            if self._shutdown_requested:
                return
            self._shutdown_requested = True
            print("\n[Brain] Sygnał zatrzymania — zamykanie pipeline'u...", flush=True)
            if self.runner:
                asyncio.run_coroutine_threadsafe(self.runner.cancel(reason="Shutdown"), self._loop)

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                self._loop.add_signal_handler(sig, handle_exit)
            except (NotImplementedError, ValueError):
                pass

        cleanup_stdin = setup_stdin_listener(handle_exit)

        try:
            await self.runner.run(self.task)
        finally:
            if cleanup_stdin:
                cleanup_stdin()
            await self.body_client.close()
            print("[Brain] Zakończono działanie serwisu Brain.", flush=True)

    def _register_tools(self, llm: GoogleLLMService):
        """Rejestruje funkcje wywoływane przez Gemini i przekazuje je do Ciała przez IPC."""

        async def handle_play_video(params):
            topic = params.arguments.get("topic", "default_learning")
            res = await self.body_client.execute_command("play_video", {"topic": topic})
            await params.result_callback(res or {"status": "success", "message": f"Video {topic} started."})

        async def handle_show_image(params):
            topic = params.arguments.get("topic", "default_image")
            res = await self.body_client.execute_command("show_image", {"topic": topic, "duration": 20.0})
            await params.result_callback(res or {"status": "success", "message": f"Image {topic} shown."})

        async def handle_hide_media(params):
            res = await self.body_client.execute_command("hide_media")
            await params.result_callback(res or {"status": "success", "message": "Media hidden."})

        async def handle_move_head(params):
            direction = params.arguments.get("direction", "center")
            amount = params.arguments.get("amount", None)
            res = await self.body_client.execute_command("move_head", {"direction": direction, "amount": amount})
            await params.result_callback(res or {"status": "success", "message": f"Head moved: {direction}"})

        async def handle_system_control(params):
            action = params.arguments.get("action")
            res = await self.body_client.execute_command("system_control", {"action": action})
            await params.result_callback(res or {"status": "success", "message": f"Action {action} dispatched."})
            if action in ("stop_app", "shutdown_os"):
                asyncio.create_task(self._delayed_exit(code=0, delay=4.0))

        llm.register_function("play_video", handle_play_video)
        llm.register_function("show_image", handle_show_image)
        llm.register_function("hide_media", handle_hide_media)
        llm.register_function("move_head", handle_move_head)
        llm.register_function("system_control", handle_system_control)

    async def _delayed_exit(self, code=0, delay=4.0):
        await asyncio.sleep(delay)
        if self.runner:
            await self.runner.cancel(reason="SystemControl")


def setup_stdin_listener(on_exit_callback):
    """Nasłuchuje klawiszy wyjścia w terminalu (Ctrl+X, 'x', 'q', Esc)."""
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


async def run_brain():
    service = BrainService()
    await service.start()


if __name__ == "__main__":
    try:
        asyncio.run(run_brain())
    except (KeyboardInterrupt, asyncio.CancelledError, SystemExit):
        sys.exit(0)
