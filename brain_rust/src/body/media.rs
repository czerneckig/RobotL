use anyhow::Result;
use std::collections::HashMap;
use std::process::{Child, Command};
use std::sync::{Arc, Mutex};

pub struct MediaPlayer {
    current_process: Arc<Mutex<Option<Child>>>,
    youtube_links: HashMap<String, String>,
    image_links: HashMap<String, String>,
}

impl MediaPlayer {
    pub fn new() -> Self {
        let mut youtube_links = HashMap::new();
        youtube_links.insert("excavator".to_string(), "https://www.youtube.com/watch?v=Oj9l7go4RO4".to_string());
        youtube_links.insert("train".to_string(), "https://www.youtube.com/watch?v=JCwgWBBFDU4".to_string());
        youtube_links.insert("dog".to_string(), "https://www.youtube.com/watch?v=hWlh8JHElmE".to_string());
        youtube_links.insert("cat".to_string(), "https://www.youtube.com/watch?v=3URtTIdnXIk".to_string());
        youtube_links.insert("car".to_string(), "https://www.youtube.com/watch?v=tQ3eTieZi9o".to_string());
        youtube_links.insert("auto".to_string(), "https://www.youtube.com/watch?v=tQ3eTieZi9o".to_string());
        youtube_links.insert("vehicle".to_string(), "https://www.youtube.com/watch?v=tQ3eTieZi9o".to_string());
        youtube_links.insert("space".to_string(), "https://www.youtube.com/watch?v=libKVRa01L8".to_string());
        youtube_links.insert("default_learning".to_string(), "https://www.youtube.com/watch?v=8irSFvoyLHQ".to_string());

        let mut image_links = HashMap::new();
        image_links.insert("apple".to_string(), "https://images.unsplash.com/photo-1560806887-1e4cd0b6cbd6?w=800".to_string());
        image_links.insert("cat".to_string(), "https://images.unsplash.com/photo-1514888286974-6c03e2ca1dba?w=800".to_string());
        image_links.insert("dog".to_string(), "https://images.unsplash.com/photo-1543466835-00a7907e9de1?w=800".to_string());
        image_links.insert("car".to_string(), "https://images.unsplash.com/photo-1503376780353-7e6692767b70?w=800".to_string());
        image_links.insert("auto".to_string(), "https://images.unsplash.com/photo-1503376780353-7e6692767b70?w=800".to_string());
        image_links.insert("vehicle".to_string(), "https://images.unsplash.com/photo-1503376780353-7e6692767b70?w=800".to_string());
        image_links.insert("sun".to_string(), "https://images.unsplash.com/photo-1534447677768-be436bb09401?w=800".to_string());
        image_links.insert("fireman".to_string(), "https://images.unsplash.com/photo-1583863788434-e58a36330cf0?w=800".to_string());
        image_links.insert("firefighter".to_string(), "https://images.unsplash.com/photo-1583863788434-e58a36330cf0?w=800".to_string());
        image_links.insert("train".to_string(), "https://images.unsplash.com/photo-1474487548417-781cb71495f3?w=800".to_string());
        image_links.insert("tree".to_string(), "https://images.unsplash.com/photo-1502082553048-f009c37129b9?w=800".to_string());
        image_links.insert("excavator".to_string(), "https://images.unsplash.com/photo-1581094288338-2314dddb7ece?w=800".to_string());
        image_links.insert("default_image".to_string(), "robot.jpeg".to_string());

        Self {
            current_process: Arc::new(Mutex::new(None)),
            youtube_links,
            image_links,
        }
    }

    pub fn stop(&self) {
        let mut lock = self.current_process.lock().unwrap();
        if let Some(ref mut child) = *lock {
            let _ = child.kill();
            let _ = child.wait();
        }
        *lock = None;
    }

    pub fn play_video(&self, topic: &str) -> Result<String> {
        self.stop();

        let clean_topic = topic.trim().to_lowercase();
        let url = if clean_topic.starts_with("http://") || clean_topic.starts_with("https://") {
            clean_topic
        } else {
            self.youtube_links.get(&clean_topic)
                .cloned()
                .unwrap_or_else(|| self.youtube_links["default_learning"].clone())
        };

        println!("[MediaPlayer] Uruchamianie mpv z URL: {}", url);

        let child = Command::new("mpv")
            .arg("--fullscreen")
            .arg("--no-terminal")
            .arg("--ytdl-raw-options=extractor-args=youtube:player_client=android")
            .arg("--ytdl-format=bestvideo[height<=720]+bestaudio/best[height<=720]")
            .arg(&url)
            .spawn()?;

        let proc_arc = Arc::clone(&self.current_process);
        *proc_arc.lock().unwrap() = Some(child);

        // Wątek czuwający
        std::thread::spawn(move || {
            loop {
                std::thread::sleep(std::time::Duration::from_millis(500));
                let mut lock = proc_arc.lock().unwrap();
                if let Some(ref mut c) = *lock {
                    if let Ok(Some(_)) = c.try_wait() {
                        *lock = None;
                        println!("[MediaPlayer] Wideo zakończone.");
                        break;
                    }
                } else {
                    break;
                }
            }
        });

        Ok(url)
    }

    pub fn get_image_url(&self, topic: &str) -> String {
        let clean = topic.trim().to_lowercase();
        if clean.starts_with("http://") || clean.starts_with("https://") || std::path::Path::new(&clean).exists() {
            clean
        } else {
            self.image_links.get(&clean)
                .cloned()
                .unwrap_or_else(|| self.image_links["default_image"].clone())
        }
    }
}
