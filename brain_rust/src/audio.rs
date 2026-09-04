use anyhow::{Context, Result};
use cpal::traits::{DeviceTrait, HostTrait, StreamTrait};
use cpal::{SampleRate, Stream};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use tokio::sync::mpsc;
use crate::ipc::BodyClient;

pub struct AudioRecorder {
    _stream: Stream,
}

impl AudioRecorder {
    pub fn start(sample_rate: u32, tx: mpsc::UnboundedSender<i16>) -> Result<Self> {
        let host = cpal::default_host();
        let device = host
            .default_input_device()
            .context("Nie znaleziono urządzenia wejściowego audio (mikrofon)")?;

        println!("[Audio] Urządzenie nagrywające: {}", device.name().unwrap_or_default());

        let config = cpal::StreamConfig {
            channels: 1,
            sample_rate: SampleRate(sample_rate),
            buffer_size: cpal::BufferSize::Default,
        };

        let err_fn = |err| eprintln!("[Audio] Błąd strumienia nagrywania: {}", err);

        let stream = device.build_input_stream(
            &config,
            move |data: &[f32], _: &_| {
                for &sample in data {
                    let s_i16 = (sample.clamp(-1.0, 1.0) * 32767.0) as i16;
                    let _ = tx.send(s_i16);
                }
            },
            err_fn,
            None,
        )?;

        stream.play()?;
        Ok(Self { _stream: stream })
    }
}

pub struct AudioPlayer;

impl AudioPlayer {
    pub async fn play_and_lip_sync(
        samples: Vec<i16>,
        sample_rate: u32,
        body: Arc<BodyClient>,
    ) -> Result<()> {
        let host = cpal::default_host();
        let device = host
            .default_output_device()
            .context("Nie znaleziono urządzenia wyjściowego audio (głośnik)")?;

        let config = cpal::StreamConfig {
            channels: 1,
            sample_rate: SampleRate(sample_rate),
            buffer_size: cpal::BufferSize::Fixed(1024),
        };

        let samples_arc = Arc::new(samples);
        let sample_idx = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let finished = Arc::new(AtomicBool::new(false));

        let samples_clone = Arc::clone(&samples_arc);
        let idx_clone = Arc::clone(&sample_idx);
        let finished_clone = Arc::clone(&finished);
        let body_clone = Arc::clone(&body);

        let err_fn = |err| eprintln!("[Audio] Błąd odtwarzacza: {}", err);

        let stream = device.build_output_stream(
            &config,
            move |data: &mut [f32], _: &_| {
                let mut sum_sq = 0.0f64;
                let mut count = 0;

                for sample_out in data.iter_mut() {
                    let cur = idx_clone.fetch_add(1, Ordering::SeqCst);
                    if cur < samples_clone.len() {
                        let val_i16 = samples_clone[cur];
                        let val_f32 = val_i16 as f32 / 32768.0;
                        *sample_out = val_f32;
                        sum_sq += (val_i16 as f64) * (val_i16 as f64);
                        count += 1;
                    } else {
                        *sample_out = 0.0;
                        finished_clone.store(true, Ordering::SeqCst);
                    }
                }

                if count > 0 {
                    let rms = (sum_sq / count as f64).sqrt();
                    let openness = ((rms / 1500.0).min(1.0)) as f32;
                    body_clone.send_lip_sync(openness);
                }
            },
            err_fn,
            None,
        )?;

        stream.play()?;

        // Czekaj na zakończenie odtwarzania
        while !finished.load(Ordering::SeqCst) {
            tokio::time::sleep(tokio::time::Duration::from_millis(20)).await;
        }

        // Dodatkowe 100ms na opróżnienie buforów sprzętowych ALSA
        tokio::time::sleep(tokio::time::Duration::from_millis(100)).await;
        body.send_lip_sync(0.0);

        Ok(())
    }
}
