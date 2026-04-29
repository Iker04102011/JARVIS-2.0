"""
Mejora 42 — API REST propia de JARVIS
Puerto 8081. Permite controlar JARVIS desde cualquier app,
script, Postman, o automatización externa.

Endpoints:
  GET  /api/v1/status          → estado actual de JARVIS
  POST /api/v1/command         → enviar comando de texto
  GET  /api/v1/memory          → leer memoria del usuario
  POST /api/v1/memory          → escribir en memoria
  GET  /api/v1/log             → últimas líneas del log
  POST /api/v1/theme           → cambiar tema
  POST /api/v1/mute            → silenciar/activar
  GET  /api/v1/tools           → listar herramientas disponibles

Autenticación: header  X-JARVIS-Key: <api_key_de_config>
"""
import threading
import json
import time
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import sys

_jarvis_ref  = None
_ui_ref      = None
_port        = 8081
_api_key_str = ""
_log_buffer: list[str] = []

TOOLS_LIST = [
    "open_app","web_search","weather_report","send_message","reminder",
    "gesture_recognition","youtube_video","screen_process","computer_settings",
    "browser_control","file_controller","cmd_control","desktop_control",
    "code_helper","dev_agent","agent_task","computer_control","game_updater",
    "flight_finder","change_voice","change_theme","save_memory","autonomous_agent",
]


def init_api(jarvis_live, ui, port: int = 8081):
    """Llamar desde main.py después de crear JarvisLive."""
    global _jarvis_ref, _ui_ref, _port, _api_key_str

    _jarvis_ref = jarvis_live
    _ui_ref     = ui
    _port       = port

    # Reutilizar la gemini api key como token de autenticación
    try:
        cfg_path = Path(__file__).resolve().parent.parent / "config" / "api_keys.json"
        _api_key_str = json.loads(cfg_path.read_text(encoding="utf-8")).get("gemini_api_key", "")[:16]
    except Exception:
        _api_key_str = ""

    # Interceptar write_log
    original_write_log = ui.write_log
    def patched(text: str):
        global _log_buffer
        _log_buffer.append(f"[{time.strftime('%H:%M:%S')}] {text}")
        if len(_log_buffer) > 100:
            _log_buffer = _log_buffer[-100:]
        original_write_log(text)
    # Solo parchear si no está parchado ya por el dashboard
    if not hasattr(ui, "_api_patched"):
        ui.write_log = patched
        ui._api_patched = True

    threading.Thread(target=lambda: HTTPServer(("0.0.0.0", port), _APIHandler).serve_forever(), daemon=True).start()
    local_ip = _get_local_ip()
    ui.write_log(f"SYS: 🔌 API REST → http://{local_ip}:{port}/api/v1/")
    if _api_key_str:
        ui.write_log(f"SYS: 🔑 Token API: {_api_key_str} (primeros 16 chars de tu clave Gemini)")


def _auth_ok(handler) -> bool:
    """Comprueba el header de autenticación."""
    if not _api_key_str:
        return True  # sin clave configurada = acceso libre (red local)
    return handler.headers.get("X-JARVIS-Key", "") == _api_key_str


class _APIHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send(self, code: int, data: dict):
        body = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        return json.loads(self.rfile.read(length))

    def _state(self) -> dict:
        if not _ui_ref:
            return {"state": "OFFLINE", "user": None, "muted": False}
        return {
            "state":  getattr(_ui_ref, "_jarvis_state", "OFFLINE"),
            "user":   getattr(_ui_ref, "current_user", None),
            "muted":  getattr(_ui_ref, "muted", False),
            "theme":  None,  # importado desde ui si necesario
            "uptime": time.strftime("%H:%M:%S"),
        }

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-JARVIS-Key")
        self.end_headers()

    def do_GET(self):
        if not _auth_ok(self):
            self._send(401, {"error": "Unauthorized — add X-JARVIS-Key header"})
            return

        p = self.path.split("?")[0]

        if p == "/api/v1/status":
            self._send(200, self._state())

        elif p == "/api/v1/log":
            n = min(50, len(_log_buffer))
            self._send(200, {"lines": list(_log_buffer[-n:]), "total": len(_log_buffer)})

        elif p == "/api/v1/memory":
            try:
                from memory.memory_manager import load_memory
                mem = load_memory()
                # No exponer contraseñas
                safe = json.loads(json.dumps(mem))
                for u in safe.get("users", {}).values():
                    u.pop("password", None)
                self._send(200, safe)
            except Exception as e:
                self._send(500, {"error": str(e)})

        elif p == "/api/v1/tools":
            self._send(200, {"tools": TOOLS_LIST, "count": len(TOOLS_LIST)})

        else:
            self._send(404, {"error": "Endpoint not found"})

    def do_POST(self):
        if not _auth_ok(self):
            self._send(401, {"error": "Unauthorized"})
            return

        p = self.path.split("?")[0]

        if p == "/api/v1/command":
            try:
                body = self._read_body()
                text = body.get("text", "").strip()
                if not text:
                    self._send(400, {"error": "Field 'text' is required"})
                    return
                if _jarvis_ref:
                    _jarvis_ref._on_text_command(text)
                    self._send(200, {"ok": True, "sent": text})
                else:
                    self._send(503, {"error": "JARVIS not connected"})
            except Exception as e:
                self._send(500, {"error": str(e)})

        elif p == "/api/v1/memory":
            try:
                from memory.memory_manager import update_memory
                body = self._read_body()
                update_memory(body)
                self._send(200, {"ok": True})
            except Exception as e:
                self._send(500, {"error": str(e)})

        elif p == "/api/v1/theme":
            try:
                body  = self._read_body()
                theme = body.get("theme", "").strip()
                if not theme:
                    self._send(400, {"error": "Field 'theme' is required"})
                    return
                if _ui_ref and hasattr(_ui_ref, "change_theme"):
                    ok = _ui_ref.change_theme(theme)
                    self._send(200, {"ok": ok, "theme": theme})
                else:
                    self._send(503, {"error": "UI not available"})
            except Exception as e:
                self._send(500, {"error": str(e)})

        elif p == "/api/v1/mute":
            try:
                body  = self._read_body()
                mute  = body.get("muted", None)
                if _ui_ref:
                    if mute is None:
                        _ui_ref._toggle_mute()
                    elif mute and not _ui_ref.muted:
                        _ui_ref._toggle_mute()
                    elif not mute and _ui_ref.muted:
                        _ui_ref._toggle_mute()
                    self._send(200, {"ok": True, "muted": _ui_ref.muted})
                else:
                    self._send(503, {"error": "UI not available"})
            except Exception as e:
                self._send(500, {"error": str(e)})

        else:
            self._send(404, {"error": "Endpoint not found"})
