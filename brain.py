#!/usr/bin/env python3
"""RobotL - Mózg robota (Brain Process).

Uruchamia wyłącznie przetwarzanie mowy, Gemini Live LLM oraz klienta IPC.
Działa w osobnym procesie, całkowicie odizolowany od operacji graficznych i serwomechanizmów,
dzięki czemu mowa robota jest krystalicznie czysta i nie zacina się.

Użycie:
    python brain.py
"""

import asyncio
import sys
from brain.service import BrainService


def main():
    service = BrainService()
    try:
        asyncio.run(service.start())
    except (KeyboardInterrupt, asyncio.CancelledError, SystemExit):
        pass


if __name__ == "__main__":
    main()
