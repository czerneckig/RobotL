use anyhow::{Context, Result};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::HashMap;
use std::sync::Arc;
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::net::unix::{OwnedReadHalf, OwnedWriteHalf};
use tokio::net::UnixStream;
use tokio::sync::{mpsc, oneshot, Mutex};
use uuid::Uuid;

#[allow(dead_code)]
#[derive(Debug, Serialize, Deserialize)]
pub struct LipSyncMessage {
    #[serde(rename = "type")]
    pub msg_type: String,
    pub val: f32,
}

#[derive(Debug, Serialize, Deserialize)]
pub struct CommandMessage {
    #[serde(rename = "type")]
    pub msg_type: String,
    pub id: String,
    pub action: String,
    pub params: Value,
}

#[derive(Debug, Serialize, Deserialize)]
pub struct ResponseMessage {
    #[serde(rename = "type")]
    pub msg_type: String,
    pub id: Option<String>,
    pub success: bool,
    #[serde(default)]
    pub result: Option<Value>,
    #[serde(default)]
    pub error: Option<String>,
}

#[derive(Clone)]
pub struct BodyClient {
    writer_tx: mpsc::UnboundedSender<String>,
    pending: Arc<Mutex<HashMap<String, oneshot::Sender<Result<Value>>>>>,
}

impl BodyClient {
    pub async fn connect(socket_path: &str) -> Result<Self> {
        let stream = UnixStream::connect(socket_path)
            .await
            .with_context(|| format!("Nie można połączyć z gniazdem IPC Body: {}", socket_path))?;

        let (reader, writer) = stream.into_split();
        let (writer_tx, writer_rx) = mpsc::unbounded_channel::<String>();
        let pending = Arc::new(Mutex::new(HashMap::<String, oneshot::Sender<Result<Value>>>::new()));

        // Wątek piszący do gniazda UNIX
        tokio::spawn(Self::writer_loop(writer, writer_rx));

        // Wątek czytający odpowiedzi z gniazda UNIX
        tokio::spawn(Self::reader_loop(reader, Arc::clone(&pending)));

        println!("[IPC Client] Połączono z serwisem Body na {}", socket_path);
        Ok(Self { writer_tx, pending })
    }

    pub fn send_lip_sync(&self, openness: f32) {
        let msg = serde_json::json!({
            "type": "lip_sync",
            "val": (openness * 1000.0).round() / 1000.0
        });
        let _ = self.writer_tx.send(format!("{}\n", msg));
    }

    pub async fn execute_command(&self, action: &str, params: Value) -> Result<Value> {
        let cmd_id = Uuid::new_v4().to_string();
        let (tx, rx) = oneshot::channel();

        {
            let mut pending = self.pending.lock().await;
            pending.insert(cmd_id.clone(), tx);
        }

        let cmd = CommandMessage {
            msg_type: "cmd".to_string(),
            id: cmd_id.clone(),
            action: action.to_string(),
            params,
        };

        let json_str = serde_json::to_string(&cmd)?;
        self.writer_tx.send(format!("{}\n", json_str))
            .map_err(|_| anyhow::anyhow!("Błąd wysyłania komendy do kolejki IPC"))?;

        // Limit czasu 6 sekund na odpowiedź
        match tokio::time::timeout(tokio::time::Duration::from_secs(6), rx).await {
            Ok(Ok(res)) => res,
            Ok(Err(_)) => {
                self.pending.lock().await.remove(&cmd_id);
                anyhow::bail!("Połączenie IPC zostało przerwane");
            }
            Err(_) => {
                self.pending.lock().await.remove(&cmd_id);
                anyhow::bail!("Timeout odpowiedzi od Body dla akcji '{}'", action);
            }
        }
    }

    async fn writer_loop(mut writer: OwnedWriteHalf, mut rx: mpsc::UnboundedReceiver<String>) {
        while let Some(msg) = rx.recv().await {
            if let Err(e) = writer.write_all(msg.as_bytes()).await {
                eprintln!("[IPC Client] Błąd zapisu do gniazda: {}", e);
                break;
            }
        }
    }

    async fn reader_loop(
        reader: OwnedReadHalf,
        pending: Arc<Mutex<HashMap<String, oneshot::Sender<Result<Value>>>>>,
    ) {
        let mut buf_reader = BufReader::new(reader);
        let mut line = String::new();

        while let Ok(n) = buf_reader.read_line(&mut line).await {
            if n == 0 {
                break; // Gniazdo zamknięte
            }

            let trimmed = line.trim();
            if !trimmed.is_empty() {
                if let Ok(res) = serde_json::from_str::<ResponseMessage>(trimmed) {
                    if res.msg_type == "res" {
                        if let Some(id) = res.id {
                            let mut map = pending.lock().await;
                            if let Some(sender) = map.remove(&id) {
                                if res.success {
                                    let result = res.result.unwrap_or(serde_json::json!({"status": "success"}));
                                    let _ = sender.send(Ok(result));
                                } else {
                                    let err_msg = res.error.unwrap_or_else(|| "Nieznany błąd Body".to_string());
                                    let _ = sender.send(Err(anyhow::anyhow!(err_msg)));
                                }
                            }
                        }
                    }
                }
            }
            line.clear();
        }
        eprintln!("[IPC Client] Połączenie z Body zostało zakończone.");
    }
}
