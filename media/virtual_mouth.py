import io
import math
import os
import threading
import time
import urllib.request
from PIL import Image
import pygame

class VirtualMouth(threading.Thread):
    def __init__(self, on_ctrl_x=None):
        super().__init__()
        self.daemon = True
        self.running = True
        self.mouth_openness = 0.0  # Wartość 0.0 - 1.0 wyliczana z głośności ramki audio Gemini
        self.on_ctrl_x = on_ctrl_x

        # Sterowanie pauzą/wznowieniem (dla mpv / odtwarzacza wideo)
        self._should_pause = False
        self._should_resume = False
        self._is_paused_event = threading.Event()
        self._is_paused = False

        # Wyświetlanie zdjęć
        self._image_lock = threading.Lock()
        self._active_image = None
        self._image_display_until = 0.0
        self._image_cache = {}

        self.screen = None

    def pause(self, timeout=2.0):
        """Zwalnia ekran DSI (KMSDRM), aby mpv mógł odtworzyć wideo."""
        self._should_resume = False
        self._should_pause = True
        self._is_paused_event.wait(timeout=timeout)

    def resume(self):
        """Wznawia wyświetlanie ust po zakończeniu filmu."""
        self._should_pause = False
        self._should_resume = True

    def show_image(self, image_source, duration=20.0):
        """Wyświetla zdjęcie na ekranie przez zadany czas (domyślnie 20s).
        
        Pobieranie i przetwarzanie odbywa się asynchronicznie w tle.
        """
        threading.Thread(
            target=self._load_and_set_image,
            args=(image_source, duration),
            daemon=True
        ).start()

    def clear_image(self):
        """Usuwa zdjęcie i natychmiast przywraca animację ust."""
        with self._image_lock:
            self._active_image = None
            self._image_display_until = 0.0

    def _load_and_set_image(self, source, duration):
        try:
            # 1. Sprawdź cache
            if source in self._image_cache:
                surf = self._image_cache[source]
            else:
                if source.startswith("http://") or source.startswith("https://"):
                    req = urllib.request.Request(
                        source,
                        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
                    )
                    with urllib.request.urlopen(req, timeout=6.0) as resp:
                        data = resp.read()
                    pil_im = Image.open(io.BytesIO(data)).convert("RGB")
                elif os.path.exists(source):
                    pil_im = Image.open(source).convert("RGB")
                else:
                    print(f"[VirtualMouth] Nieprawidłowe źródło obrazu: {source}")
                    return

                # Konwersja PIL -> Pygame surface
                surf = pygame.image.frombytes(pil_im.tobytes(), pil_im.size, "RGB")
                self._image_cache[source] = surf

            with self._image_lock:
                self._active_image = surf
                self._image_display_until = time.time() + duration
            print(f"[VirtualMouth] Wyświetlam obraz przez {duration}s")
        except Exception as e:
            print(f"[VirtualMouth] Błąd ładowania obrazu '{source}': {e}")

    def stop(self):
        self.running = False
        self._should_pause = False
        self._should_resume = False
        self._is_paused_event.set()

    def run(self):
        try:
            pygame.display.init()
            try:
                self.screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
            except Exception:
                self.screen = pygame.display.set_mode((800, 480))
            pygame.mouse.set_visible(False)
        except Exception as e:
            print(f"[VirtualMouth] Inicjalizacja ekranu Pygame nie powiodła się: {e}")
            self.screen = None

        clock = pygame.time.Clock()
        BG_COLOR = (255, 255, 255)
        LINE_COLOR = (10, 10, 10)
        PI = math.pi
        TWO_PI = 2 * math.pi

        last_rendered_openness = -1.0
        scaled_image_surface = None
        scaled_image_pos = (0, 0)
        current_img_ref = None

        while self.running:
            try:
                # Obsługa żądania pauzy (dla odtwarzania wideo w mpv)
                if self._should_pause:
                    if pygame.display.get_init():
                        pygame.display.quit()
                        self.screen = None
                    self._is_paused = True
                    self._is_paused_event.set()
                    time.sleep(0.05)
                    continue

                # Obsługa żądania wznowienia po zakończeniu filmu
                if self._should_resume:
                    self._is_paused_event.clear()
                    self._is_paused = False
                    self._should_resume = False
                    if not pygame.display.get_init():
                        pygame.display.init()
                        try:
                            self.screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
                        except Exception:
                            self.screen = pygame.display.set_mode((800, 480))
                        pygame.mouse.set_visible(False)
                        last_rendered_openness = -1.0
                        current_img_ref = None

                if not self.screen or not pygame.display.get_init():
                    time.sleep(0.05)
                    continue

                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        self.running = False
                        if self.on_ctrl_x:
                            self.on_ctrl_x()
                    elif event.type == pygame.KEYDOWN:
                        is_ctrl = bool(event.mod & (pygame.KMOD_CTRL | pygame.KMOD_LCTRL | pygame.KMOD_RCTRL))
                        if event.key in (pygame.K_x, pygame.K_c, pygame.K_ESCAPE, pygame.K_q) or (is_ctrl and event.key in (pygame.K_x, pygame.K_c)):
                            self.running = False
                            if self.on_ctrl_x:
                                self.on_ctrl_x()

                # Sprawdź czy wyświetlamy zdjęcie
                now = time.time()
                with self._image_lock:
                    if self._active_image is not None and now >= self._image_display_until:
                        self._active_image = None
                        print("[VirtualMouth] Czas wyświetlania obrazu (20s) upłynął — powrót do ust")
                    img_to_draw = self._active_image

                width, height = self.screen.get_size()

                if img_to_draw is not None:
                    # Skaluj obraz tylko raz przy zmianie
                    if current_img_ref != img_to_draw:
                        current_img_ref = img_to_draw
                        iw, ih = img_to_draw.get_size()
                        scale = min(width / iw, height / ih)
                        nw, nh = max(1, int(iw * scale)), max(1, int(ih * scale))
                        scaled_image_surface = pygame.transform.smoothscale(img_to_draw, (nw, nh))
                        scaled_image_pos = ((width - nw) // 2, (height - nh) // 2)

                    self.screen.fill(BG_COLOR)
                    self.screen.blit(scaled_image_surface, scaled_image_pos)
                    pygame.display.flip()
                    clock.tick(15)  # Dla statycznego obrazu 15 FPS w zupełności wystarcza
                    last_rendered_openness = -1.0
                    continue

                current_img_ref = None

                # Rysowanie animowanych ust
                openness = max(0.0, min(float(self.mouth_openness), 1.0))

                # Optymalizacja: jeśli usta są zamknięte i nic się nie zmieniło, zredukuj obciążenie CPU/GIL
                if abs(openness - last_rendered_openness) < 0.01 and openness == 0.0:
                    clock.tick(10)
                    continue

                last_rendered_openness = openness
                self.screen.fill(BG_COLOR)

                smile_width = int(width * 0.5)
                smile_height = 50 + int(openness * 150)
                corner_y = (height // 2) - 10
                x = (width - smile_width) // 2
                y = corner_y - (smile_height // 2)

                pygame.draw.arc(self.screen, LINE_COLOR, (x, y, smile_width, smile_height), PI, TWO_PI, 15)
                pygame.display.flip()
                clock.tick(30)

            except Exception as e:
                print(f"[VirtualMouth] Błąd pętli renderowania: {e}")
                time.sleep(0.05)

        try:
            if pygame.display.get_init():
                pygame.display.quit()
        except Exception:
            pass