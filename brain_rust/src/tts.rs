use anyhow::{Context, Result};
use std::path::PathBuf;
use std::process::Stdio;
use tokio::io::AsyncWriteExt;
use tokio::process::Command;

pub struct AudioData {
    pub samples: Vec<i16>,
    pub sample_rate: u32,
}

pub trait TtsEngine: Send + Sync {
    fn synthesize(&self, text: &str) -> std::pin::Pin<Box<dyn std::future::Future<Output = Result<AudioData>> + Send>>;
}

/// Syntezator mowy Piper (100% lokalny ONNX, bardzo szybki na Raspberry Pi)
pub struct PiperTts {
    piper_bin: PathBuf,
    model_path: PathBuf,
    sample_rate: u32,
}

impl PiperTts {
    pub fn new(model_path: PathBuf) -> Self {
        let piper_bin = PathBuf::from("/home/czerneckig/RobotL/venv/bin/piper");
        Self {
            piper_bin,
            model_path,
            sample_rate: 22050,
        }
    }
}

impl TtsEngine for PiperTts {
    fn synthesize(&self, text: &str) -> std::pin::Pin<Box<dyn std::future::Future<Output = Result<AudioData>> + Send>> {
        let piper_bin = self.piper_bin.clone();
        let model_path = self.model_path.clone();
        let sample_rate = self.sample_rate;
        let text = text.to_string();

        Box::pin(async move {
            let mut child = Command::new(&piper_bin)
                .arg("-m")
                .arg(&model_path)
                .arg("--output-raw")
                .stdin(Stdio::piped())
                .stdout(Stdio::piped())
                .stderr(Stdio::null())
                .spawn()
                .with_context(|| format!("Nie można uruchomić Piper TTS: {:?}", piper_bin))?;

            if let Some(mut stdin) = child.stdin.take() {
                stdin.write_all(format!("{}\n", text).as_bytes()).await?;
            }

            let output = child.wait_with_output().await?;
            if !output.status.success() {
                anyhow::bail!("Piper TTS zakończył się błędem");
            }

            let raw_bytes = output.stdout;
            let mut samples = Vec::with_capacity(raw_bytes.len() / 2);
            for chunk in raw_bytes.chunks_exact(2) {
                let sample = i16::from_le_bytes([chunk[0], chunk[1]]);
                samples.push(sample);
            }

            Ok(AudioData { samples, sample_rate })
        })
    }
}

/// Syntezator mowy Edge-TTS (Microsoft Azure Neural - niesamowicie naturalny głos studyjny)
pub struct EdgeTts {
    voice_pl: String,
    voice_en: String,
    edge_bin: PathBuf,
}

impl EdgeTts {
    pub fn new() -> Self {
        Self {
            voice_pl: "pl-PL-MarekNeural".to_string(), // Ciepły, naturalny polski głos
            voice_en: "en-US-GuyNeural".to_string(),    // Naturalny angielski głos
            edge_bin: PathBuf::from("/home/czerneckig/RobotL/venv/bin/edge-tts"),
        }
    }

    fn detect_voice<'a>(&'a self, text: &str) -> &'a str {
        // Jeśli tekst zawiera polskie znaki diakrytyczne lub typowe słowa, użyj głosu polskiego
        let has_polish = text.chars().any(|c| "ąćęłńóśźżĄĆĘŁŃÓŚŹŻ".contains(c));
        if has_polish {
            &self.voice_pl
        } else {
            &self.voice_en
        }
    }
}

impl TtsEngine for EdgeTts {
    fn synthesize(&self, text: &str) -> std::pin::Pin<Box<dyn std::future::Future<Output = Result<AudioData>> + Send>> {
        let voice = self.detect_voice(text).to_string();
        let edge_bin = self.edge_bin.clone();
        let text = text.to_string();

        Box::pin(async move {
            let temp_file = format!("/tmp/edge_tts_{}.wav", uuid::Uuid::new_v4());

            let status = Command::new(&edge_bin)
                .arg("--text")
                .arg(&text)
                .arg("--voice")
                .arg(&voice)
                .arg("--write-media")
                .arg(&temp_file)
                .status()
                .await
                .with_context(|| format!("Nie można uruchomić edge-tts: {:?}", edge_bin))?;

            if !status.success() {
                anyhow::bail!("Edge-TTS zakończył się błędem");
            }

            // Otwórz wygenerowany plik WAV za pomocą hound
            let reader = hound::WavReader::open(&temp_file)
                .context("Błąd otwierania pliku wyjściowego WAV z Edge-TTS")?;
            let spec = reader.spec();
            let sample_rate = spec.sample_rate;

            let samples: Vec<i16> = reader.into_samples::<i16>()
                .filter_map(|s| s.ok())
                .collect();

            // Usuń plik tymczasowy
            let _ = tokio::fs::remove_file(&temp_file).await;

            Ok(AudioData { samples, sample_rate })
        })
    }
}
