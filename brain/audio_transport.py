"""Płynny i odporny na zacinanie transport audio (SmoothAudioTransport) dla Pipecat.

Eliminuje zacinanie się mowy robota (ALSA buffer underrun / jitter) poprzez:
1. Dedykowany wątek buforowania i odtwarzania PyAudio (Jitter Buffer).
2. Początkowe pre-buforowanie (60-80 ms), aby wahania pakietów z WebSocket nie powodowały dziur w dźwięku.
3. Natychmiastowe czyszczenie bufora przy przerwaniu mowy przez użytkownika (barge-in / InterruptionFrame).
4. Optymalną konfigurację bufora sprzętowego (frames_per_buffer).
"""

import asyncio
import queue
import threading
import time
from typing import Optional

from loguru import logger
import pyaudio

from pipecat.frames.frames import (
    CancelFrame,
    EndFrame,
    Frame,
    InterruptionFrame,
    OutputAudioRawFrame,
    StartFrame,
    TTSAudioRawFrame,
    TTSStoppedFrame,
    UserStartedSpeakingFrame,
    VADUserStartedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.transports.base_output import BaseOutputTransport
from pipecat.transports.base_transport import BaseTransport
from pipecat.transports.local.audio import (
    LocalAudioInputTransport,
    LocalAudioTransportParams,
)
import config


class SmoothAudioOutputTransport(BaseOutputTransport):
    """Odporny na zacinanie transport wyjścia audio."""

    def __init__(self, py_audio: pyaudio.PyAudio, params: LocalAudioTransportParams):
        super().__init__(params)
        self._py_audio = py_audio
        self._params = params
        self._out_stream: Optional[pyaudio.Stream] = None
        self._sample_rate = config.AUDIO_OUT_SAMPLE_RATE

        # Bufor kolejki odtwarzania (audio queue)
        self._audio_queue: queue.Queue = queue.Queue(maxsize=200)
        self._running = False
        self._play_thread: Optional[threading.Thread] = None

        # Parametry buforowania jitter
        self._prebuffer_bytes = int(self._sample_rate * 2 * (config.AUDIO_JITTER_PREBUFFER_MS / 1000.0))
        self._current_buffer = bytearray()
        self._is_buffering = True

    async def start(self, frame: StartFrame):
        await super().start(frame)
        if self._out_stream:
            return

        self._sample_rate = self._params.audio_out_sample_rate or frame.audio_out_sample_rate or config.AUDIO_OUT_SAMPLE_RATE
        self._prebuffer_bytes = int(self._sample_rate * 2 * (config.AUDIO_JITTER_PREBUFFER_MS / 1000.0))

        try:
            self._out_stream = self._py_audio.open(
                format=self._py_audio.get_format_from_width(2),  # 16-bit PCM
                channels=self._params.audio_out_channels or 1,
                rate=self._sample_rate,
                output=True,
                output_device_index=self._params.output_device_index,
                frames_per_buffer=config.AUDIO_OUT_BUFFER_FRAMES,
            )
            self._out_stream.start_stream()
            print(f"[SmoothAudio] Wyjście audio otwarte: rate={self._sample_rate}Hz, device={self._params.output_device_index}, buffer_frames={config.AUDIO_OUT_BUFFER_FRAMES}", flush=True)
        except Exception as e:
            print(f"[SmoothAudio] Błąd otwierania strumienia wyjściowego PyAudio: {e}", flush=True)
            self._out_stream = None

        self._running = True
        self._is_buffering = True
        self._play_thread = threading.Thread(target=self._playback_worker, daemon=True, name="AudioPlaybackThread")
        self._play_thread.start()

        await self.set_transport_ready(frame)

    async def cleanup(self):
        await super().cleanup()
        self._running = False
        self._flush_buffer()
        if self._play_thread and self._play_thread.is_alive():
            self._play_thread.join(timeout=0.5)

        if self._out_stream:
            try:
                self._out_stream.stop_stream()
                self._out_stream.close()
            except Exception:
                pass
            self._out_stream = None

    def _flush_buffer(self):
        """Natychmiast czyści bufor audio (gdy użytkownik przerwie mowę robota)."""
        self._current_buffer.clear()
        self._is_buffering = True
        try:
            while not self._audio_queue.empty():
                self._audio_queue.get_nowait()
        except queue.Empty:
            pass

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        # Natychmiast przerwij odtwarzanie i wyczyść bufor na zdarzeniach przerwania
        if isinstance(frame, (InterruptionFrame, CancelFrame, UserStartedSpeakingFrame, VADUserStartedSpeakingFrame, TTSStoppedFrame)):
            self._flush_buffer()

        await self.push_frame(frame, direction)

    async def write_audio_frame(self, frame: OutputAudioRawFrame) -> bool:
        """Kolejkuje klatkę audio do płynnego odtworzenia."""
        if not self._running or not self._out_stream:
            return False

        try:
            # Wstaw dane audio do kolejki bez blokowania
            self._audio_queue.put_nowait(frame.audio)
            return True
        except queue.Full:
            # Jeśli bufor jest pełny (co wskazuje na zator), zrzuć najstarszą próbkę
            try:
                self._audio_queue.get_nowait()
                self._audio_queue.put_nowait(frame.audio)
            except Exception:
                pass
            return True

    def _playback_worker(self):
        """Wątek odtwarzania piszący do PyAudio ze stałym taktowaniem."""
        chunk_size = config.AUDIO_OUT_BUFFER_FRAMES * 2  # 2 bajty na próbkę dla mono 16-bit

        while self._running:
            try:
                # Pobierz klatkę z kolejki
                try:
                    data = self._audio_queue.get(timeout=0.05)
                except queue.Empty:
                    # Bufor pusty — wejdź ponownie w tryb pre-bufferingu
                    self._is_buffering = True
                    continue

                if not data:
                    continue

                self._current_buffer.extend(data)

                # Jeśli trwa pre-buffering, poczekaj na zebranie minimalnej ilości próbek
                if self._is_buffering:
                    if len(self._current_buffer) < self._prebuffer_bytes and not self._audio_queue.empty():
                        continue
                    self._is_buffering = False

                # Wypisz dane do strumienia ALSA / PyAudio
                while len(self._current_buffer) >= chunk_size and self._running:
                    chunk = bytes(self._current_buffer[:chunk_size])
                    del self._current_buffer[:chunk_size]

                    if self._out_stream and self._out_stream.is_active():
                        try:
                            self._out_stream.write(chunk, exception_on_underflow=False)
                        except Exception as e:
                            # Ignoruj pojedyncze błędy ALSA
                            pass

                # Wypisz pozostałą resztkę, jeśli kolejka jest pusta
                if self._audio_queue.empty() and self._current_buffer and not self._is_buffering:
                    if self._out_stream and self._out_stream.is_active():
                        try:
                            self._out_stream.write(bytes(self._current_buffer), exception_on_underflow=False)
                        except Exception:
                            pass
                    self._current_buffer.clear()

            except Exception as e:
                time.sleep(0.01)


class SmoothAudioTransport(BaseTransport):
    """Zunifikowany transport audio z płynnym, nieprzycinającym wyjściem."""

    def __init__(self, params: LocalAudioTransportParams):
        super().__init__()
        self._params = params
        self._pyaudio = pyaudio.PyAudio()

        self._input: Optional[LocalAudioInputTransport] = None
        self._output: Optional[SmoothAudioOutputTransport] = None

    def input(self) -> FrameProcessor:
        if not self._input:
            self._input = LocalAudioInputTransport(self._pyaudio, self._params)
        return self._input

    def output(self) -> FrameProcessor:
        if not self._output:
            self._output = SmoothAudioOutputTransport(self._pyaudio, self._params)
        return self._output
