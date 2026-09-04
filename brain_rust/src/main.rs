mod audio;
mod body;
mod config;
mod gemini;
mod ipc;
mod pipeline;
mod stt;
mod tts;

use clap::Parser;
use config::Config;
use pipeline::BrainPipeline;

#[derive(Parser, Debug)]
#[command(name = "robotl")]
#[command(about = "RobotL - Autonomiczny Robot Edukacyjny w Rust", long_about = None)]
struct Args {
    #[arg(long, help = "Uruchom tylko moduł Brain (AI, Whisper, Gemini, TTS)")]
    brain_only: bool,

    #[arg(long, help = "Uruchom tylko moduł Body (Serwer IPC, Serwa, Media)")]
    body_only: bool,

    #[arg(long, help = "Uruchom pełny system (Body + Brain w jednym procesie/wątkach)")]
    full: bool,
}

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    let args = Args::parse();
    let config = Config::from_env()?;

    if args.body_only {
        body::run_body(config.ipc_socket_path).await?;
        return Ok(());
    }

    if args.full {
        let sock_path = config.ipc_socket_path.clone();
        tokio::spawn(async move {
            if let Err(e) = body::run_body(sock_path).await {
                eprintln!("[Body] Błąd działania Body: {}", e);
            }
        });

        // Poczekaj chwilę na uruchomienie serwera IPC Body
        tokio::time::sleep(tokio::time::Duration::from_millis(500)).await;

        let mut brain = BrainPipeline::init(config).await?;
        brain.run().await?;
        return Ok(());
    }

    // Domyślnie lub z flagą --brain-only:
    let mut brain = BrainPipeline::init(config).await?;
    brain.run().await?;

    Ok(())
}
