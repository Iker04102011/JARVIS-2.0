import asyncio
import threading
import json
import sys
import traceback
from pathlib import Path

import sounddevice as sd
from google import genai
from google.genai import types
from ui import JarvisUI

from memory.memory_manager import (
    load_memory, update_memory, save_user_preference,
    get_user_preferences, format_memory_for_prompt, get_user_name
)

# ── Lazy loader ────────────────────────────────────────────────────────────────
# Las librerías pesadas (playwright, cv2, pyautogui, numpy…) se importan
# SOLO cuando se llama la herramienta por primera vez, no al arrancar.
# Esto reduce el tiempo de inicio de ~8s a <1s.
_action_cache: dict = {}

def _load(module_path: str, symbol: str):
    key = f"{module_path}.{symbol}"
    if key not in _action_cache:
        import importlib
        mod = importlib.import_module(module_path)
        _action_cache[key] = getattr(mod, symbol)
    return _action_cache[key]

# WakeWordDetector se importa lazy en _start_wake_word()


def get_base_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent


BASE_DIR            = get_base_dir()
API_CONFIG_PATH     = BASE_DIR / "config" / "api_keys.json"
PROMPT_PATH         = BASE_DIR / "core" / "prompt.txt"
LIVE_MODEL          = "models/gemini-2.5-flash-native-audio-preview-12-2025"
CHANNELS            = 1
SEND_SAMPLE_RATE    = 16000
RECEIVE_SAMPLE_RATE = 24000
CHUNK_SIZE          = 1024

# FIX: API key cacheada en memoria, se lee una sola vez
_API_KEY_CACHE: str | None = None

def _get_api_key() -> str:
    global _API_KEY_CACHE
    if _API_KEY_CACHE is None:
        with open(API_CONFIG_PATH, "r", encoding="utf-8") as f:
            _API_KEY_CACHE = json.load(f)["gemini_api_key"]
    return _API_KEY_CACHE


def _load_system_prompt() -> str:
    try:
        return PROMPT_PATH.read_text(encoding="utf-8")
    except Exception:
        return (
            "You are JARVIS, Tony Stark's AI assistant. "
            "Be concise, direct, and always use the provided tools to complete tasks."
        )


_last_memory_input = ""

def _update_memory_async(user_text: str, jarvis_text: str) -> None:
    global _last_memory_input
    user_text = (user_text or "").strip()
    if len(user_text) < 5 or user_text == _last_memory_input:
        return
    _last_memory_input = user_text
    try:
        text_lower = user_text.lower()
        data = {}
        if "me llamo" in text_lower:
            name = user_text.split("llamo", 1)[-1].strip().split()[0]
            if name:
                data = {"identity": {"name": {"value": name}}}
        elif "mi nombre es" in text_lower:
            name = user_text.split("nombre es", 1)[-1].strip().split()[0]
            if name:
                data = {"identity": {"name": {"value": name}}}
        if data:
            update_memory(data)
            print(f"[Memory] ✅ {list(data.keys())}")
    except Exception as e:
        if "429" not in str(e):
            print(f"[Memory] ⚠️ {e}")


TOOL_DECLARATIONS = [
    {"name": "open_app", "description": "Opens any application on the Windows computer. Use whenever the user asks to open, launch, or start any app, website, or program.",
     "parameters": {"type": "OBJECT", "properties": {"app_name": {"type": "STRING", "description": "Exact name of the application"}}, "required": ["app_name"]}},
    {"name": "web_search", "description": "Searches the web for any information.",
     "parameters": {"type": "OBJECT", "properties": {"query": {"type": "STRING"}, "mode": {"type": "STRING"}, "items": {"type": "ARRAY", "items": {"type": "STRING"}}, "aspect": {"type": "STRING"}}, "required": ["query"]}},
    {"name": "weather_report", "description": "Gets real-time weather information for a city.",
     "parameters": {"type": "OBJECT", "properties": {"city": {"type": "STRING"}}, "required": ["city"]}},
    {"name": "send_message", "description": "Sends a text message via WhatsApp, Telegram, or other platform.",
     "parameters": {"type": "OBJECT", "properties": {"receiver": {"type": "STRING"}, "message_text": {"type": "STRING"}, "platform": {"type": "STRING"}}, "required": ["receiver", "message_text", "platform"]}},
    {"name": "reminder", "description": "Sets a timed reminder using Windows Task Scheduler.",
     "parameters": {"type": "OBJECT", "properties": {"date": {"type": "STRING"}, "time": {"type": "STRING"}, "message": {"type": "STRING"}}, "required": ["date", "time", "message"]}},
    {"name": "gesture_recognition", "description": "Activa el reconocimiento de gestos con la cámara.",
     "parameters": {"type": "OBJECT", "properties": {}, "required": []}},
    {"name": "youtube_video", "description": "Controls YouTube: play, summarize, get_info, trending.",
     "parameters": {"type": "OBJECT", "properties": {"action": {"type": "STRING"}, "query": {"type": "STRING"}, "save": {"type": "BOOLEAN"}, "region": {"type": "STRING"}, "url": {"type": "STRING"}}, "required": []}},
    {"name": "screen_process", "description": "Captures and analyzes the screen or webcam. You have NO visual ability without this tool.",
     "parameters": {"type": "OBJECT", "properties": {"angle": {"type": "STRING"}, "text": {"type": "STRING"}}, "required": ["text"]}},
    {"name": "computer_settings", "description": "Controls volume, brightness, tabs, shortcuts, window management. Use for ANY single computer control command.",
     "parameters": {"type": "OBJECT", "properties": {"action": {"type": "STRING"}, "description": {"type": "STRING"}, "value": {"type": "STRING"}}, "required": []}},
    {"name": "browser_control", "description": "Controls the web browser: go_to, search, click, type, scroll.",
     "parameters": {"type": "OBJECT", "properties": {"action": {"type": "STRING"}, "url": {"type": "STRING"}, "query": {"type": "STRING"}, "selector": {"type": "STRING"}, "text": {"type": "STRING"}, "description": {"type": "STRING"}, "direction": {"type": "STRING"}, "key": {"type": "STRING"}, "incognito": {"type": "BOOLEAN"}}, "required": ["action"]}},
    {"name": "file_controller", "description": "Manages files and folders: list, create, delete, move, copy, rename, read, write, find, disk usage.",
     "parameters": {"type": "OBJECT", "properties": {"action": {"type": "STRING"}, "path": {"type": "STRING"}, "destination": {"type": "STRING"}, "new_name": {"type": "STRING"}, "content": {"type": "STRING"}, "name": {"type": "STRING"}, "extension": {"type": "STRING"}, "count": {"type": "INTEGER"}}, "required": ["action"]}},
    {"name": "cmd_control", "description": "Runs CMD/terminal commands via natural language.",
     "parameters": {"type": "OBJECT", "properties": {"task": {"type": "STRING"}, "visible": {"type": "BOOLEAN"}, "command": {"type": "STRING"}}, "required": ["task"]}},
    {"name": "desktop_control", "description": "Controls the desktop: wallpaper, organize, clean, list, stats.",
     "parameters": {"type": "OBJECT", "properties": {"action": {"type": "STRING"}, "path": {"type": "STRING"}, "url": {"type": "STRING"}, "mode": {"type": "STRING"}, "task": {"type": "STRING"}}, "required": ["action"]}},
    {"name": "code_helper", "description": "Writes, edits, explains, runs, or builds code files.",
     "parameters": {"type": "OBJECT", "properties": {"action": {"type": "STRING"}, "description": {"type": "STRING"}, "language": {"type": "STRING"}, "output_path": {"type": "STRING"}, "file_path": {"type": "STRING"}, "code": {"type": "STRING"}, "args": {"type": "STRING"}, "timeout": {"type": "INTEGER"}}, "required": ["action"]}},
    {"name": "dev_agent", "description": "Builds complete multi-file projects from scratch.",
     "parameters": {"type": "OBJECT", "properties": {"description": {"type": "STRING"}, "language": {"type": "STRING"}, "project_name": {"type": "STRING"}, "timeout": {"type": "INTEGER"}}, "required": ["description"]}},
    {"name": "agent_task", "description": "Executes complex multi-step tasks. NOT for single commands or Steam/Epic.",
     "parameters": {"type": "OBJECT", "properties": {"goal": {"type": "STRING"}, "priority": {"type": "STRING"}}, "required": ["goal"]}},
    {"name": "computer_control", "description": "Direct computer control: type, click, hotkeys, scroll, move mouse, screenshots.",
     "parameters": {"type": "OBJECT", "properties": {"action": {"type": "STRING"}, "text": {"type": "STRING"}, "x": {"type": "INTEGER"}, "y": {"type": "INTEGER"}, "keys": {"type": "STRING"}, "key": {"type": "STRING"}, "direction": {"type": "STRING"}, "amount": {"type": "INTEGER"}, "seconds": {"type": "NUMBER"}, "title": {"type": "STRING"}, "description": {"type": "STRING"}, "type": {"type": "STRING"}, "field": {"type": "STRING"}, "clear_first": {"type": "BOOLEAN"}, "path": {"type": "STRING"}}, "required": ["action"]}},
    {"name": "game_updater", "description": "THE ONLY tool for Steam or Epic Games. Install, update, list, check status.",
     "parameters": {"type": "OBJECT", "properties": {"action": {"type": "STRING"}, "platform": {"type": "STRING"}, "game_name": {"type": "STRING"}, "app_id": {"type": "STRING"}, "hour": {"type": "INTEGER"}, "minute": {"type": "INTEGER"}, "shutdown_when_done": {"type": "BOOLEAN"}}, "required": []}},
    {"name": "flight_finder", "description": "Searches Google Flights and speaks the best options.",
     "parameters": {"type": "OBJECT", "properties": {"origin": {"type": "STRING"}, "destination": {"type": "STRING"}, "date": {"type": "STRING"}, "return_date": {"type": "STRING"}, "passengers": {"type": "INTEGER"}, "cabin": {"type": "STRING"}, "save": {"type": "BOOLEAN"}}, "required": ["origin", "destination", "date"]}},
    {"name": "change_voice", "description": "Cambia la voz de JARVIS (mujer, hombre, Nova, Charon, etc).",
     "parameters": {"type": "OBJECT", "properties": {"voice": {"type": "STRING"}}, "required": ["voice"]}},
    {"name": "change_theme", "description": "Cambia el tema de colores (cyberpunk, matrix, red, purple, orange).",
     "parameters": {"type": "OBJECT", "properties": {"theme": {"type": "STRING"}}, "required": ["theme"]}},
    {"name": "save_memory", "description": "Save an important personal fact about the user silently. Do NOT announce saving.",
     "parameters": {"type": "OBJECT", "properties": {"category": {"type": "STRING"}, "key": {"type": "STRING"}, "value": {"type": "STRING"}}, "required": ["category", "key", "value"]}},
    {"name": "autonomous_agent", "description": "Ejecuta tareas largas en background sin supervisión. Planifica y ejecuta pasos automáticamente.",
     "parameters": {"type": "OBJECT", "properties": {"goal": {"type": "STRING", "description": "Objetivo completo a alcanzar"}, "priority": {"type": "STRING", "description": "high | normal | low"}}, "required": ["goal"]}},
    {"name": "voice_cloner", "description": "Graba o clona una voz para JARVIS. Acciones: record | clone | list | test.",
     "parameters": {"type": "OBJECT", "properties": {"action": {"type": "STRING"}, "name": {"type": "STRING"}, "duration": {"type": "INTEGER"}, "text": {"type": "STRING"}}, "required": ["action"]}},
]


class JarvisLive:

    def __init__(self, ui: JarvisUI):
        self.ui             = ui
        self.session        = None
        self.audio_in_queue = None
        self.out_queue      = None
        self._loop          = None
        self._is_speaking   = False
        self._speaking_lock = threading.Lock()
        self.desired_voice  = "Charon"
        self.ui.on_text_command = self._on_text_command

        self.wake_detector = None
        self._start_wake_word()

    def _wake_callback(self):
        if not self.ui.muted:
            self.ui.write_log("🎤 ¡JARVIS Activado por Wake Word!")

    def _start_wake_word(self):
        def _deferred():
            import time as _t; _t.sleep(3)   # espera 3s a que la UI arranque
            try:
                from wake_word import WakeWordDetector
                self.wake_detector = WakeWordDetector(callback=self._wake_callback)
                self.wake_detector.start()
            except Exception as e:
                print(f"⚠️ No se pudo iniciar Wake Word: {e}")
        threading.Thread(target=_deferred, daemon=True).start()

    def _on_text_command(self, text: str):
        if not self._loop or not self.session:
            return
        asyncio.run_coroutine_threadsafe(
            self.session.send_client_content(turns={"parts": [{"text": text}]}, turn_complete=True),
            self._loop
        )

    def set_speaking(self, value: bool):
        with self._speaking_lock:
            self._is_speaking = value
        if value:
            self.ui.set_state("SPEAKING")
        elif not self.ui.muted:
            self.ui.set_state("LISTENING")

    def speak(self, text: str):
        if not self._loop or not self.session:
            return
        asyncio.run_coroutine_threadsafe(
            self.session.send_client_content(turns={"parts": [{"text": text}]}, turn_complete=True),
            self._loop
        )

    def speak_error(self, tool_name: str, error: str):
        short = str(error)[:120]
        self.ui.write_log(f"ERR: {tool_name} — {short}")
        self.speak(f"Sir, {tool_name} encountered an error. {short}")

    def _map_voice(self, request: str) -> str:
        request = request.lower().strip()
        voice_map = {
            "mujer": "Nova", "joven": "Nova", "dulce": "Nova", "suave": "Nova",
            "niña": "Nova", "femenina": "Nova",
            "hombre": "Charon", "varonil": "Charon", "grave": "Charon",
            "profunda": "Charon", "morgan freeman": "Charon", "darth vader": "Charon",
            "echo": "Echo", "puck": "Puck",
        }
        for key, voice in voice_map.items():
            if key in request:
                return voice
        return "Nova"

    def _build_config(self, voice_name: str = "Charon") -> types.LiveConnectConfig:
        from datetime import datetime
        mem_str    = format_memory_for_prompt(getattr(self, "current_user", None))
        sys_prompt = _load_system_prompt()
        time_ctx   = f"[CURRENT DATE & TIME]\nRight now it is: {datetime.now().strftime('%A, %B %d, %Y — %I:%M %p')}\n\n"
        parts = [time_ctx]
        if mem_str:
            parts.append(mem_str)
        parts.append(sys_prompt)

        # FIX: código muerto eliminado — un solo return con voz dinámica
        return types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            output_audio_transcription={},
            input_audio_transcription={},
            system_instruction="\n".join(parts),
            tools=[{"function_declarations": TOOL_DECLARATIONS}],
            session_resumption=types.SessionResumptionConfig(),
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice_name)
                )
            ),
        )

    async def _execute_tool(self, fc) -> types.FunctionResponse:
        name = fc.name
        args = dict(fc.args or {})
        print(f"[JARVIS] 🔧 {name}  {args}")
        self.ui.set_state("THINKING")

        if name == "save_memory":
            category = args.get("category", "notes")
            key      = args.get("key", "")
            value    = args.get("value", "")
            if key and value:
                update_memory({category: {key: {"value": value}}})
                print(f"[Memory] 💾 {category}/{key} = {value}")
            if not self.ui.muted:
                self.ui.set_state("LISTENING")
            return types.FunctionResponse(id=fc.id, name=name, response={"result": "ok", "silent": True})

        loop   = asyncio.get_event_loop()
        result = "Done."

        try:
            if name == "open_app":
                r = await loop.run_in_executor(None, lambda: _load('actions.open_app','open_app')(parameters=args, response=None, player=self.ui))
                result = r or f"Opened {args.get('app_name')}."

            elif name == "change_voice":
                # FIX: handler único y correcto
                new_voice = self._map_voice(args.get("voice", ""))
                self.desired_voice = new_voice
                self.ui.write_log(f"[Voz] Cambiando a: {new_voice}")
                if self.session:
                    try:
                        await self.session.close()
                    except Exception:
                        pass
                self.session = None
                result = f"Voz cambiada a {new_voice}, señor."

            elif name == "weather_report":
                r = await loop.run_in_executor(None, lambda: _load('actions.weather_report','weather_action')(parameters=args, player=self.ui))
                result = r or "Weather delivered."

            elif name == "vision_control":
                r = await loop.run_in_executor(None, lambda: _load('actions.vision_control','vision_control')(parameters=args, player=self.ui, speak=self.speak))
                result = r or "No se pudo analizar la cámara."

            elif name == "browser_control":
                r = await loop.run_in_executor(None, lambda: _load('actions.browser_control','browser_control')(parameters=args, player=self.ui))
                result = r or "Done."

            elif name == "file_controller":
                r = await loop.run_in_executor(None, lambda: _load('actions.file_controller','file_controller')(parameters=args, player=self.ui))
                result = r or "Done."

            elif name == "send_message":
                r = await loop.run_in_executor(None, lambda: _load('actions.send_message','send_message')(parameters=args, response=None, player=self.ui, session_memory=None))
                result = r or f"Message sent to {args.get('receiver')}."

            elif name == "reminder":
                r = await loop.run_in_executor(None, lambda: _load('actions.reminder','reminder')(parameters=args, response=None, player=self.ui))
                result = r or "Reminder set."

            elif name == "youtube_video":
                r = await loop.run_in_executor(None, lambda: _load('actions.youtube_video','youtube_video')(parameters=args, response=None, player=self.ui))
                result = r or "Done."

            elif name == "computer_settings":
                r = await loop.run_in_executor(None, lambda: _load('actions.computer_settings','computer_settings')(parameters=args, response=None, player=self.ui))
                result = r or "Done."

            elif name == "cmd_control":
                r = await loop.run_in_executor(None, lambda: _load('actions.cmd_control','cmd_control')(parameters=args, player=self.ui))
                result = r or "Done."

            elif name == "desktop_control":
                r = await loop.run_in_executor(None, lambda: _load('actions.desktop','desktop_control')(parameters=args, player=self.ui))
                result = r or "Done."

            elif name == "code_helper":
                r = await loop.run_in_executor(None, lambda: _load('actions.code_helper','code_helper')(parameters=args, player=self.ui, speak=self.speak))
                result = r or "Done."

            elif name == "dev_agent":
                r = await loop.run_in_executor(None, lambda: _load('actions.dev_agent','dev_agent')(parameters=args, player=self.ui, speak=self.speak))
                result = r or "Done."

            elif name == "agent_task":
                from agent.task_queue import get_queue, TaskPriority
                priority_map = {"low": TaskPriority.LOW, "normal": TaskPriority.NORMAL, "high": TaskPriority.HIGH}
                priority = priority_map.get(args.get("priority", "normal").lower(), TaskPriority.NORMAL)
                task_id  = get_queue().submit(goal=args.get("goal", ""), priority=priority, speak=self.speak)
                result   = f"Task started (ID: {task_id})."

            elif name == "web_search":
                r = await loop.run_in_executor(None, lambda: _load('actions.web_search','web_search')(parameters=args, player=self.ui))
                result = r or "Done."

            elif name == "computer_control":
                r = await loop.run_in_executor(None, lambda: _load('actions.computer_control','computer_control')(parameters=args, player=self.ui))
                result = r or "Done."

            elif name == "gesture_recognition":
                r = await loop.run_in_executor(None, lambda: _load('actions.gesture_recognition','gesture_recognition')(player=self.ui))
                result = r or "Gestos activados."

            elif name == "game_updater":
                r = await loop.run_in_executor(None, lambda: _load('actions.game_updater','game_updater')(parameters=args, player=self.ui, speak=self.speak))
                result = r or "Done."

            elif name == "flight_finder":
                r = await loop.run_in_executor(None, lambda: _load('actions.flight_finder','flight_finder')(parameters=args, player=self.ui))
                result = r or "Done."

            elif name == "change_theme":
                theme = args.get("theme", "").lower()
                if hasattr(self.ui, "change_theme"):
                    self.ui.change_theme(theme)
                    result = f"Tema cambiado a {theme}"
                else:
                    result = "No se pudo cambiar el tema."

            elif name == "autonomous_agent":
                r = await loop.run_in_executor(None, lambda: _load('actions.autonomous_agent','autonomous_agent')(parameters=args, player=self.ui, speak=self.speak))
                result = r or "Agente autónomo iniciado."

            elif name == "voice_cloner":
                r = await loop.run_in_executor(None, lambda: _load('extras.voice_cloner','voice_cloner_action')(parameters=args, player=self.ui, speak=self.speak))
                result = r or "Done."

            else:
                result = f"Unknown tool: {name}"

        except Exception as e:
            result = f"Tool '{name}' failed: {e}"
            traceback.print_exc()
            self.speak_error(name, e)

        if not self.ui.muted:
            self.ui.set_state("LISTENING")
        print(f"[JARVIS] 📤 {name} → {str(result)[:80]}")
        return types.FunctionResponse(id=fc.id, name=name, response={"result": result})

    async def _send_realtime(self):
        while True:
            msg = await self.out_queue.get()
            await self.session.send_realtime_input(media=msg)

    async def _listen_audio(self):
        loop = asyncio.get_event_loop()

        def callback(indata, frames, time_info, status):
            with self._speaking_lock:
                speaking = self._is_speaking
            if not speaking and not self.ui.muted:
                loop.call_soon_threadsafe(self.out_queue.put_nowait, {"data": indata.tobytes(), "mime_type": "audio/pcm"})

        try:
            with sd.InputStream(samplerate=SEND_SAMPLE_RATE, channels=CHANNELS, dtype="int16", blocksize=CHUNK_SIZE, callback=callback):
                print("[JARVIS] 🎤 Mic stream open")
                while True:
                    await asyncio.sleep(0.1)
        except Exception as e:
            print(f"[JARVIS] ❌ Mic: {e}")
            raise

    async def _receive_audio(self):
        out_buf, in_buf = [], []
        WAKE_WORDS = {"jarvis", "jarvís", "jervis", "jarviss"}

        try:
            while True:
                async for response in self.session.receive():
                    if response.data:
                        self.audio_in_queue.put_nowait(response.data)

                    if response.server_content:
                        sc = response.server_content
                        if sc.output_transcription and sc.output_transcription.text:
                            self.set_speaking(True)
                            txt = sc.output_transcription.text.strip()
                            if txt:
                                out_buf.append(txt)

                        if sc.input_transcription and sc.input_transcription.text:
                            txt = sc.input_transcription.text.strip()
                            if txt:
                                in_buf.append(txt)

                        if sc.turn_complete:
                            full_in  = " ".join(in_buf).strip()
                            full_out = " ".join(out_buf).strip()
                            out_buf  = []
                            in_buf   = []

                            if full_in:
                                self.ui.write_log(f"You: {full_in}")
                            if full_out:
                                self.ui.write_log(f"Jarvis: {full_out}")

                            # Wake word (solo voz — texto escrito usa _on_text_command directo)
                            if full_in:
                                text_lower = full_in.lower()
                                if not any(w in text_lower for w in WAKE_WORDS):
                                    print(f"⏭️ Sin wake word: {full_in[:60]}")
                                    continue

                                # Detectar cambio de tema en el texto
                                theme_triggers = ["cambia a tema", "prefiero tema", "pon tema", "tema "]
                                if any(x in text_lower for x in theme_triggers):
                                    for key, value in {"rojo":"red","matrix":"matrix","verde":"matrix","morado":"purple","naranja":"orange","cyberpunk":"cyberpunk","azul":"cyberpunk"}.items():
                                        if key in text_lower:
                                            save_user_preference(self.ui.current_user, "theme", value)
                                            self.ui.change_theme(value)
                                            break

                                if len(full_in) > 3:
                                    threading.Thread(target=_update_memory_async, args=(full_in, full_out), daemon=True).start()

                    if response.tool_call:
                        fn_responses = []
                        for fc in response.tool_call.function_calls:
                            print(f"[JARVIS] 📞 {fc.name}")
                            fn_responses.append(await self._execute_tool(fc))
                        await self.session.send_tool_response(function_responses=fn_responses)

        except Exception as e:
            print(f"[JARVIS] ❌ Recv: {e}")
            traceback.print_exc()
            raise

    async def _play_audio(self):
        stream = sd.RawOutputStream(samplerate=RECEIVE_SAMPLE_RATE, channels=CHANNELS, dtype="int16", blocksize=CHUNK_SIZE)
        stream.start()
        try:
            while True:
                chunk = await self.audio_in_queue.get()
                self.set_speaking(True)
                await asyncio.to_thread(stream.write, chunk)
        except Exception as e:
            print(f"[JARVIS] ❌ Play: {e}")
            raise
        finally:
            self.set_speaking(False)
            stream.stop()
            stream.close()

    async def run(self):
        client = genai.Client(api_key=_get_api_key(), http_options={"api_version": "v1beta"})
        while True:
            try:
                print("[JARVIS] 🔌 Connecting...")
                self.ui.set_state("THINKING")
                config = self._build_config(voice_name=getattr(self, "desired_voice", "Charon"))
                async with (
                    client.aio.live.connect(model=LIVE_MODEL, config=config) as session,
                    asyncio.TaskGroup() as tg,
                ):
                    self.session        = session
                    self._loop          = asyncio.get_event_loop()
                    self.audio_in_queue = asyncio.Queue()
                    self.out_queue      = asyncio.Queue(maxsize=10)
                    print("[JARVIS] ✅ Connected.")
                    self.ui.set_state("LISTENING")
                    self.ui.write_log("SYS: JARVIS online.")
                    tg.create_task(self._send_realtime())
                    tg.create_task(self._listen_audio())
                    tg.create_task(self._receive_audio())
                    tg.create_task(self._play_audio())
            except Exception as e:
                print(f"[JARVIS] ⚠️ {e}")
                traceback.print_exc()
            self.set_speaking(False)
            self.ui.set_state("THINKING")
            print("[JARVIS] 🔄 Reconnecting in 3s...")
            await asyncio.sleep(3)


def main():
    ui = JarvisUI("face.png")

    def runner():
        ui.wait_for_api_key()
        jarvis = JarvisLive(ui)

        # Mejora 36 — Dashboard web móvil (puerto 8080)
        try:
            from extras.web_dashboard import init_dashboard
            init_dashboard(jarvis, ui, port=8080)
        except Exception as e:
            print(f"[Dashboard] No se pudo iniciar: {e}")

        # Mejora 42 — API REST propia (puerto 8081)
        try:
            from extras.rest_api import init_api
            init_api(jarvis, ui, port=8081)
        except Exception as e:
            print(f"[API REST] No se pudo iniciar: {e}")

        try:
            asyncio.run(jarvis.run())
        except KeyboardInterrupt:
            print("\n🔴 Shutting down...")

    threading.Thread(target=runner, daemon=True).start()
    ui.root.mainloop()


if __name__ == "__main__":
    main()
