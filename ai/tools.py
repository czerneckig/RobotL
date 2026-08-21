# ai/tools.py

# Format narzędzi zgodny z Gemini API:
# https://ai.google.dev/gemini-api/docs/function-calling
# Gemini oczekuje: [{"function_declarations": [...]}]
# a NIE formatu OpenAI: [{"type": "function", "function": {...}}]

TOOLS = [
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
                            "description": "Wybierz 'stop_app' jeśli użytkownik chce wyłączyć tylko robota/aplikację (komenda 'wyłącz robota'). Wybierz 'shutdown_os' jeśli użytkownik chce całkowicie odciąć zasilanie i wyłączyć system malinki (komenda 'wyłącz')."
                        }
                    },
                    "required": ["action"]
                }
            },
            {
                "name": "move_head",
                "description": "Porusza głową robota w podanym kierunku. Użyj tego narzędzia, gdy użytkownik prosi o ruszenie głową, skinienie, spojrzenie w jakimś kierunku, lub kręcenie głową. Rozpoznawaj komendy w języku polskim i angielskim.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "direction": {
                            "type": "string",
                            "enum": ["left", "right", "up", "down", "center", "nod", "shake"],
                            "description": "Kierunek ruchu głowy: 'left' (lewo), 'right' (prawo), 'up' (góra), 'down' (dół), 'center' (wycentruj), 'nod' (kiwnięcie tak), 'shake' (kręcenie nie)."
                        },
                        "amount": {
                            "type": "integer",
                            "description": "Opcjonalny kąt przesunięcia w stopniach (domyślnie 25°). Użyj mniejszej wartości (10-15) dla delikatnego ruchu, większej (30-45) dla wyraźnego."
                        }
                    },
                    "required": ["direction"]
                }
            }
        ]
    }
]