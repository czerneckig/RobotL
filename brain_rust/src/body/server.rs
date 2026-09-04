use anyhow::Result;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::net::{UnixListener, UnixStream};
use crate::body::media::MediaPlayer;
use crate::body::neck::NeckController;

#[derive(Debug, Deserialize)]
struct IncomingMessage {
    #[serde(rename = "type")]
    msg_type: String,
    #[serde(default)]
    id: Option<String>,
    #[serde(default)]
    action: Option<String>,
    #[serde(default)]
    params: Option<Value>,
    #[serde(default)]
    val: Option<f32>,
}

#[derive(Debug, Serialize)]
struct OutgoingResponse {
    #[serde(rename = "type")]
    msg_type: &'static str,
    id: String,
    success: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    result: Option<Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    error: Option<String>,
}

pub struct BodyServer {
    socket_path: String,
    neck: Arc<NeckController>,
    media: Arc<MediaPlayer>,
    running: Arc<AtomicBool>,
}

impl BodyServer {
    pub fn new(socket_path: String, neck: Arc<NeckController>, media: Arc<MediaPlayer>) -> Self {
        Self {
            socket_path,
            neck,
            media,
            running: Arc::new(AtomicBool::new(true)),
        }
    }

    pub async fn start(&self) -> Result<()> {
        let _ = tokio::fs::remove_file(&self.socket_path).await;
        let listener = UnixListener::bind(&self.socket_path)?;
        println!("[Body Server] Serwer nasłuchuje na gnieździe {}", self.socket_path);

        while self.running.load(Ordering::SeqCst) {
            match listener.accept().await {
                Ok((stream, _)) => {
                    let neck = Arc::clone(&self.neck);
                    let media = Arc::clone(&self.media);
                    let running = Arc::clone(&self.running);
                    tokio::spawn(async move {
                        Self::handle_client(stream, neck, media, running).await;
                    });
                }
                Err(e) => {
                    eprintln!("[Body Server] Błąd accept: {}", e);
                }
            }
        }

        let _ = tokio::fs::remove_file(&self.socket_path).await;
        Ok(())
    }

    async fn handle_client(
        stream: UnixStream,
        neck: Arc<NeckController>,
        media: Arc<MediaPlayer>,
        running: Arc<AtomicBool>,
    ) {
        let (reader, mut writer) = stream.into_split();
        let mut buf_reader = BufReader::new(reader);
        let mut line = String::new();

        while let Ok(n) = buf_reader.read_line(&mut line).await {
            if n == 0 {
                break;
            }

            let trimmed = line.trim();
            if !trimmed.is_empty() {
                if let Ok(msg) = serde_json::from_str::<IncomingMessage>(trimmed) {
                    match msg.msg_type.as_str() {
                        "lip_sync" => {
                            if let Some(_openness) = msg.val {
                                // Szybka ścieżka do odświeżania ust
                            }
                        }
                        "cmd" => {
                            let cmd_id = msg.id.unwrap_or_default();
                            let action = msg.action.unwrap_or_default();
                            let params = msg.params.unwrap_or(json!({}));

                            let res = Self::dispatch_command(&action, params, &neck, &media, &running).await;
                            let resp = match res {
                                Ok(val) => OutgoingResponse {
                                    msg_type: "res",
                                    id: cmd_id,
                                    success: true,
                                    result: Some(val),
                                    error: None,
                                },
                                Err(e) => OutgoingResponse {
                                    msg_type: "res",
                                    id: cmd_id,
                                    success: false,
                                    result: None,
                                    error: Some(e.to_string()),
                                },
                            };

                            if let Ok(resp_json) = serde_json::to_string(&resp) {
                                let _ = writer.write_all(format!("{}\n", resp_json).as_bytes()).await;
                            }
                        }
                        _ => {}
                    }
                }
            }
            line.clear();
        }
    }

    async fn dispatch_command(
        action: &str,
        params: Value,
        neck: &NeckController,
        media: &MediaPlayer,
        _running: &AtomicBool,
    ) -> Result<Value> {
        match action {
            "move_head" => {
                let dir = params.get("direction").and_then(|d| d.as_str()).unwrap_or("center");
                let amount = params.get("amount").and_then(|a| a.as_i64()).map(|a| a as i32);

                let res = match dir {
                    "nod" => neck.nod(),
                    "shake" => neck.shake(),
                    other => neck.move_head(other, amount),
                };
                Ok(res)
            }
            "play_video" => {
                let topic = params.get("topic").and_then(|t| t.as_str()).unwrap_or("default_learning");
                let url = media.play_video(topic)?;
                Ok(json!({"status": "success", "url": url}))
            }
            "show_image" => {
                let topic = params.get("topic").and_then(|t| t.as_str()).unwrap_or("default_image");
                let url = media.get_image_url(topic);
                Ok(json!({"status": "success", "image": url}))
            }
            "hide_media" => {
                media.stop();
                Ok(json!({"status": "success", "message": "Media zatrzymane"}))
            }
            "system_control" => {
                let act = params.get("action").and_then(|a| a.as_str()).unwrap_or("");
                match act {
                    "stop_app" => {
                        println!("[Body] Żądanie zatrzymania aplikacji (stop_app)...");
                        tokio::spawn(async {
                            tokio::time::sleep(tokio::time::Duration::from_secs(3)).await;
                            std::process::exit(0);
                        });
                        Ok(json!({"status": "success", "message": "Zamykanie aplikacji"}))
                    }
                    "shutdown_os" => {
                        println!("[Body] Żądanie wyłączenia systemu (shutdown_os)...");
                        tokio::spawn(async {
                            tokio::time::sleep(tokio::time::Duration::from_secs(3)).await;
                            let _ = std::process::Command::new("sudo").arg("shutdown").arg("now").spawn();
                        });
                        Ok(json!({"status": "success", "message": "Wyłączanie systemu"}))
                    }
                    other => anyhow::bail!("Nieznana akcja system_control: {}", other),
                }
            }
            "ping" => Ok(json!({"status": "ok", "service": "body_rust"})),
            other => anyhow::bail!("Nieznana komenda: {}", other),
        }
    }
}
