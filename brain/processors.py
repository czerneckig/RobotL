"""Procesory ramek audio i transkrypcji dla Brain."""

import audioop
import asyncio
from typing import Optional

from pipecat.frames.frames import (
    BotStoppedSpeakingFrame,
    EndFrame,
    Frame,
    InterruptionFrame,
    OutputAudioRawFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    UserStartedSpeakingFrame,
    VADUserStartedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from common.ipc import BodyClient


class VirtualLipSyncProcessor(FrameProcessor):
    """Oblicza głośność mowy robota i wysyła stopień otwarcia ust do Ciała (Body) przez IPC."""

    def __init__(self, body_client: BodyClient, max_volume: int = 1500, smoothing: float = 0.3):
        super().__init__()
        self.body_client = body_client
        self.max_volume = max_volume
        self.smoothing = smoothing
        self._current_openness = 0.0

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if isinstance(frame, (OutputAudioRawFrame, TTSAudioRawFrame)) and direction == FrameDirection.DOWNSTREAM:
            try:
                audio_bytes = frame.audio
                if audio_bytes and len(audio_bytes) >= 2:
                    if len(audio_bytes) % 2 != 0:
                        audio_bytes = audio_bytes[:len(audio_bytes) - 1]

                    rms_volume = audioop.rms(audio_bytes, 2)
                    target = min(rms_volume / self.max_volume, 1.0)
                    self._current_openness = (self._current_openness * self.smoothing) + (target * (1.0 - self.smoothing))

                    if self.body_client:
                        self.body_client.send_lip_sync(self._current_openness)
            except Exception:
                pass

        elif isinstance(frame, (InterruptionFrame, UserStartedSpeakingFrame, VADUserStartedSpeakingFrame, BotStoppedSpeakingFrame, EndFrame)):
            self._current_openness = 0.0
            if self.body_client:
                self.body_client.send_lip_sync(0.0)

        await self.push_frame(frame, direction)


class MediaCleanupProcessor(FrameProcessor):
    """Zatrzymuje wyświetlane multimedia w Ciele, gdy użytkownik zaczyna mówić."""

    def __init__(self, body_client: BodyClient):
        super().__init__()
        self.body_client = body_client

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        # Zatrzymaj media tylko gdy użytkownik rzeczywiście coś powiedział (nie na sam szum/echo)
        if isinstance(frame, TranscriptionFrame):
            text = getattr(frame, 'text', '').strip().strip('.')
            if text:
                print(f"[MediaCleanup] Użytkownik mówi: '{text}' — wysyłam rozkaz schowania mediów do Body", flush=True)
                if self.body_client:
                    asyncio.create_task(self.body_client.execute_command("hide_media"))
                    self.body_client.send_lip_sync(0.0)

        await self.push_frame(frame, direction)
