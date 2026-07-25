import asyncio
import os
import subprocess
import sys
import config

from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineTask
from pipecat.frames.frames import LLMMessagesUpdateFrame
from pipecat.services.google.gemini_live.llm import GeminiLiveLLMService, GeminiModalities
from pipecat.transports.local.audio import LocalAudioTransport, LocalAudioTransportParams
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.frames.frames import LLMContextFrame

from pipecat.processors.frame_processor import FrameProcessor
from pipecat.frames.frames import (
    TranscriptionFrame,
    InterruptionFrame,
    UserStartedSpeakingFrame,
    VADUserStartedSpeakingFrame
)

from ai.prompts import SYSTEM_PROMPT
from ai.tools import TOOLS
from media.media_player import MediaPlayer
from media.virtual_mouth import VirtualMouth
from media.eyes_controller import EyesController
from processors.virtual_lip_sync import VirtualLipSyncProcessor

class MediaCleanupProcessor(FrameProcessor):
    def __init__(self, media_player_instance):
        super().__init__()
        self.media_player = media_player_instance

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, (TranscriptionFrame, InterruptionFrame, UserStartedSpeakingFrame, VADUserStartedSpeakingFrame)):
            self.media_player.stop()
        await self.push_frame(frame, direction)

async def main():
    # Walidacja kluczy API przy starcie
    config.validate_config()

    # 1. Start sprzętowy - Oczy (SPI 0 & SPI 1)
    eyes = EyesController()
    eyes.start()

    # 2. Start sprzętowy - Usta (DSI)
    virtual_mouth = VirtualMouth()
    virtual_mouth.start()

    # 3. Odtwarzacz Wideo (przyjmuje wideo Youtube na ekran DSI przykrywając usta)
    media_player = MediaPlayer()

    try:
        # 4. Usługi Pipecat AI
        transport = LocalAudioTransport(
            params=LocalAudioTransportParams(
                audio_in_enabled=True,
                audio_out_enabled=True,
            )
        )
        
        # Gemini Live w trybie AUDIO: obsługuje audio wejściowe (STT), LLM i syntezę audio (TTS)
        llm = GeminiLiveLLMService(
            api_key=config.GEMINI_API_KEY,
            voice_id=config.VOICE_ID,
            system_instruction=SYSTEM_PROMPT[0]["content"],
            tools=TOOLS,
        )
        llm.set_model_modalities(GeminiModalities.AUDIO)
        
        # Rejestracja narzędzi (wideo, obraz, schowaj media, zasilanie)
        llm.register_function("play_video", create_video_handler(media_player))
        llm.register_function("show_image", create_image_handler(media_player))
        llm.register_function("hide_media", create_hide_media_handler(media_player))
        llm.register_function("system_control", create_system_control_handler())

        # 5. Synchronizacja i automatyczne usuwanie multimediów przy mowie użytkownika
        lip_sync = VirtualLipSyncProcessor(virtual_mouth_instance=virtual_mouth)
        media_cleanup = MediaCleanupProcessor(media_player_instance=media_player)

        # 6. Połączenie Rurociągu (Pipeline)
        # Gemini Live odbiera audio z transportu i bezpośrednio generuje audio,
        # które idzie do lip-sync oraz transportu wyjściowego
        pipeline = Pipeline([
            transport.input(),
            media_cleanup,
            llm,
            lip_sync,
            transport.output()
        ])

        task = PipelineTask(pipeline)

        # 7. Po starcie pipeline'u — wyślij kontekst powodujący przedstawienie się robota
        # WAŻNE: Musi być w event_handler, bo queue_frames przed runner.run()
        # trafia w próżnię — pipeline jeszcze nie przetwarza frame'ów.
        @task.event_handler("on_pipeline_started")
        async def on_pipeline_started(worker, frame):
            print("Robot jest włączony i gotowy do nauki angielskiego! (Naciśnij Ctrl+X, aby zakończyć)")
            context = LLMContext([
                {"role": "user", "content": "Please introduce yourself to the user. State clearly that your name is Robotek."}
            ])
            await task.queue_frames([LLMContextFrame(context=context)])

        runner = PipelineRunner()

        loop = asyncio.get_running_loop()
        triggered = False

        def handle_ctrl_x():
            """Obsługa Ctrl+X — anuluj runner (i cały pipeline)."""
            nonlocal triggered
            if triggered:
                return
            triggered = True
            print("\n[System] Naciśnięto Ctrl+X — wyłączanie aplikacji...")
            asyncio.run_coroutine_threadsafe(runner.cancel(reason="Ctrl+X"), loop)

        virtual_mouth.on_ctrl_x = lambda: loop.call_soon_threadsafe(handle_ctrl_x)
        cleanup_ctrl_x = setup_ctrl_x_listener(handle_ctrl_x)
        try:
            await runner.run(task)
        finally:
            if cleanup_ctrl_x:
                cleanup_ctrl_x()
    finally:
        # Bezpieczne zatrzymanie wątków i procesów
        print("[System] Zamykanie zasobów robota...")
        if hasattr(eyes, 'stop'):
            eyes.stop()
        if hasattr(virtual_mouth, 'stop'):
            virtual_mouth.stop()
        if hasattr(media_player, '_stop_current'):
            media_player._stop_current()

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
            if b'\x18' in data or b'\x03' in data:  # Ctrl+X (\x18) lub Ctrl+C (\x03)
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