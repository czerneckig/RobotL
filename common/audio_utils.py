"""Narzędzia pomocnicze do konfiguracji audio i wykrywania urządzeń ReSpeaker."""

import ctypes
import os

_alsa_error_handler_ref = None

def setup_alsa_error_handler():
    """Wycisza komunikaty błędów ALSA w konsoli i zapobiega SIGSEGV przy GC."""
    global _alsa_error_handler_ref
    try:
        ERROR_HANDLER_FUNC = ctypes.CFUNCTYPE(
            None, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p
        )
        def _py_alsa_error_handler(filename, line, function, err, fmt):
            pass
        _alsa_error_handler_ref = ERROR_HANDLER_FUNC(_py_alsa_error_handler)
        _asound = ctypes.cdll.LoadLibrary("libasound.so.2")
        _asound.snd_lib_error_set_handler(_alsa_error_handler_ref)
    except Exception:
        pass

def get_respeaker_indices():
    """Wyszukuje indeksy urządzeń wejścia i wyjścia dla ReSpeaker / patrzy na domyślne urządzenia."""
    setup_alsa_error_handler()
    try:
        import pyaudio
        p = pyaudio.PyAudio()
        in_idx, out_idx = None, None

        # 1. Szukamy urządzeń ALSA/PulseAudio wygenerowanych przez PipeWire/PulseAudio dla ReSpeaker
        for i in range(p.get_device_count()):
            try:
                info = p.get_device_info_by_index(i)
                name = info.get("name", "")
                if "respeaker" in name.lower() or "seeed" in name.lower():
                    if "alsa_input" in name and info.get("maxInputChannels", 0) > 0 and in_idx is None:
                        in_idx = i
                    elif "alsa_output" in name and info.get("maxOutputChannels", 0) > 0 and out_idx is None:
                        out_idx = i
            except Exception:
                pass

        # 2. Szukamy urządzeń bez "hw:" (unikanie bezpośredniego blokowania ALSA przez hw:1,0)
        if in_idx is None or out_idx is None:
            for i in range(p.get_device_count()):
                try:
                    info = p.get_device_info_by_index(i)
                    name = info.get("name", "")
                    if ("respeaker" in name.lower() or "seeed" in name.lower()) and not name.startswith("hw:") and "hw:" not in name:
                        if info.get("maxInputChannels", 0) > 0 and in_idx is None:
                            in_idx = i
                        if info.get("maxOutputChannels", 0) > 0 and out_idx is None:
                            out_idx = i
                except Exception:
                    pass

        # 3. Fallback na dowolne urządzenie ReSpeaker
        if in_idx is None or out_idx is None:
            for i in range(p.get_device_count()):
                try:
                    info = p.get_device_info_by_index(i)
                    name = info.get("name", "")
                    if "respeaker" in name.lower() or "seeed" in name.lower():
                        if info.get("maxInputChannels", 0) > 0 and in_idx is None:
                            in_idx = i
                        if info.get("maxOutputChannels", 0) > 0 and out_idx is None:
                            out_idx = i
                except Exception:
                    pass

        # 4. Fallback na pulse / default
        if in_idx is None:
            for i in range(p.get_device_count()):
                try:
                    info = p.get_device_info_by_index(i)
                    if info.get("name") in ("pulse", "default") and info.get("maxInputChannels", 0) > 0:
                        in_idx = i
                        break
                except Exception:
                    pass

        if out_idx is None:
            for i in range(p.get_device_count()):
                try:
                    info = p.get_device_info_by_index(i)
                    if info.get("name") in ("pulse", "default") and info.get("maxOutputChannels", 0) > 0:
                        out_idx = i
                        break
                except Exception:
                    pass

        p.terminate()
        return in_idx, out_idx
    except Exception as e:
        print(f"[System] Błąd szukania ReSpeaker: {e}")
        return None, None
