use std::env;
use std::path::PathBuf;

#[allow(dead_code)]
#[derive(Clone, Debug)]
pub struct Config {
    pub gemini_api_key: String,
    pub gemini_model: String,
    pub voice_id: String,
    pub ipc_socket_path: String,
    pub audio_in_sample_rate: u32,
    pub audio_out_sample_rate: u32,
    pub piper_model_path: PathBuf,
    pub tts_engine: String,
    pub whisper_model: String,
    pub whisper_language: String,
}

impl Config {
    pub fn from_env() -> anyhow::Result<Self> {
        // Spróbuj załadować .env z katalogu nadrzędnego lub bieżącego
        let _ = dotenvy::dotenv();
        let _ = dotenvy::from_filename("../.env");

        let gemini_api_key = env::var("GEMINI_API_KEY")
            .map_err(|_| anyhow::anyhow!("Brak zmiennej GEMINI_API_KEY w środowisku lub .env!"))?;

        let gemini_model = env::var("GEMINI_MODEL").unwrap_or_else(|_| "gemini-2.5-flash".to_string());
        let voice_id = env::var("GEMINI_VOICE_ID").unwrap_or_else(|_| "Puck".to_string());
        let ipc_socket_path = env::var("ROBOT_IPC_SOCKET").unwrap_or_else(|_| "/tmp/robotl_body.sock".to_string());
        let tts_engine = env::var("TTS_ENGINE").unwrap_or_else(|_| "edge".to_string()); // "edge" lub "piper"
        let whisper_model = env::var("WHISPER_MODEL").unwrap_or_else(|_| "base".to_string());
        let whisper_language = env::var("WHISPER_LANGUAGE").unwrap_or_else(|_| "pl".to_string());

        let default_model_path = "/home/czerneckig/RobotL/models/piper/pl_PL-darkman-medium.onnx";
        let piper_model_path = PathBuf::from(env::var("PIPER_MODEL_PATH").unwrap_or_else(|_| default_model_path.to_string()));

        Ok(Self {
            gemini_api_key,
            gemini_model,
            voice_id,
            ipc_socket_path,
            audio_in_sample_rate: 16000,
            audio_out_sample_rate: 22050,
            piper_model_path,
            tts_engine,
            whisper_model,
            whisper_language,
        })
    }
}
