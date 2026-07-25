import pygame
import threading

class VirtualMouth(threading.Thread):
    def __init__(self, on_ctrl_x=None):
        super().__init__()
        self.daemon = True
        self.running = True
        self._lock = threading.Lock()
        self._mouth_openness = 0.0 # Wartość 0.0 - 1.0 wyliczana z głośności ramki audio Gemini
        self.on_ctrl_x = on_ctrl_x

    @property
    def mouth_openness(self):
        with self._lock:
            return self._mouth_openness

    @mouth_openness.setter
    def mouth_openness(self, value):
        with self._lock:
            self._mouth_openness = value

    def stop(self):
        self.running = False

    def run(self):
        pygame.init()
        # Wyświetlanie na ekranie DSI (DISPLAY=:0)
        screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        pygame.mouse.set_visible(False)
        
        width, height = screen.get_size()
        clock = pygame.time.Clock()

        # Zgodnie z robot.jpeg: białe tło, czarny uśmiech
        BG_COLOR = (255, 255, 255)
        LINE_COLOR = (10, 10, 10)

        while self.running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    self.running = False
                    if self.on_ctrl_x:
                        self.on_ctrl_x()
                elif event.type == pygame.KEYDOWN:
                    is_ctrl = bool(event.mod & (pygame.KMOD_CTRL | pygame.KMOD_LCTRL | pygame.KMOD_RCTRL))
                    if (event.key == pygame.K_x and is_ctrl) or (event.key == pygame.K_c and is_ctrl) or event.key == pygame.K_ESCAPE:
                        self.running = False
                        if self.on_ctrl_x:
                            self.on_ctrl_x()

            screen.fill(BG_COLOR)

            # Rysowanie uśmiechu z robot.jpeg
            # Kiedy mouth_openness rośnie, uśmiech otwiera się mocniej w dół wokół stałego punktu górnej krawędzi
            smile_width = int(width * 0.5)
            smile_height = 50 + int(self.mouth_openness * 150)
            
            x = (width - smile_width) // 2
            y = (height // 2) - 30

            # Rysowanie łuku (grubość 15px)
            pygame.draw.arc(screen, LINE_COLOR, (x, y, smile_width, smile_height), 3.14, 0, 15)

            pygame.display.flip()
            clock.tick(30)

        pygame.quit()