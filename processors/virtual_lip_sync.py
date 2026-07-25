import math
import struct
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.frames.frames import OutputAudioRawFrame

class VirtualLipSyncProcessor(FrameProcessor):
    def __init__(self, virtual_mouth_instance):
        super().__init__()
        self.mouth = virtual_mouth_instance
        self.max_volume = 3000

    async def process_frame(self, frame, direction):
        # WAŻNE: Wywołanie super() obsługuje StartFrame, CancelFrame itp.
        # Bez tego pipecat 1.6+ blokuje push_frame() bo _check_started() zwraca False.
        await super().process_frame(frame, direction)

        # Reaguj tylko na OutputAudioRawFrame (TTS/Gemini audio) — nie na InputAudioRawFrame (mikrofon)
        if isinstance(frame, OutputAudioRawFrame) and direction == FrameDirection.DOWNSTREAM:
            try:
                audio_bytes = frame.audio
                count = len(audio_bytes) // 2
                if count > 0:
                    shorts = struct.unpack(f"<{count}h", audio_bytes)
                    sum_squares = sum(s * s for s in shorts)
                    rms_volume = math.sqrt(sum_squares / count)
                    normalized = min(rms_volume / self.max_volume, 1.0)
                    # Aktualizacja zmiennej w module pygame na ekranie DSI
                    self.mouth.mouth_openness = normalized
            except Exception as e:
                print(f"[LipSync] Błąd przetwarzania audio: {e}")

        await self.push_frame(frame, direction)