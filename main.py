import asyncio
import os
import subprocess
import sys
import config

from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineTask
from pipecat.frames.frames import LLMMessagesUpdateFrame
from pipecat.services.deepgram.stt import DeepgramSTTService
from pipecat.services.elevenlabs.tts import ElevenLabsTTSService
from pipecat.services.google.llm import GoogleLLMService
from pipecat.transports.local.audio import LocalAudioTransport
from pipecat.audio.vad.silero import SileroVADAnalyzer

from ai.prompts import SYSTEM_PROMPT
from ai.tools import TOOLS
from media.media_player import MediaPlayer
from media.virtual_mouth import VirtualMouth
from media.eyes_controller import EyesController
from processors.virtual_lip_sync import VirtualLipSyncProcessor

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
        transport = LocalAudioTransport(vad_analyzer=SileroVADAnalyzer())
        stt = DeepgramSTTService(api_key=config.DEEPGRAM_API_KEY)
        
        # Używamy najszybszego modelu Turbo v2.5 od ElevenLabs
        tts = ElevenLabsTTSService(
            api_key=config.ELEVENLABS_API_KEY, 
            voice_id=config.VOICE_ID,
            model="eleven_turbo_v2_5"
        )
        
        # Mózg robota: Gemini 1.5 Flash dla minimalizacji opóźnień
        # W Pipecat 1.6.0 system_instruction i tools idą bezpośrednio do konstruktora
        llm = GoogleLLMService(
            api_key=config.GEMINI_API_KEY,
            model="gemini-1.5-flash",
            system_instruction=SYSTEM_PROMPT[0]["content"],
            tools=TOOLS,
        )
        
        # Rejestracja narzędzi (wideo, obraz, zasilanie)
        llm.register_function("play_video", create_video_handler(media_player))
        llm.register_function("show_image", create_image_handler(media_player))
        llm.register_function("system_control", create_system_control_handler())

        # 5. Synchronizacja
        lip_sync = VirtualLipSyncProcessor(virtual_mouth_instance=virtual_mouth)

        # 6. Połączenie Rurociągu (Pipeline)
        pipeline = Pipeline([
            transport.input(),
            stt,
            llm,
            tts,
            lip_sync,
            transport.output()
        ])

        task = PipelineTask(pipeline)

        @transport.event_handler("on_client_connected")
        async def on_client_connected(transport, client):
            print("Robot jest włączony i gotowy do nauki angielskiego!")
            # Wyzwól początkową odpowiedź LLM (system_instruction już skonfigurowany)
            await task.queue_frames([LLMMessagesUpdateFrame(messages=[], run_llm=True)])

        runner = PipelineRunner()
        await runner.run(task)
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
def create_video_handler(media_player_instance):
    async def handler(function_name, tool_call_id, args, llm, context, result_callback):
        topic = args.get("topic", "default_learning")
        media_player_instance.play_video(topic)
        await result_callback({"status": "success", "message": f"Video {topic} is playing."})
    return handler

def create_image_handler(media_player_instance):
    async def handler(function_name, tool_call_id, args, llm, context, result_callback):
        topic = args.get("topic", "default_image")
        media_player_instance.show_image(topic)
        await result_callback({"status": "success", "message": f"Image {topic} is shown."})
    return handler

def create_system_control_handler():
    async def handler(function_name, tool_call_id, args, llm, context, result_callback):
        action = args.get("action")
        if action == "stop_app":
            await result_callback({"status": "success", "message": "Robot is saying goodbye and stopping app now."})
            asyncio.create_task(delayed_exit(code=0, delay=4.0))
        elif action == "shutdown_os":
            await result_callback({"status": "success", "message": "Robot is saying goodbye and shutting down OS now."})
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
    except KeyboardInterrupt:
        print("[System] Przerwanie klawiaturą — zamykanie.")
        sys.exit(0)