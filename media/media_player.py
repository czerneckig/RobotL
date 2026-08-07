# media/media_player.py
import subprocess

class MediaPlayer:
    def __init__(self):
        # Przechowuje referencję do aktualnie uruchomionego procesu mpv,
        # co pozwala na jego zatrzymanie, gdy dziecko zmieni temat.
        self.current_process = None
        
        # --- BAZA FILMÓW (YOUTUBE) ---
        # Tutaj mapujemy tematy (zwracane przez Gemini) na konkretne linki z YT.
        # Gwarantuje to, że robot wyświetli tylko bezpieczne, wyselekcjonowane przez Ciebie treści.
        self.youtube_links = {
            "excavator": "https://www.youtube.com/watch?v=tBvEqb83xDI", # Bajka o koparce
            "train": "https://www.youtube.com/watch?v=84hEsaO0X7U",     # Pociągi
            "dog": "https://www.youtube.com/watch?v=H1tREKq5YjU",       # Dźwięki psów
            "space": "https://www.youtube.com/watch?v=libKVRa01L8",     # Kosmos/Planety
            "default_learning": "https://www.youtube.com/watch?v=1vYhLoiF08U" # Uniwersalna animacja "nauki"
        }
        
        # --- BAZA ZDJĘĆ (LINKI BEZPOŚREDNIE) ---
        # Linki do obrazków (muszą kończyć się na .jpg, .png, .svg itp.)
        self.image_links = {
            "apple": "https://upload.wikimedia.org/wikipedia/commons/1/15/Red_Apple.jpg",
            "cat": "https://upload.wikimedia.org/wikipedia/commons/4/4d/Cat_November_2010-1a.jpg",
            "car": "https://upload.wikimedia.org/wikipedia/commons/2/25/2015_Mazda_MX-5_ND_2.0_SE-L_Nav_Front.jpg",
            "auto": "https://upload.wikimedia.org/wikipedia/commons/2/25/2015_Mazda_MX-5_ND_2.0_SE-L_Nav_Front.jpg",
            "vehicle": "https://upload.wikimedia.org/wikipedia/commons/2/25/2015_Mazda_MX-5_ND_2.0_SE-L_Nav_Front.jpg",
            "blue_color": "https://upload.wikimedia.org/wikipedia/commons/f/ff/Solid_blue.png",
            "sun": "https://upload.wikimedia.org/wikipedia/commons/a/a2/Sun_symbol.svg",
            "fireman": "https://upload.wikimedia.org/wikipedia/commons/1/16/Firefighter_at_work.jpg",
            "firefighter": "https://upload.wikimedia.org/wikipedia/commons/1/16/Firefighter_at_work.jpg",
            "default_image": "https://upload.wikimedia.org/wikipedia/commons/e/e0/Placeholder_view_vector.svg"
        }

    def _stop_current(self):
        """Metoda wewnętrzna: Zabija i czyści poprzedni film/zdjęcie, zapobiegając procesom zombie."""
        if self.current_process is not None:
            if self.current_process.poll() is None:
                self.current_process.terminate()
                try:
                    self.current_process.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    self.current_process.kill()
                    self.current_process.wait()
            self.current_process = None

    def stop(self):
        """Zatrzymaj odtwarzanie filmu/zdjęcia i przywróć widoczność ust."""
        self._stop_current()


    def play_video(self, topic):
        """Odtwarza film z YouTube na pełnym ekranie DSI."""
        self._stop_current()
        
        # Szuka linku w bazie. Jeśli Gemini poprosi o słowo, którego nie ma na liście,
        # robot wyświetli zapasową animację (default_learning).
        video_url = self.youtube_links.get(topic)
        if not video_url:
            print(f"[MediaPlayer] Nieznany temat wideo '{topic}', używam domyślnego.")
            video_url = self.youtube_links["default_learning"]
        
        print(f"[MediaPlayer] Uruchamiam wideo: {topic}")
        
        # Komenda systemowa dla odtwarzacza MPV
        mpv_command = [
            'mpv', 
            '--fullscreen', 
            '--ontop',               # KLUCZOWE: Wymusza wyświetlanie wideo NAD oknem z uśmiechem (Pygame)
            '--no-terminal',         # Ukrywa teksty diagnostyczne w tle
            '--ytdl-format=bestvideo[height<=720]+bestaudio/best[height<=720]', # Ogranicza YT do 720p (chroni procesor CPU malinki)
            video_url
        ]
        
        # Uruchamiamy jako niezależny proces w systemie operacyjnym
        self.current_process = subprocess.Popen(mpv_command)

    def show_image(self, topic):
        """Wyświetla statyczne zdjęcie z sieci na pełnym ekranie DSI."""
        self._stop_current()
        
        image_url = self.image_links.get(topic)
        if not image_url:
            print(f"[MediaPlayer] Nieznany temat obrazu '{topic}', używam domyślnego.")
            image_url = self.image_links["default_image"]
        
        print(f"[MediaPlayer] Wyświetlam obraz: {topic}")
        
        mpv_command = [
            'mpv', 
            '--fullscreen', 
            '--ontop', 
            '--no-terminal',
            '--image-display-duration=inf', # KLUCZOWE: Zdjęcie nie znika, dopóki nie zostanie wywołane _stop_current()
            image_url
        ]
        
        self.current_process = subprocess.Popen(mpv_command)