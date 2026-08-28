#!/usr/bin/env python3
"""RobotL - Ciało robota (Body Process).

Uruchamia wyłącznie podzespoły fizyczne i wizualne robota:
- Wyświetlacze oczu (SPI GC9A01)
- Ekran ust / zdjęć (Pygame DSI / KMSDRM)
- Serwomechanizmy szyi (PCA9685 I2C)
- Odtwarzacz wideo (mpv)
- Serwer IPC nasłuchujący poleceń od Brain

Użycie:
    python body.py
    python body.py --no-eyes     # bez ekranów SPI oczu
    python body.py --no-neck     # bez serwomechanizmów szyi
    python body.py --no-mouth    # bez ekranu ust
"""

import argparse
import asyncio
import sys
from body.service import BodyService


def main():
    parser = argparse.ArgumentParser(description="RobotL - Body (Wyświetlacze, Serwa, Media)")
    parser.add_argument("--no-eyes", action="store_true", help="Wyłącz sterownik oczu SPI")
    parser.add_argument("--no-mouth", action="store_true", help="Wyłącz ekran ust Pygame")
    parser.add_argument("--no-neck", action="store_true", help="Wyłącz sterownik serw szyi")
    parser.add_argument("--no-media", action="store_true", help="Wyłącz odtwarzacz mediów mpv")
    args = parser.parse_args()

    service = BodyService(
        enable_eyes=not args.no_eyes,
        enable_mouth=not args.no_mouth,
        enable_neck=not args.no_neck,
        enable_media=not args.no_media,
    )

    try:
        asyncio.run(service.start())
    except (KeyboardInterrupt, asyncio.CancelledError, SystemExit):
        pass


if __name__ == "__main__":
    main()
