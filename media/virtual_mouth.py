import os
import pygame
import threading

class VirtualMouth(threading.Thread):
    def __init__(self, on_ctrl_x=None):
        super().__init__()
        self.daemon = True
        self.running = True
        self.mouth_openness = 0.0 # Wartość 0.0 - 1.0 wyliczana z głośności ramki audio Gemini
        self.on_ctrl_x = on_ctrl_x

    def stop(self):
        self.running = False

    def run(self):
        if "DISPLAY" not in os.environ:
            os.environ["DISPLAY"] = ":0"
            
        try:
            pygame.display.init()
            # Wyświetlanie na ekranie DSI
            try:
                screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
            except Exception:
                screen = pygame.display.set_mode((800, 480))
            pygame.mouse.set_visible(False)
        except Exception as e:
            print(f"[VirtualMouth] Ostrzeżenie: Inicjalizacja ekranu Pygame nie powiodła się: {e}")
            return
        
        width, height = screen.get_size()
        clock = pygame.time.Clock()

        # Zgodnie z robot.jpeg: białe tło, czarny uśmiech
        BG_COLOR = (255, 255, 255)
        LINE_COLOR = (10, 10, 10)

        while self.running:
            try:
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

                screen.fill(BG_COLOR)

                # Rysowanie uśmiechu z robot.jpeg
                import math
                smile_width = int(width * 0.5)
                openness = max(0.0, min(float(self.mouth_openness), 1.0))
                smile_height = 50 + int(openness * 150)
                
                # Utrzymuj punkty kącików ust w stałym miejscu podczas otwierania
                corner_y = (height // 2) - 10
                x = (width - smile_width) // 2
                y = corner_y - (smile_height // 2)

                # Rysowanie łuku (grubość 15px) od math.pi do 2*math.pi
                pygame.draw.arc(screen, LINE_COLOR, (x, y, smile_width, smile_height), math.pi, 2 * math.pi, 15)

                pygame.display.flip()
                clock.tick(30)
            except Exception as e:
                print(f"[VirtualMouth] Błąd pętli renderowania: {e}")
                clock.tick(10)

        try:
            pygame.display.quit()
        except Exception:
            pass