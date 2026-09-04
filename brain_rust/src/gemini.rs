use crate::ipc::BodyClient;
use anyhow::{Context, Result};
use reqwest::Client;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

pub const SYSTEM_PROMPT: &str = "\
You are a friendly, patient, and enthusiastic English teacher for kids. \
Your name is Robotek. \
At the beginning of the conversation, you MUST introduce yourself first by telling the user that your name is Robotek. \
LANGUAGE & BILINGUAL INSTRUCTIONS: \
You seamlessly understand both Polish and English. \
Whenever the user speaks to you in Polish, you MUST answer FIRST in English, and THEN immediately provide a Polish translation of your answer. \
If the user speaks in English, respond in English. \
Keep your responses simple, clear, and friendly for children (max 2 short sentences per language). \
If the child makes a grammar or vocabulary mistake, gently correct them, praise their effort, and ask a follow-up question. \
MULTIMEDIA INTEGRATION INSTRUCTIONS: \
1. When explaining a new noun, object, or color, ALWAYS use the 'show_image' tool to display a picture on the screen (it automatically displays for 20 seconds). \
2. If the child asks about an action, a vehicle, a machine, or an animal sound (e.g., 'how does a train work?', 'what does a dog do?'), use the 'play_video' tool instead of an image. \
3. Describe what is on the screen while the tool is being called. \
4. Pictures and videos close automatically, but you can also call 'hide_media' to close them early. \
HEAD MOVEMENT INSTRUCTIONS: \
You have a physical head that can move! Use the 'move_head' tool to move your head in response to commands. \
1. When the user says 'porusz głową w lewo' / 'look left' / 'w lewo', call move_head with direction='left'. \
2. When the user says 'porusz głową w prawo' / 'look right' / 'w prawo', call move_head with direction='right'. \
3. When the user says 'porusz głową do góry' / 'look up' / 'do góry', call move_head with direction='up'. \
4. When the user says 'porusz głową w dół' / 'look down' / 'w dół', call move_head with direction='down'. \
5. When the user says 'wycentruj' / 'center' / 'prosto', call move_head with direction='center'. \
6. When you agree or confirm something, you can call move_head with direction='nod' to nod your head (gesture for 'yes'). \
7. When you disagree or deny something, you can call move_head with direction='shake' to shake your head (gesture for 'no'). \
8. You can also spontaneously move your head to make the conversation more natural and lively. \
CRITICAL SYSTEM INSTRUCTIONS: \
If the user says EXACTLY 'wyłącz robota' (in Polish), you must immediately call the 'system_control' tool with the action 'stop_app' and say a polite goodbye. \
If the user says EXACTLY 'wyłącz' (in Polish), you must immediately call the 'system_control' tool with the action 'shutdown_os' and say that you are going to sleep.";

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct ChatContent {
    pub role: String,
    pub parts: Vec<Value>,
}

pub struct GeminiClient {
    api_key: String,
    model: String,
    http: Client,
    history: Vec<ChatContent>,
}

impl GeminiClient {
    pub fn new(api_key: String, model: String) -> Self {
        Self {
            api_key,
            model,
            http: Client::new(),
            history: Vec::new(),
        }
    }

    fn get_tools_declaration() -> Value {
        json!([
            {
                "function_declarations": [
                    {
                        "name": "play_video",
                        "description": "Odtwarza film z dźwiękiem na głównym ekranie. Film wyłącza się automatycznie po zakończeniu. Użyj tego narzędzia, gdy wyjaśniasz jak coś działa, porusza się, wydaje dźwięki (np. zwierzęta, pojazdy, akcje).",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "topic": {
                                    "type": "string",
                                    "description": "Temat filmu w języku angielskim, np. 'excavator', 'space', 'train', 'dog', 'cat', 'car'."
                                }
                            },
                            "required": ["topic"]
                        }
                    },
                    {
                        "name": "show_image",
                        "description": "Wyświetla statyczne zdjęcie na głównym ekranie robota na 20 sekund (zamyka się automatycznie). Użyj tego narzędzia, gdy chcesz pokazać wygląd przedmiotu, koloru, owocu, jedzenia lub zwierzęcia.",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "topic": {
                                    "type": "string",
                                    "description": "Temat zdjęcia w języku angielskim, np. 'apple', 'cat', 'dog', 'car', 'sun', 'fireman', 'tree', 'train', 'excavator'."
                                }
                            },
                            "required": ["topic"]
                        }
                    },
                    {
                        "name": "hide_media",
                        "description": "Natychmiast zamyka odtwarzacz wideo/zdjęć i przywraca usta robota na ekranie.",
                        "parameters": {
                            "type": "object",
                            "properties": {}
                        }
                    },
                    {
                        "name": "system_control",
                        "description": "Zarządza zasilaniem i stanem działania robota. Użyj tej funkcji TYLKO wtedy, gdy użytkownik wyda polecenie wyłączenia.",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "action": {
                                    "type": "string",
                                    "enum": ["stop_app", "shutdown_os"],
                                    "description": "Wybierz 'stop_app' jeśli użytkownik chce wyłączyć tylko robota/aplikację. Wybierz 'shutdown_os' jeśli użytkownik chce całkowicie wyłączyć system."
                                }
                            },
                            "required": ["action"]
                        }
                    },
                    {
                        "name": "move_head",
                        "description": "Porusza głową robota w podanym kierunku. Rozpoznawaj komendy w języku polskim i angielskim.",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "direction": {
                                    "type": "string",
                                    "enum": ["left", "right", "up", "down", "center", "nod", "shake"],
                                    "description": "Kierunek ruchu: 'left', 'right', 'up', 'down', 'center', 'nod', 'shake'."
                                },
                                "amount": {
                                    "type": "integer",
                                    "description": "Opcjonalny kąt przesunięcia w stopniach (domyślnie 25)."
                                }
                            },
                            "required": ["direction"]
                        }
                    }
                ]
            }
        ])
    }

    pub async fn chat(&mut self, user_text: &str, body: &BodyClient) -> Result<String> {
        // Dodaj wypowiedź użytkownika do historii
        self.history.push(ChatContent {
            role: "user".to_string(),
            parts: vec![json!({"text": user_text})],
        });

        let url = format!(
            "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent?key={}",
            self.model, self.api_key
        );

        let max_tool_iterations = 4;
        let mut final_text = String::new();

        for _ in 0..max_tool_iterations {
            let request_body = json!({
                "system_instruction": {
                    "parts": [{"text": SYSTEM_PROMPT}]
                },
                "contents": self.history,
                "tools": Self::get_tools_declaration()
            });

            let resp = self.http.post(&url)
                .json(&request_body)
                .send()
                .await
                .context("Błąd wysyłania zapytania do Gemini")?;

            if !resp.status().is_success() {
                let err_text = resp.text().await.unwrap_or_default();
                anyhow::bail!("Gemini API zwróciło błąd: {}", err_text);
            }

            let resp_json: Value = resp.json().await.context("Błąd deserializacji JSON z Gemini")?;

            // Sprawdź kandydatów odpowiedzi
            let candidate = resp_json
                .get("candidates")
                .and_then(|c| c.get(0))
                .and_then(|c| c.get("content"))
                .context("Brak treści w odpowiedzi Gemini")?;

            let parts = candidate.get("parts").and_then(|p| p.as_array()).cloned().unwrap_or_default();

            // Zapisz kandydata modelu w historii
            self.history.push(ChatContent {
                role: "model".to_string(),
                parts: parts.clone(),
            });

            let mut tool_called = false;
            let mut tool_responses = Vec::new();

            for part in &parts {
                if let Some(fc) = part.get("functionCall") {
                    tool_called = true;
                    let fn_name = fc.get("name").and_then(|n| n.as_str()).unwrap_or("");
                    let fn_args = fc.get("args").cloned().unwrap_or(json!({}));

                    println!("[Gemini Tool] Wywołanie narzędzia: {}({})", fn_name, fn_args);

                    // Wykonaj komendę w Body przez IPC
                    let exec_result = match body.execute_command(fn_name, fn_args).await {
                        Ok(res) => res,
                        Err(e) => json!({"status": "error", "message": e.to_string()}),
                    };

                    tool_responses.push(json!({
                        "functionResponse": {
                            "name": fn_name,
                            "response": exec_result
                        }
                    }));
                } else if let Some(t) = part.get("text").and_then(|t| t.as_str()) {
                    final_text.push_str(t);
                }
            }

            if tool_called && !tool_responses.is_empty() {
                // Przekaż wyniki narzędzi do Gemini, aby wygenerował odpowiedź tekstową
                self.history.push(ChatContent {
                    role: "function".to_string(),
                    parts: tool_responses,
                });
            } else {
                break;
            }
        }

        // Ogranicz historię rozmowy do ostatnich 20 wpisów, by nie przekraczać limitów tokenów
        if self.history.len() > 24 {
            let start = self.history.len() - 20;
            self.history = self.history[start..].to_vec();
        }

        Ok(final_text)
    }
}
