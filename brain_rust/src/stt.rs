use anyhow::{Context, Result};
use std::path::PathBuf;
use tokio::process::Command;

pub struct WhisperStt {
    model_name: String,
    language: String,
    python_bin: PathBuf,
}

impl WhisperStt {
    pub fn new(model_name: String, language: String) -> Self {
        Self {
            model_name,
            language,
            python_bin: PathBuf::from("/home/czerneckig/RobotL/venv/bin/python3"),
        }
    }

    /// Transkrybuje bufor próbek audio 16kHz mono do tekstu za pomocą Whisper
    pub async fn transcribe(&self, samples: &[i16]) -> Result<String> {
        if samples.len() < 16000 * 0.3 as usize {
            // Zbyt krótki fragment dźwięku (< 300 ms)
            return Ok(String::new());
        }

        let temp_wav = format!("/tmp/whisper_in_{}.wav", uuid::Uuid::new_v4());

        // Zapisz próbki jako WAV 16kHz 16-bit mono
        let spec = hound::WavSpec {
            channels: 1,
            sample_rate: 16000,
            bits_per_sample: 16,
            sample_format: hound::SampleFormat::Int,
        };

        {
            let mut writer = hound::WavWriter::create(&temp_wav, spec)
                .context("Nie można utworzyć tymczasowego pliku WAV")?;
            for &sample in samples {
                writer.write_sample(sample)?;
            }
            writer.finalize()?;
        }

        // Uruchom transkrypcję przez faster-whisper
        let py_script = format!(
            "from faster_whisper import WhisperModel; \
            model = WhisperModel('{}', device='cpu', compute_type='int8'); \
            segments, _ = model.transcribe('{}', language='{}'); \
            print(' '.join(s.text for s in segments).strip())",
            self.model_name, temp_wav, self.language
        );

        let output = Command::new(&self.python_bin)
            .arg("-c")
            .arg(&py_script)
            .output()
            .await
            .context("Błąd wykonania skryptu Whisper")?;

        let _ = tokio::fs::remove_file(&temp_wav).await;

        if output.status.success() {
            let text = String::from_utf8_lossy(&output.stdout).trim().to_string();
            Ok(text)
        } else {
            let err = String::from_utf8_lossy(&output.stderr);
            anyhow::bail!("Błąd transkrypcji Whisper: {}", err);
        }
    }
}
