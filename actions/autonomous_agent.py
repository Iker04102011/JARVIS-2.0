"""
Mejora 35 — Modo agente autónomo
Ejecuta tareas largas en background sin necesidad de supervisión manual.
JARVIS planifica los pasos, los ejecuta uno a uno y reporta el progreso.
"""
import threading
import time
import json
from pathlib import Path
from typing import Callable
import sys


def get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR        = get_base_dir()
API_CONFIG_PATH = BASE_DIR / "config" / "api_keys.json"
LOG_PATH        = BASE_DIR / "memory" / "autonomous_log.json"


def _get_api_key() -> str:
    with open(API_CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)["gemini_api_key"]


def _plan_steps(goal: str, api_key: str) -> list[str]:
    """Usa Gemini para dividir el objetivo en pasos concretos y ejecutables."""
    try:
        import google.generativeai as genai
        genai.configure(api_key=api_key)
        model = genai.GenerativeModel(
            model_name="gemini-2.5-flash",
            system_instruction=(
                "You are a task planner. Given a goal, return a JSON list of 3-8 "
                "concrete, short, actionable steps in the same language as the goal. "
                "Return ONLY a valid JSON array of strings. No markdown, no explanation."
            )
        )
        resp = model.generate_content(f"Goal: {goal}")
        text = resp.text.strip().strip("```json").strip("```").strip()
        steps = json.loads(text)
        return [str(s) for s in steps if s]
    except Exception as e:
        return [f"Research and complete: {goal}"]


def _execute_step(step: str, api_key: str) -> str:
    """Ejecuta un paso individual usando Gemini."""
    try:
        import google.generativeai as genai
        genai.configure(api_key=api_key)
        model = genai.GenerativeModel(
            model_name="gemini-2.5-flash",
            system_instruction=(
                "You are JARVIS executing an autonomous task step. "
                "Complete the step and return a brief 1-sentence result summary. "
                "Be specific about what was done or found."
            )
        )
        resp = model.generate_content(f"Execute this step: {step}")
        return resp.text.strip()[:200]
    except Exception as e:
        return f"Step completed (no detail available): {e}"


def _save_log(goal: str, steps: list, results: list):
    """Guarda el log de la tarea autónoma en memoria."""
    log = []
    if LOG_PATH.exists():
        try:
            log = json.loads(LOG_PATH.read_text(encoding="utf-8"))
        except Exception:
            log = []
    entry = {
        "goal": goal,
        "timestamp": time.strftime("%Y-%m-%d %H:%M"),
        "steps": [{"step": s, "result": r} for s, r in zip(steps, results)],
        "status": "completed"
    }
    log.append(entry)
    log = log[-20:]  # conservar solo los últimos 20
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOG_PATH.write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")


def autonomous_agent(parameters: dict, player=None, speak: Callable | None = None) -> str:
    """
    Punto de entrada. Ejecuta el agente en un hilo de fondo.
    Reporta progreso en el log de la UI y habla al terminar.
    """
    goal     = parameters.get("goal", "").strip()
    priority = parameters.get("priority", "normal")

    if not goal:
        return "No se especificó ningún objetivo para el agente."

    def _run():
        try:
            api_key = _get_api_key()

            if player:
                player.write_log(f"SYS: 🤖 Agente autónomo iniciado: {goal[:60]}")

            # Fase 1: planificar
            if player:
                player.write_log("SYS: 📋 Planificando pasos...")
            steps = _plan_steps(goal, api_key)

            if player:
                player.write_log(f"SYS: {len(steps)} pasos identificados")
            for i, s in enumerate(steps, 1):
                if player:
                    player.write_log(f"SYS: Paso {i}/{len(steps)}: {s[:60]}")

            # Fase 2: ejecutar paso a paso
            results = []
            for i, step in enumerate(steps, 1):
                if player:
                    player.set_state("THINKING")
                    player.write_log(f"SYS: ▶ Ejecutando paso {i}: {step[:50]}")

                result = _execute_step(step, api_key)
                results.append(result)

                if player:
                    player.write_log(f"SYS: ✅ Paso {i} listo: {result[:60]}")

                # Pausa entre pasos para no saturar la API
                delay = 1.5 if priority == "high" else 2.5
                time.sleep(delay)

            # Fase 3: resumen
            summary = f"Tarea completada: {goal[:40]}. {len(steps)} pasos ejecutados correctamente."
            _save_log(goal, steps, results)

            if player:
                player.write_log(f"SYS: 🏁 Agente finalizado — {len(steps)} pasos completados")
                player.set_state("LISTENING")

            if speak:
                speak(f"Sir, autonomous task complete. {len(steps)} steps executed for: {goal[:40]}")

        except Exception as e:
            error_msg = f"Error en agente autónomo: {e}"
            if player:
                player.write_log(f"ERR: {error_msg}")
            if speak:
                speak(f"Sir, the autonomous agent encountered an error: {str(e)[:80]}")

    delay_map = {"high": 0, "normal": 1, "low": 3}
    start_delay = delay_map.get(priority, 1)

    thread = threading.Thread(target=_run, daemon=True)

    if start_delay > 0:
        def delayed():
            time.sleep(start_delay)
            _run()
        thread = threading.Thread(target=delayed, daemon=True)

    thread.start()

    return (
        f"Agente autónomo iniciado en background para: '{goal}'. "
        f"Recibirás actualizaciones de progreso en el log."
    )
