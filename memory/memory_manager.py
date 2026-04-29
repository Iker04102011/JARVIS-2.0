import json
from datetime import datetime
from pathlib import Path
import sys
import threading

def get_base_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent

BASE_DIR    = get_base_dir()
MEMORY_FILE = BASE_DIR / "memory" / "long_term.json"

# FIX: caché en memoria con lock para thread-safety
# Evita leer el archivo JSON en cada herramienta (era el mayor hotspot de I/O)
_cache: dict | None = None
_cache_lock = threading.Lock()


def _empty():
    return {"users": {}, "global": {}, "preferences": {}, "long_term": {}}


def load_memory() -> dict:
    global _cache
    with _cache_lock:
        if _cache is not None:
            return _cache
        MEMORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        if MEMORY_FILE.exists():
            try:
                _cache = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
                return _cache
            except Exception:
                pass
        _cache = _empty()
        return _cache


def save_memory(data: dict):
    global _cache
    with _cache_lock:
        _cache = data
    MEMORY_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def update_memory(new_data: dict):
    data = load_memory()
    for key, value in new_data.items():
        if key == "users" and isinstance(value, dict):
            data.setdefault("users", {}).update(value)
        else:
            data[key] = value
    save_memory(data)


def save_user_preference(username: str, key: str, value):
    if not username:
        return False
    data = load_memory()
    data.setdefault("users", {}).setdefault(username, {"preferences": {}, "name": username})
    data["users"][username].setdefault("preferences", {})[key] = value
    data["users"][username]["last_login"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    save_memory(data)
    print(f"💾 Guardado: {username} → {key} = {value}")
    return True


def get_user_preferences(username: str) -> dict:
    return load_memory().get("users", {}).get(username, {}).get("preferences", {})


def format_memory_for_prompt(username: str = None) -> str:
    data  = load_memory()
    lines = ["[MEMORIA DEL USUARIO - ACTUALIZADA]"]
    if username and isinstance(username, str) and username in data.get("users", {}):
        user_data = data["users"][username]
        lines.append(f"Usuario actual: {username}")
        if "preferences" in user_data:
            lines.append("Preferencias guardadas:")
            for k, v in user_data["preferences"].items():
                lines.append(f"  • {k}: {v}")
        if "name" in user_data:
            lines.append(f"Nombre registrado: {user_data['name']}")
    else:
        lines.append("No hay usuario logueado o memoria vacía.")
    return "\n".join(lines)


def get_user_name(username: str) -> str:
    return load_memory().get("users", {}).get(username, {}).get("name", username)
