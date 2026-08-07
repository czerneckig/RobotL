"""Sterownik dwóch okrągłych wyświetlaczy GC9A01 240×240 (oczy robota) przez SPI + GPIO."""
import threading
import time
import config

try:
    import spidev
    HAS_SPIDEV = True
except ImportError:
    HAS_SPIDEV = False

try:
    import gpiod
    from gpiod.line import Direction, Value
    HAS_GPIO = True
except ImportError:
    HAS_GPIO = False

from PIL import Image, ImageDraw, ImageFilter
import numpy as np

# Ścieżka do chipa GPIO na Raspberry Pi 4 (BCM2711)
GPIO_CHIP = "/dev/gpiochip0"


class GC9A01Display:
    """Driver dla pojedynczego wyświetlacza GC9A01 240×240 przez SPI."""

    WIDTH = 240
    HEIGHT = 240

    def __init__(self, spi_bus, spi_device, dc_pin, rst_pin, bl_pin):
        self.dc_pin = dc_pin
        self.rst_pin = rst_pin
        self.bl_pin = bl_pin
        self.spi = None
        self._gpio_request = None  # gpiod LineRequest

        if not HAS_SPIDEV or not HAS_GPIO:
            print(f"[GC9A01] Brak spidev lub gpiod — tryb symulacji (bus={spi_bus})")
            return

        try:
            # GPIO — piny sterujące wyświetlaczem (gpiod v2 API)
            self._gpio_request = gpiod.request_lines(
                GPIO_CHIP,
                consumer=f"gc9a01-spi{spi_bus}",
                config={
                    dc_pin:  gpiod.LineSettings(direction=Direction.OUTPUT, output_value=Value.INACTIVE),
                    rst_pin: gpiod.LineSettings(direction=Direction.OUTPUT, output_value=Value.INACTIVE),
                    bl_pin:  gpiod.LineSettings(direction=Direction.OUTPUT, output_value=Value.INACTIVE),
                },
            )

            # SPI
            self.spi = spidev.SpiDev()
            self.spi.open(spi_bus, spi_device)
            self.spi.max_speed_hz = 40_000_000
            self.spi.mode = 0

            # Reset sprzętowy + pełna inicjalizacja GC9A01
            self._hardware_reset()
            self._init_gc9a01()

            # Podświetlenie ON
            self._gpio_request.set_value(bl_pin, Value.ACTIVE)

            print(f"[GC9A01] Wyświetlacz SPI {spi_bus}.{spi_device} OK")
        except Exception as e:
            print(f"[GC9A01] Błąd inicjalizacji SPI {spi_bus}.{spi_device}: {e}")
            self.spi = None
            if self._gpio_request:
                self._gpio_request.release()
                self._gpio_request = None

    # ── Niskopoziomowe I/O ────────────────────────────────────────────

    def _gpio_set(self, pin, high):
        """Ustaw pin GPIO na HIGH (True) lub LOW (False)."""
        self._gpio_request.set_value(pin, Value.ACTIVE if high else Value.INACTIVE)

    def _send_command(self, cmd):
        """Wyślij bajt komendy (DC=LOW)."""
        self._gpio_set(self.dc_pin, False)
        self.spi.writebytes([cmd])

    def _send_data(self, data):
        """Wyślij dane (DC=HIGH). Akceptuje int lub bytes/bytearray/list."""
        self._gpio_set(self.dc_pin, True)
        if isinstance(data, int):
            self.spi.writebytes([data])
        else:
            chunk_size = 4096
            for i in range(0, len(data), chunk_size):
                self.spi.writebytes2(data[i : i + chunk_size])

    def _hardware_reset(self):
        self._gpio_set(self.rst_pin, True)
        time.sleep(0.01)
        self._gpio_set(self.rst_pin, False)
        time.sleep(0.01)
        self._gpio_set(self.rst_pin, True)
        time.sleep(0.12)

    # ── Pełna sekwencja inicjalizacji GC9A01 ──────────────────────────

    def _init_gc9a01(self):
        """Sekwencja inicjalizacji wg datasheetu GC9A01."""
        # Inter Register Enable
        self._send_command(0xFE)
        self._send_command(0xEF)

        self._send_command(0xEB); self._send_data(0x14)
        self._send_command(0x84); self._send_data(0x40)
        self._send_command(0x85); self._send_data(0xFF)
        self._send_command(0x86); self._send_data(0xFF)
        self._send_command(0x87); self._send_data(0xFF)
        self._send_command(0x88); self._send_data(0x0A)
        self._send_command(0x89); self._send_data(0x21)
        self._send_command(0x8A); self._send_data(0x00)
        self._send_command(0x8B); self._send_data(0x80)
        self._send_command(0x8C); self._send_data(0x01)
        self._send_command(0x8D); self._send_data(0x01)
        self._send_command(0x8E); self._send_data(0xFF)
        self._send_command(0x8F); self._send_data(0xFF)

        # Display Function Control
        self._send_command(0xB6); self._send_data([0x00, 0x00])

        # MADCTL — Memory Access Control (RGB order)
        self._send_command(0x36); self._send_data(0x08)

        # Pixel Format — 16-bit RGB565
        self._send_command(0x3A); self._send_data(0x05)

        self._send_command(0x90); self._send_data([0x08, 0x08, 0x08, 0x08])
        self._send_command(0xBD); self._send_data(0x06)
        self._send_command(0xBC); self._send_data(0x00)
        self._send_command(0xFF); self._send_data([0x60, 0x01, 0x04])

        # Power Control
        self._send_command(0xC3); self._send_data(0x13)
        self._send_command(0xC4); self._send_data(0x13)
        self._send_command(0xC9); self._send_data(0x22)
        self._send_command(0xBE); self._send_data(0x11)

        self._send_command(0xE1); self._send_data([0x10, 0x0E])
        self._send_command(0xDF); self._send_data([0x21, 0x0C, 0x02])

        # Gamma
        self._send_command(0xF0); self._send_data([0x45, 0x09, 0x08, 0x08, 0x26, 0x2A])
        self._send_command(0xF1); self._send_data([0x43, 0x70, 0x72, 0x36, 0x37, 0x6F])
        self._send_command(0xF2); self._send_data([0x45, 0x09, 0x08, 0x08, 0x26, 0x2A])
        self._send_command(0xF3); self._send_data([0x43, 0x70, 0x72, 0x36, 0x37, 0x6F])

        self._send_command(0xED); self._send_data([0x1B, 0x0B])
        self._send_command(0xAE); self._send_data(0x77)
        self._send_command(0xCD); self._send_data(0x63)

        self._send_command(0x70)
        self._send_data([0x07, 0x07, 0x04, 0x0E, 0x0F, 0x09, 0x07, 0x08, 0x03])

        self._send_command(0xE8); self._send_data(0x34)

        # Vendor-specific panel init
        self._send_command(0x62)
        self._send_data([0x18, 0x0D, 0x71, 0xED, 0x70, 0x70,
                         0x18, 0x0F, 0x71, 0xEF, 0x70, 0x70])
        self._send_command(0x63)
        self._send_data([0x18, 0x11, 0x71, 0xF1, 0x70, 0x70,
                         0x18, 0x13, 0x71, 0xF3, 0x70, 0x70])
        self._send_command(0x64)
        self._send_data([0x28, 0x29, 0xF1, 0x01, 0xF1, 0x00, 0x07])

        self._send_command(0x66)
        self._send_data([0x3C, 0x00, 0xCD, 0x67, 0x45, 0x45,
                         0x10, 0x00, 0x00, 0x00])
        self._send_command(0x67)
        self._send_data([0x00, 0x3C, 0x00, 0x00, 0x00, 0x01,
                         0x54, 0x10, 0x32, 0x98])
        self._send_command(0x74)
        self._send_data([0x10, 0x85, 0x80, 0x00, 0x00, 0x4E, 0x00])

        self._send_command(0x98); self._send_data(0x3E)

        # Tearing Effect Line ON
        self._send_command(0x35)
        # Display Inversion ON
        self._send_command(0x21)
        # Sleep OUT
        self._send_command(0x11)
        time.sleep(0.12)
        # Display ON
        self._send_command(0x29)
        time.sleep(0.02)

    # ── Wyświetlanie obrazu ───────────────────────────────────────────

    def set_window(self, x0=0, y0=0, x1=239, y1=239):
        """Ustaw prostokąt zapisu pikseli."""
        self._send_command(0x2A)  # Column Address Set
        self._send_data([x0 >> 8, x0 & 0xFF, x1 >> 8, x1 & 0xFF])
        self._send_command(0x2B)  # Row Address Set
        self._send_data([y0 >> 8, y0 & 0xFF, y1 >> 8, y1 & 0xFF])
        self._send_command(0x2C)  # Memory Write

    def show_image(self, img):
        """Wyświetl obraz PIL (240×240 RGB) na ekranie."""
        if not self.spi:
            return
        rgb565 = self._rgb888_to_rgb565(img)
        self.set_window()
        self._send_data(rgb565)

    @staticmethod
    def _rgb888_to_rgb565(img):
        """Konwersja PIL RGB → RGB565 big-endian (format natywny GC9A01)."""
        arr = np.frombuffer(img.tobytes(), dtype=np.uint8).reshape(-1, 3)
        r = (arr[:, 0].astype(np.uint16) & 0xF8) << 8
        g = (arr[:, 1].astype(np.uint16) & 0xFC) << 3
        b = arr[:, 2].astype(np.uint16) >> 3
        color = r | g | b
        return color.astype('>u2').tobytes()

    def close(self):
        if self.spi:
            self.spi.close()
            self.spi = None
        if self._gpio_request:
            try:
                self._gpio_request.set_value(self.bl_pin, Value.INACTIVE)
            except Exception:
                pass
            self._gpio_request.release()
            self._gpio_request = None


# ── Kontroler obu oczu (wątek) ────────────────────────────────────────

class EyesController(threading.Thread):
    """Zarządza dwoma wyświetlaczami GC9A01 (lewe + prawe oko)."""

    def __init__(self):
        super().__init__()
        self.daemon = True
        self.running = True

        self.left_eye = GC9A01Display(
            config.EYE1_BUS, config.EYE1_DEVICE,
            config.EYE1_DC, config.EYE1_RST, config.EYE1_BL,
        )
        self.right_eye = GC9A01Display(
            config.EYE2_BUS, config.EYE2_DEVICE,
            config.EYE2_DC, config.EYE2_RST, config.EYE2_BL,
        )

        # Wsteczna kompatybilność z diagnostyką w test_display.py
        self.spi0 = self.left_eye.spi
        self.spi1 = self.right_eye.spi

        # Pre-render statycznej klatki oka
        self._eye_image = self._generate_eye_image()

    def stop(self):
        self.running = False
        self.left_eye.close()
        self.right_eye.close()

    def run(self):
        # Wyślij klatkę raz na start — oczy są statyczne
        self.left_eye.show_image(self._eye_image)
        self.right_eye.show_image(self._eye_image)

        # Utrzymuj wątek przy życiu (future: mruganie, śledzenie wzroku)
        while self.running:
            time.sleep(0.5)

    @staticmethod
    def _generate_eye_image():
        """Rysowanie oka robota zgodnego z wyglądem w robot.jpeg (styl anime/cute)."""
        size = 240
        scale = 4  # Supersampling dla antialiasingu
        w, h = size * scale, size * scale
        cx, cy = w // 2, h // 2

        img = Image.new('RGBA', (w, h), (0, 0, 0, 255))
        draw = ImageDraw.Draw(img)

        # 1. Zewnętrzny biały pierścień (białko / obwódka oka)
        r_outer = 102 * scale
        r_inner = 70 * scale

        # Ciemna krawędź zewnętrzna
        draw.ellipse(
            (cx - r_outer - 2 * scale, cy - r_outer - 2 * scale, cx + r_outer + 2 * scale, cy + r_outer + 2 * scale),
            fill=(10, 14, 20, 255)
        )
        # Jasny biało-błękitny pierścień
        draw.ellipse((cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer), fill=(235, 245, 253, 255))
        # Ciemna krawędź wewnętrzna
        draw.ellipse((cx - r_inner, cy - r_inner, cx + r_inner, cy + r_inner), fill=(10, 14, 20, 255))

        # 2. Baza tęczówki/źrenicy (ciemny granat/grafit)
        r_iris = 68 * scale
        draw.ellipse((cx - r_iris, cy - r_iris, cx + r_iris, cy + r_iris), fill=(18, 24, 34, 255))

        # 3. Dolny niebieski sierp odblasku (połysk w dolnej części tęczówki)
        iris_layer = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        i_draw = ImageDraw.Draw(iris_layer)

        # Sierp
        r_cres_out = 66 * scale
        r_cres_in = 44 * scale
        crescent_shape = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        cs_draw = ImageDraw.Draw(crescent_shape)
        cs_draw.ellipse(
            (cx - r_cres_out, cy - r_cres_out + 3 * scale, cx + r_cres_out, cy + r_cres_out + 3 * scale),
            fill=(65, 92, 122, 255)
        )
        cs_draw.ellipse(
            (cx - r_cres_in, cy - r_cres_in - 5 * scale, cx + r_cres_in, cy + r_cres_in - 5 * scale),
            fill=(0, 0, 0, 0)
        )

        # Miękkie przejście w górnej części sierpa
        fade = Image.new('L', (w, h), 255)
        f_draw = ImageDraw.Draw(fade)
        f_draw.rectangle((0, 0, w, cy - 2 * scale), fill=0)
        fade = fade.filter(ImageFilter.GaussianBlur(6 * scale))

        iris_layer.paste(crescent_shape, (0, 0), mask=fade)

        # Ciemniejszy środek źrenicy
        i_draw.ellipse((cx - 44 * scale, cy - 48 * scale, cx + 44 * scale, cy + 40 * scale), fill=(14, 18, 26, 200))

        # Maska całości tęczówki (żeby odblaski nie wychodziły poza r_iris)
        iris_mask = Image.new('L', (w, h), 0)
        im_draw = ImageDraw.Draw(iris_mask)
        im_draw.ellipse((cx - r_iris, cy - r_iris, cx + r_iris, cy + r_iris), fill=255)

        img.paste(iris_layer, (0, 0), mask=iris_mask)

        # 4. Odblaski świetlne / bliki (białe kropki i koła)
        highlights = [
            # (dx, dy, radius)
            (-26, -24, 21),   # Główny duży blik (góra-lewo)
            (6, -34, 9),      # Średni blik (góra-prawo, stykający się z głównym)
            (-6, 8, 6.5),     # Mały blik pod głównym
            (36, -8, 5.5),    # Mały blik z prawej strony
            (30, 32, 12.5),   # Średni blik (dół-prawo)
            (18, 44, 4.5),    # Maleńki blik obok dolnego
        ]

        for hx, hy, hr in highlights:
            x0 = cx + (hx - hr) * scale
            y0 = cy + (hy - hr) * scale
            x1 = cx + (hx + hr) * scale
            y1 = cy + (hy + hr) * scale
            draw.ellipse((x0, y0, x1, y1), fill=(255, 255, 255, 255))

        res = img.resize((size, size), Image.Resampling.LANCZOS)
        return res.convert('RGB')