# media/media_player.py
import os
import subprocess
import sys
import threading

# Upewnij się, że katalog bin środowiska wirtualnego jest w PATH (dla yt-dlp)
venv_bin = os.path.dirname(sys.executable)
if venv_bin and venv_bin not in os.environ.get("PATH", ""):
    os.environ["PATH"] = venv_bin + os.pathsep + os.environ.get("PATH", "")

class MediaPlayer:
    def __init__(self, virtual_mouth_instance=None):
        self.virtual_mouth = virtual_mouth_instance
        self.current_process = None
        self._watcher_thread = None
        self._lock = threading.Lock()
        
        # --- BAZA FILMÓW (ZWERYFIKOWANE LINKI YOUTUBE) ---
        self.youtube_links = {
            "excavator": "https://www.youtube.com/watch?v=Oj9l7go4RO4",
            "train": "https://www.youtube.com/watch?v=JCwgWBBFDU4",
            "dog": "https://www.youtube.com/watch?v=hWlh8JHElmE",
            "cat": "https://www.youtube.com/watch?v=3URtTIdnXIk",
            "car": "https://www.youtube.com/watch?v=tQ3eTieZi9o",
            "auto": "https://www.youtube.com/watch?v=tQ3eTieZi9o",
            "vehicle": "https://www.youtube.com/watch?v=tQ3eTieZi9o",
            "space": "https://www.youtube.com/watch?v=libKVRa01L8",
            "default_learning": "https://www.youtube.com/watch?v=8irSFvoyLHQ"
        }
        
        # --- BAZA ZDJĘĆ (LINKI BEZPOŚREDNIE) ---
        self.image_links = {
            "apple": "https://images.unsplash.com/photo-1560806887-1e4cd0b6cbd6?w=800",
            "cat": "https://images.unsplash.com/photo-1514888286974-6c03e2ca1dba?w=800",
            "dog": "https://images.unsplash.com/photo-1543466835-00a7907e9de1?w=800",
            "car": "https://images.unsplash.com/photo-1503376780353-7e6692767b70?w=800",
            "auto": "https://images.unsplash.com/photo-1503376780353-7e6692767b70?w=800",
            "vehicle": "https://images.unsplash.com/photo-1503376780353-7e6692767b70?w=800",
            "sun": "https://images.unsplash.com/photo-1534447677768-be436bb09401?w=800",
            "fireman": "https://images.unsplash.com/photo-1583863788434-e58a36330cf0?w=800",
            "firefighter": "https://images.unsplash.com/photo-1583863788434-e58a36330cf0?w=800",
            "train": "https://images.unsplash.com/photo-1474487548417-781cb71495f3?w=800",
            "tree": "https://images.unsplash.com/photo-1502082553048-f009c37129b9?w=800",
            "excavator": "https://images.unsplash.com/photo-1581094288338-2314dddb7ece?w=800",
            "default_image": "robot.jpeg"
        }

    def set_virtual_mouth(self, virtual_mouth_instance):
        self.virtual_mouth = virtual_mouth_instance

    def _stop_video_process(self):
        """Zatrzymuje proces mpv, jeśli jest aktywny."""
        with self._lock:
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
        """Zatrzymuje odtwarzanie filmu/zdjęcia i przywraca usta na ekranie."""
        self._stop_video_process()
        if self.virtual_mouth:
            self.virtual_mouth.clear_image()
            self.virtual_mouth.resume()

    def play_video(self, topic):
        """Odtwarza film z YouTube. Po zakończeniu filmu automatycznie przywraca usta."""
        # Zatrzymaj poprzednie media
        self.stop()

        # Rozpoznaj temat lub bezpośredni link
        if topic.startswith("http://") or topic.startswith("https://"):
            video_url = topic
        else:
            clean_topic = topic.lower().strip()
            video_url = self.youtube_links.get(clean_topic)
            if not video_url:
                print(f"[MediaPlayer] Nieznany temat wideo '{topic}', używam domyślnego.")
                video_url = self.youtube_links["default_learning"]

        print(f"[MediaPlayer] Uruchamiam wideo: {topic} ({video_url})")

        # Zwolnij ekran KMSDRM dla mpv
        if self.virtual_mouth:
            self.virtual_mouth.pause()

        mpv_command = [
            'mpv',
            '--fullscreen',
            '--no-terminal',
            '--ytdl-raw-options=extractor-args=youtube:player_client=android',
            '--ytdl-format=bestvideo[height<=720]+bestaudio/best[height<=720]',
            video_url
        ]

        try:
            self.current_process = subprocess.Popen(mpv_command)

            # Wątek monitorujący — po zakończeniu filmu (lub zabiciu procesu) przywraca usta
            def _watch_video(proc):
                proc.wait()
                with self._lock:
                    if self.current_process == proc:
                        self.current_process = None
                print("[MediaPlayer] Film zakończony — przywracanie widoku ust")
                if self.virtual_mouth:
                    self.virtual_mouth.resume()

            self._watcher_thread = threading.Thread(target=_watch_video, args=(self.current_process,), daemon=True)
            self._watcher_thread.start()
        except Exception as e:
            print(f"[MediaPlayer] Błąd uruchamiania mpv: {e}")
            if self.virtual_mouth:
                self.virtual_mouth.resume()

    def show_image(self, topic, duration=20.0):
        """Wyświetla zdjęcie na ekranie przez 20 sekund, po czym automatycznie wraca do ust."""
        # Zatrzymaj ewentualne wideo
        self._stop_video_process()

        if topic.startswith("http://") or topic.startswith("https://") or os.path.exists(topic):
            image_url = topic
        else:
            clean_topic = topic.lower().strip()
            image_url = self.image_links.get(clean_topic)
            if not image_url:
                print(f"[MediaPlayer] Nieznany temat obrazu '{topic}', używam domyślnego.")
                image_url = self.image_links["default_image"]

        print(f"[MediaPlayer] Wyświetlam obraz: {topic} przez {duration}s")

        if self.virtual_mouth:
            self.virtual_mouth.resume()  # Upewnij się, że Pygame działa
            self.virtual_mouth.show_image(image_url, duration=duration)