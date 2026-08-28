"""Subklasa GeminiLiveLLMService obsługująca reconnekty i stabilizację sesji."""

import asyncio
from pipecat.services.google.gemini_live.llm import GeminiLiveLLMService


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
            print("[Brain] Wykryto reconnekt sesji Gemini Live — czekam na stabilizację...", flush=True)
            if self._on_reconnect_callback:
                asyncio.get_event_loop().create_task(self._delayed_reconnect_notify())

    async def _delayed_reconnect_notify(self):
        """Poczekaj na stabilizację sesji, potem wyślij powiadomienie."""
        await asyncio.sleep(3.0)  # Daj Gemini czas na ustabilizowanie sesji
        if getattr(self, "_session", None) and self._on_reconnect_callback:
            print("[Brain] Sesja ustabilizowana — wysyłanie powiadomienia o reconnekcie...", flush=True)
            try:
                await self._on_reconnect_callback()
            except Exception as e:
                print(f"[Brain] Błąd wysyłania powiadomienia o reconnekcie: {e}", flush=True)
