pub mod neck;
pub mod media;
pub mod server;

use std::sync::Arc;
use anyhow::Result;
use neck::{NeckConfig, NeckController};
use media::MediaPlayer;
use server::BodyServer;

pub async fn run_body(socket_path: String) -> Result<()> {
    println!("\n============================================================");
    println!("  🤖 [Body] Uruchamianie Ciała Robota w Rust");
    println!("     • Serwa szyi (PCA9685 I2C 0x7F)");
    println!("     • Odtwarzacz wideo (mpv / YouTube)");
    println!("     • Serwer IPC ({})", socket_path);
    println!("============================================================\n");

    let neck = Arc::new(NeckController::new(NeckConfig::default()));
    let media = Arc::new(MediaPlayer::new());
    let server = BodyServer::new(socket_path, neck, media);

    server.start().await
}
