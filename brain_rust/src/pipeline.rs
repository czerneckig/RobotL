use anyhow::Result;
use std::sync::Arc;
use tokio::sync::mpsc;
use crate::audio::{AudioPlayer, AudioRecorder};
use crate::config::Config;
use crate::gemini::GeminiClient;
use crate::ipc::BodyClient;
use crate::stt::WhisperStt;
use crate::tts::{EdgeTts, PiperTts, TtsEngine};

pub struct BrainPipeline {
    config: Config,
    body: Arc<BodyClient>,
    gemini: GeminiClient,
    stt: WhisperStt,
    tts: Box<dyn TtsEngine>,
}

impl BrainPipeline {
    pub async fn init(config: Config) -> Result<Self> {
        let body_client = BodyClient::connect(&config.ipc_socket_path)
            .await
            .unwrap_or_else(|e| {
                eprintln!("[Brain] Ostrzeżenie: Serwis Body nie jest dostępny ({}) - tryb autonomiczny", e);
                // Tworzymy atrapę lub czekamy
                panic!("Wymagane połączenie z serwisem Body");
            });

        let body = Arc::new(body_client);
        let gemini = GeminiClient::new(config.gemini_api_key.clone(), config.gemini_model.clone());
        let stt = WhisperStt::new(config.whisper_model.clone(), config.whisper_language.clone());

        let tts: Box<dyn TtsEngine> = if config.tts_engine.to_lowercase() == "piper" {
            println!("[Brain] Używam lokalnego silnika syntezy: Piper TTS");
            Box::new(PiperTts::new(config.piper_model_path.clone()))
        } else {
            println!("[Brain] Używam silnika syntezy wysokiej jakości: Edge-TTS (Azure Neural)");
            Box::new(EdgeTts::new())
        };

        Ok(Self {
            config,
            body,
            gemini,
            stt,
            tts,
        })
    }

    pub async fn run(&mut self) -> Result<()> {
        println!("\n==================================================================");
        println!("  🟢 Robotek AI (Rust Pipeline + Whisper + Gemini + TTS) gotowy!");
        println!("==================================================================\n");

        // Powitanie na start
        println!("[Brain] Generowanie powitania...");
        let welcome_prompt = "Przedstaw się krótko użytkownikowi po polsku i po angielsku. Powiedz wyraźnie, że nazywasz się Robotek i jesteś nauczycielem języka angielskiego.";
        if let Ok(welcome_text) = self.gemini.chat(welcome_prompt, &self.body).await {
            println!("[Robotek]: {}", welcome_text);
            if let Ok(audio) = self.tts.synthesize(&welcome_text).await {
                let _ = AudioPlayer::play_and_lip_sync(audio.samples, audio.sample_rate, Arc::clone(&self.body)).await;
            }
        }

        // Kanał zbierający próbki audio z mikrofonu
        let (mic_tx, mut mic_rx) = mpsc::unbounded_channel::<i16>();
        let _recorder = AudioRecorder::start(self.config.audio_in_sample_rate, mic_tx)?;

        println!("[Brain] Nasłuchiwanie mikrofonu (powiedz coś)...");

        let mut buffer: Vec<i16> = Vec::new();
        let mut is_speaking = false;
        let mut silence_counter = 0;
        let speech_threshold = 450; // Próg energii (VAD)
        let silence_frames_needed = 25; // ~500ms ciszy przy oknie 320 próbek (20ms)

        let mut window: Vec<i16> = Vec::with_capacity(320);

        while let Some(sample) = mic_rx.recv().await {
            window.push(sample);

            if window.len() >= 320 {
                // Oblicz energię okna 20ms
                let sum_abs: i64 = window.iter().map(|&s| s.abs() as i64).sum();
                let energy = (sum_abs / window.len() as i64) as i32;

                if energy > speech_threshold {
                    if !is_speaking {
                        is_speaking = true;
                        println!("[VAD] Wykryto mowę...");
                        let body_clone = Arc::clone(&self.body);
                        tokio::spawn(async move {
                            let _ = body_clone.execute_command("hide_media", serde_json::json!({})).await;
                        });
                    }
                    silence_counter = 0;
                    buffer.extend_from_slice(&window);
                } else if is_speaking {
                    buffer.extend_from_slice(&window);
                    silence_counter += 1;

                    if silence_counter > silence_frames_needed {
                        is_speaking = false;
                        println!("[VAD] Koniec wypowiedzi. Długość bufora: {} próbek (~{:.1}s)",
                            buffer.len(), buffer.len() as f32 / 16000.0);

                        let samples_to_transcribe = std::mem::take(&mut buffer);

                        // Przetwórz wypowiedź
                        self.process_utterance(samples_to_transcribe).await;
                        println!("[Brain] Czekam na kolejną wypowiedź...");
                    }
                }

                window.clear();
            }
        }

        Ok(())
    }

    async fn process_utterance(&mut self, samples: Vec<i16>) {
        println!("[STT] Transkrypcja Whisper...");
        match self.stt.transcribe(&samples).await {
            Ok(user_text) if !user_text.trim().is_empty() => {
                println!("[Użytkownik]: \"{}\"", user_text);

                // Zapytaj Gemini
                match self.gemini.chat(&user_text, &self.body).await {
                    Ok(bot_reply) if !bot_reply.trim().is_empty() => {
                        println!("[Robotek]: \"{}\"", bot_reply);

                        // Synteza TTS
                        match self.tts.synthesize(&bot_reply).await {
                            Ok(audio) => {
                                let _ = AudioPlayer::play_and_lip_sync(
                                    audio.samples,
                                    audio.sample_rate,
                                    Arc::clone(&self.body),
                                ).await;
                            }
                            Err(e) => eprintln!("[TTS] Błąd syntezy mowy: {}", e),
                        }
                    }
                    Ok(_) => {}
                    Err(e) => eprintln!("[Gemini] Błąd generowania odpowiedzi: {}", e),
                }
            }
            Ok(_) => {
                println!("[STT] Cisza lub niezrozumiały dźwięk.");
            }
            Err(e) => {
                eprintln!("[STT] Błąd transkrypcji: {}", e);
            }
        }
    }
}
