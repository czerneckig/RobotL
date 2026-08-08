# media/neck_controller.py
"""Moduł szyi robota — steruje dwoma serwomechanizmami MG 996R.

Sprzęt:
    - 2x MG 996R podłączone do Grove 16-Channel PWM Driver (PCA9685)
    - Grove 16-Channel PWM Driver podłączony do Grove HAT na Raspberry Pi 4B
    - Komunikacja: I2C (adres domyślny 0x40)

Serwa:
    - Kanał PAN  (lewo-prawo):  domyślnie kanał 0
    - Kanał TILT (góra-dół):    domyślnie kanał 1
"""

import time
import threading
import asyncio

try:
    from adafruit_servokit import ServoKit
    SERVOKIT_AVAILABLE = True
except ImportError:
    SERVOKIT_AVAILABLE = False
    print("[Neck] UWAGA: Biblioteka adafruit-circuitpython-servokit nie jest zainstalowana.")
    print("[Neck] Zainstaluj: pip install adafruit-circuitpython-servokit")

import config


class NeckController:
    """Kontroler szyi robota z dwoma serwami MG 996R.

    Obsługuje:
        - Ruch w osi pan (lewo-prawo) i tilt (góra-dół)
        - Płynne przejścia między pozycjami (interpolacja krokowa)
        - Limity kątów bezpieczeństwa (ochrona mechanizmu)
        - Centrowanie przy starcie i wyłączeniu
    """

    def __init__(self):
        self._kit = None
        self._lock = threading.Lock()

        # Aktualne pozycje serw (startujemy od centrum)
        self._pan_angle = config.NECK_PAN_CENTER
        self._tilt_angle = config.NECK_TILT_CENTER

        # Flaga działania
        self._running = False

    def start(self):
        """Inicjalizuje PCA9685 i centruje szyję."""
        if not SERVOKIT_AVAILABLE:
            print("[Neck] Brak biblioteki ServoKit — moduł szyi wyłączony.", flush=True)
            return

        try:
            self._kit = ServoKit(
                channels=16,
                address=config.NECK_I2C_ADDRESS
            )

            # Konfiguracja zakresu impulsów dla MG 996R
            # MG 996R typowo: 500–2500 µs (pełny zakres 0–180°)
            self._kit.servo[config.NECK_PAN_CHANNEL].set_pulse_width_range(
                config.NECK_SERVO_MIN_PULSE, config.NECK_SERVO_MAX_PULSE
            )
            self._kit.servo[config.NECK_TILT_CHANNEL].set_pulse_width_range(
                config.NECK_SERVO_MIN_PULSE, config.NECK_SERVO_MAX_PULSE
            )

            # Centruj szyję przy starcie
            self._set_servo_angle(config.NECK_PAN_CHANNEL, config.NECK_PAN_CENTER)
            self._set_servo_angle(config.NECK_TILT_CHANNEL, config.NECK_TILT_CENTER)

            self._pan_angle = config.NECK_PAN_CENTER
            self._tilt_angle = config.NECK_TILT_CENTER
            self._running = True

            print(f"[Neck] Szyja zainicjalizowana — PAN kanał {config.NECK_PAN_CHANNEL}, "
                  f"TILT kanał {config.NECK_TILT_CHANNEL}", flush=True)
            print(f"[Neck] Pozycja startowa: PAN={self._pan_angle}°, TILT={self._tilt_angle}°",
                  flush=True)

        except Exception as e:
            print(f"[Neck] BŁĄD inicjalizacji PCA9685: {e}", flush=True)
            print("[Neck] Sprawdź: 1) I2C włączone (raspi-config), "
                  "2) Grove HAT podłączony, 3) PWM Driver na magistrali I2C", flush=True)
            self._kit = None

    def stop(self):
        """Centruje szyję i zwalnia zasoby."""
        if not self._running or self._kit is None:
            return

        self._running = False

        try:
            # Wróć do centrum przed wyłączeniem
            self._smooth_move(
                config.NECK_PAN_CHANNEL,
                self._pan_angle,
                config.NECK_PAN_CENTER,
                step_delay=0.015
            )
            self._smooth_move(
                config.NECK_TILT_CHANNEL,
                self._tilt_angle,
                config.NECK_TILT_CENTER,
                step_delay=0.015
            )

            # Wyłącz sygnał PWM (serwa się rozluźniają)
            time.sleep(0.3)
            self._kit.servo[config.NECK_PAN_CHANNEL].angle = None
            self._kit.servo[config.NECK_TILT_CHANNEL].angle = None

            print("[Neck] Szyja wycentrowana i wyłączona.", flush=True)
        except Exception as e:
            print(f"[Neck] Błąd podczas wyłączania: {e}", flush=True)

    def move_head(self, direction: str, amount: int = None):
        """Przesuwa głowę w podanym kierunku.

        Args:
            direction: Kierunek ruchu — 'left', 'right', 'up', 'down', 'center'
            amount: Opcjonalny kąt przesunięcia w stopniach (domyślnie NECK_STEP_DEGREES)

        Returns:
            dict ze statusem i aktualną pozycją
        """
        if self._kit is None:
            return {
                "status": "error",
                "message": "Moduł szyi nie jest zainicjalizowany."
            }

        step = amount if amount is not None else config.NECK_STEP_DEGREES

        if direction == "center":
            target_pan = config.NECK_PAN_CENTER
            target_tilt = config.NECK_TILT_CENTER
        elif direction == "left":
            target_pan = self._pan_angle + step  # Wyższy kąt = lewo
            target_tilt = self._tilt_angle
        elif direction == "right":
            target_pan = self._pan_angle - step  # Niższy kąt = prawo
            target_tilt = self._tilt_angle
        elif direction == "up":
            target_pan = self._pan_angle
            target_tilt = self._tilt_angle - step  # Niższy kąt = góra
        elif direction == "down":
            target_pan = self._pan_angle
            target_tilt = self._tilt_angle + step  # Wyższy kąt = dół
        else:
            return {
                "status": "error",
                "message": f"Nieznany kierunek: {direction}. Użyj: left, right, up, down, center"
            }

        # Ogranicz do bezpiecznego zakresu
        target_pan = max(config.NECK_PAN_MIN, min(config.NECK_PAN_MAX, target_pan))
        target_tilt = max(config.NECK_TILT_MIN, min(config.NECK_TILT_MAX, target_tilt))

        # Wykonaj ruch w osobnym wątku (nie blokuj event loop)
        thread = threading.Thread(
            target=self._execute_move,
            args=(target_pan, target_tilt),
            daemon=True
        )
        thread.start()

        # Aktualizuj zapisaną pozycję
        self._pan_angle = target_pan
        self._tilt_angle = target_tilt

        return {
            "status": "success",
            "message": f"Głowa ruszona: {direction}",
            "pan_angle": target_pan,
            "tilt_angle": target_tilt
        }

    def nod(self):
        """Kiwnięcie głową (gest 'tak')."""
        if self._kit is None:
            return {"status": "error", "message": "Moduł szyi nie jest zainicjalizowany."}

        def _do_nod():
            center = self._tilt_angle
            for _ in range(2):
                self._smooth_move(config.NECK_TILT_CHANNEL, center, center - 15, step_delay=0.01)
                self._smooth_move(config.NECK_TILT_CHANNEL, center - 15, center + 10, step_delay=0.01)
                self._smooth_move(config.NECK_TILT_CHANNEL, center + 10, center, step_delay=0.01)

        thread = threading.Thread(target=_do_nod, daemon=True)
        thread.start()
        return {"status": "success", "message": "Robot kiwa głową (tak)."}

    def shake(self):
        """Kręcenie głową (gest 'nie')."""
        if self._kit is None:
            return {"status": "error", "message": "Moduł szyi nie jest zainicjalizowany."}

        def _do_shake():
            center = self._pan_angle
            for _ in range(2):
                self._smooth_move(config.NECK_PAN_CHANNEL, center, center + 20, step_delay=0.01)
                self._smooth_move(config.NECK_PAN_CHANNEL, center + 20, center - 20, step_delay=0.01)
                self._smooth_move(config.NECK_PAN_CHANNEL, center - 20, center, step_delay=0.01)

        thread = threading.Thread(target=_do_shake, daemon=True)
        thread.start()
        return {"status": "success", "message": "Robot kręci głową (nie)."}

    def _execute_move(self, target_pan: float, target_tilt: float):
        """Wykonuje płynny ruch do pozycji docelowej (w wątku roboczym)."""
        with self._lock:
            try:
                current_pan = self._kit.servo[config.NECK_PAN_CHANNEL].angle
                current_tilt = self._kit.servo[config.NECK_TILT_CHANNEL].angle

                if current_pan is None:
                    current_pan = config.NECK_PAN_CENTER
                if current_tilt is None:
                    current_tilt = config.NECK_TILT_CENTER

                # Ruch PAN (lewo-prawo)
                if abs(current_pan - target_pan) > 1:
                    self._smooth_move(
                        config.NECK_PAN_CHANNEL,
                        current_pan,
                        target_pan
                    )

                # Ruch TILT (góra-dół)
                if abs(current_tilt - target_tilt) > 1:
                    self._smooth_move(
                        config.NECK_TILT_CHANNEL,
                        current_tilt,
                        target_tilt
                    )
            except Exception as e:
                print(f"[Neck] Błąd ruchu serw: {e}", flush=True)

    def _smooth_move(self, channel: int, from_angle: float, to_angle: float,
                     step_delay: float = 0.012):
        """Płynne przejście serwa od kąta A do kąta B.

        Args:
            channel: Kanał PCA9685
            from_angle: Kąt startowy
            to_angle: Kąt docelowy
            step_delay: Opóźnienie między krokami (s) — kontroluje prędkość
        """
        if self._kit is None:
            return

        step = 1 if to_angle > from_angle else -1
        current = int(from_angle)
        target = int(to_angle)

        for angle in range(current, target + step, step):
            self._set_servo_angle(channel, angle)
            time.sleep(step_delay)

    def _set_servo_angle(self, channel: int, angle: float):
        """Ustawia kąt serwa z zabezpieczeniem zakresu."""
        if self._kit is None:
            return

        # Zabezpieczenie — ogranicz do fizycznego zakresu serwa
        angle = max(0, min(180, angle))

        try:
            self._kit.servo[channel].angle = angle
        except Exception as e:
            print(f"[Neck] Błąd ustawiania kanału {channel} na {angle}°: {e}", flush=True)
