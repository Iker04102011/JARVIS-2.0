"""
Mejora 43 — Síntesis de voz personalizada
Permite grabar tu propia voz (o la de alguien) y usarla en JARVIS
mediante la API de ElevenLabs Voice Cloning.

Flujo:
1. Grabar 30-60 segundos de audio limpio
2. Subir a ElevenLabs para crear el clon de voz
3. Usar el voice_id resultante en futuras respuestas TTS

Requiere: pip install elevenlabs sounddevice soundfile
Y una API key de ElevenLabs (gratuita para prueba).
"""
import threading
import json
import time
import wave
import io
from pathlib import Path
import sys

BASE_DIR        = Path(__file__).resolve().parent.parent
CONFIG_PATH     = BASE_DIR / "config" / "api_keys.json"
RECORDINGS_DIR  = BASE_DIR / "memory" / "voice_recordings"
VOICE_IDS_FILE  = BASE_DIR / "config" / "voice_ids.json"


def _load_config() -> dict:
    if CONFIG_PATH.exists():
        try:
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _save_voice_id(name: str, voice_id: str):
    ids = {}
    if VOICE_IDS_FILE.exists():
        try:
            ids = json.loads(VOICE_IDS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    ids[name] = voice_id
    VOICE_IDS_FILE.parent.mkdir(parents=True, exist_ok=True)
    VOICE_IDS_FILE.write_text(json.dumps(ids, indent=2), encoding="utf-8")


def get_saved_voices() -> dict:
    """Devuelve {nombre: voice_id} de voces ya clonadas."""
    if VOICE_IDS_FILE.exists():
        try:
            return json.loads(VOICE_IDS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def record_voice_sample(duration_seconds: int = 30, player=None) -> Path | None:
    """
    Graba un sample de voz del micrófono.
    Devuelve la ruta al archivo WAV grabado.
    """
    try:
        import sounddevice as sd
        import soundfile as sf
        import numpy as np

        RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
        output_path = RECORDINGS_DIR / f"sample_{int(time.time())}.wav"

        sample_rate = 22050
        channels    = 1

        if player:
            player.write_log(f"SYS: 🎙 Grabando {duration_seconds}s de voz...")

        audio = sd.rec(
            int(duration_seconds * sample_rate),
            samplerate=sample_rate,
            channels=channels,
            dtype="float32"
        )
        sd.wait()

        sf.write(str(output_path), audio, sample_rate)

        if player:
            player.write_log(f"SYS: ✅ Grabación guardada: {output_path.name}")

        return output_path

    except ImportError:
        if player:
            player.write_log("ERR: Instala soundfile: pip install soundfile")
        return None
    except Exception as e:
        if player:
            player.write_log(f"ERR: Error grabando: {e}")
        return None


def clone_voice_elevenlabs(
    audio_path: Path,
    voice_name: str,
    api_key: str,
    player=None
) -> str | None:
    """
    Sube el audio a ElevenLabs y crea un clon de voz.
    Devuelve el voice_id resultante.
    """
    try:
        import requests

        if player:
            player.write_log(f"SYS: 🧬 Clonando voz '{voice_name}' en ElevenLabs...")

        url     = "https://api.elevenlabs.io/v1/voices/add"
        headers = {"xi-api-key": api_key}

        with open(audio_path, "rb") as f:
            files = [("files", (audio_path.name, f, "audio/wav"))]
            data  = {"name": voice_name, "description": f"Voz clonada para JARVIS: {voice_name}"}
            resp  = requests.post(url, headers=headers, data=data, files=files, timeout=60)

        if resp.status_code == 200:
            voice_id = resp.json().get("voice_id", "")
            if voice_id:
                _save_voice_id(voice_name, voice_id)
                if player:
                    player.write_log(f"SYS: ✅ Voz '{voice_name}' clonada — ID: {voice_id[:12]}...")
                return voice_id
            else:
                if player:
                    player.write_log("ERR: ElevenLabs no devolvió voice_id")
                return None
        else:
            if player:
                player.write_log(f"ERR: ElevenLabs {resp.status_code}: {resp.text[:100]}")
            return None

    except ImportError:
        if player:
            player.write_log("ERR: Instala requests: pip install requests")
        return None
    except Exception as e:
        if player:
            player.write_log(f"ERR: Error clonando voz: {e}")
        return None


def speak_with_cloned_voice(
    text: str,
    voice_id: str,
    api_key: str,
    player=None
) -> bool:
    """
    Genera audio con la voz clonada y lo reproduce directamente.
    """
    try:
        import requests
        import sounddevice as sd
        import soundfile as sf
        import numpy as np
        import io

        url     = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
        headers = {
            "xi-api-key":   api_key,
            "Content-Type": "application/json",
            "Accept":       "audio/wav",
        }
        payload = {
            "text": text,
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.75}
        }

        resp = requests.post(url, headers=headers, json=payload, timeout=30)

        if resp.status_code == 200:
            audio_bytes = io.BytesIO(resp.content)
            data, rate  = sf.read(audio_bytes, dtype="float32")
            sd.play(data, samplerate=rate)
            sd.wait()
            return True
        else:
            if player:
                player.write_log(f"ERR: TTS {resp.status_code}: {resp.text[:80]}")
            return False

    except Exception as e:
        if player:
            player.write_log(f"ERR: Error en TTS clonado: {e}")
        return False


def voice_cloner_action(parameters: dict, player=None, speak=None) -> str:
    """
    Punto de entrada desde JARVIS.
    Acciones: record | clone | list | test
    """
    action     = parameters.get("action", "list").lower()
    voice_name = parameters.get("name", "Mi Voz").strip()
    duration   = int(parameters.get("duration", 30))

    config  = _load_config()
    el_key  = config.get("elevenlabs_api_key", "")

    if action == "list":
        voices = get_saved_voices()
        if not voices:
            return "No hay voces clonadas guardadas. Usa 'record' para grabar una."
        lines = "\n".join(f"  • {n}: {vid[:12]}..." for n, vid in voices.items())
        return f"Voces clonadas disponibles:\n{lines}"

    elif action == "record":
        def _run():
            path = record_voice_sample(duration_seconds=duration, player=player)
            if path and player:
                player.write_log(f"SYS: 📁 Sample guardado en: {path}")
                player.write_log(f"SYS: Ahora usa 'clone' con el nombre '{voice_name}' para clonarla.")
        threading.Thread(target=_run, daemon=True).start()
        return f"Grabando {duration} segundos de voz. Habla ahora..."

    elif action == "clone":
        if not el_key:
            return "Necesitas añadir 'elevenlabs_api_key' en config/api_keys.json"
        samples = sorted(RECORDINGS_DIR.glob("*.wav"), key=lambda p: p.stat().st_mtime, reverse=True) if RECORDINGS_DIR.exists() else []
        if not samples:
            return "No hay grabaciones. Primero usa action='record'."
        latest = samples[0]
        def _run():
            vid = clone_voice_elevenlabs(latest, voice_name, el_key, player)
            if vid and speak:
                speak(f"Voz '{voice_name}' clonada correctamente, señor.")
        threading.Thread(target=_run, daemon=True).start()
        return f"Clonando voz desde {latest.name}..."

    elif action == "test":
        voices = get_saved_voices()
        if not voices:
            return "No hay voces clonadas para probar."
        if not el_key:
            return "Necesitas 'elevenlabs_api_key' en config/api_keys.json"
        name    = voice_name if voice_name in voices else list(voices.keys())[0]
        vid     = voices[name]
        test_text = parameters.get("text", f"Hola, soy JARVIS con la voz de {name}.")
        def _run():
            speak_with_cloned_voice(test_text, vid, el_key, player)
        threading.Thread(target=_run, daemon=True).start()
        return f"Probando voz '{name}'..."

    return f"Acción desconocida: {action}. Usa: record | clone | list | test"
