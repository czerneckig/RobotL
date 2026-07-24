# ai/tools.py

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "play_video",
            "description": "Odtwarza film na głównym ekranie. Użyj tego narzędzia, gdy wyjaśniasz jak coś działa, porusza się, wydaje dźwięki (np. zwierzęta, pojazdy, akcje).",
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {
                        "type": "string",
                        "description": "Temat filmu w języku angielskim, np. 'excavator', 'space', 'train', 'dog'."
                    }
                },
                "required": ["topic"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "show_image",
            "description": "Wyświetla statyczne zdjęcie na głównym ekranie robota. Użyj tego narzędzia, gdy chcesz pokazać wygląd przedmiotu, koloru, jedzenia lub zwierzęcia bez konieczności odtwarzania animacji.",
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {
                        "type": "string",
                        "description": "Temat zdjęcia w języku angielskim, np. 'apple', 'blue_color', 'cat', 'sun'."
                    }
                },
                "required": ["topic"]
            }
        }
    },
    {
        "type": "function",
        "function": {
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
        }
    }
]