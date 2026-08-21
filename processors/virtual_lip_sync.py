import audioop
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.frames.frames import (
    OutputAudioRawFrame,
    InterruptionFrame,
    UserStartedSpeakingFrame,
    VADUserStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    EndFrame
)

class VirtualLipSyncProcessor(FrameProcessor):
    def __init__(self, virtual_mouth_instance, max_volume=1500, smoothing=0.3):
        super().__init__()
        self.mouth = virtual_mouth_instance
        self.max_volume = max_volume
        self.smoothing = smoothing
        self._current_openness = 0.0

    async def process_frame(self, frame, direction):
        # WAŻNE: Wywołanie super() obsługuje StartFrame, CancelFrame itp.
        await super().process_frame(frame, direction)

        # Reaguj tylko na OutputAudioRawFrame (TTS/Gemini audio) — nie na InputAudioRawFrame (mikrofon)
        if isinstance(frame, OutputAudioRawFrame) and direction == FrameDirection.DOWNSTREAM:
            try:
                audio_bytes = frame.audio
                if audio_bytes and len(audio_bytes) >= 2:
                    if len(audio_bytes) % 2 != 0:
                        audio_bytes = audio_bytes[:len(audio_bytes) - 1]
                    # Szybkie obliczanie RMS w C przez audioop (bez wolnych pętli w Pythonie)
                    rms_volume = audioop.rms(audio_bytes, 2)
                    target = min(rms_volume / self.max_volume, 1.0)
                    # Wygładzanie wykładnicze (brak skokowych ruchów ust)
                    self._current_openness = (self._current_openness * self.smoothing) + (target * (1.0 - self.smoothing))
                    if self.mouth:
                        self.mouth.mouth_openness = self._current_openness
            except Exception as e:
                print(f"[LipSync] Błąd przetwarzania audio: {e}")
        elif isinstance(frame, (InterruptionFrame, UserStartedSpeakingFrame, VADUserStartedSpeakingFrame, BotStoppedSpeakingFrame, EndFrame)):
            self._current_openness = 0.0
            if self.mouth:
                self.mouth.mouth_openness = 0.0

        await self.push_frame(frame, direction)