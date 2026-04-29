"""
Mejora 36 — Dashboard web local
Levanta un servidor HTTP en la red local (puerto 8080).
Abre http://<IP-PC>:8080 desde el móvil para ver el estado
y enviar comandos escritos a JARVIS.
"""
import threading
import json
import time
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import sys

_jarvis_ref = None          # referencia al objeto JarvisLive
_ui_ref     = None          # referencia a JarvisUI
_log_buffer: list[str] = [] # últimas 50 líneas del log
_port       = 8080


def init_dashboard(jarvis_live, ui, port: int = 8080):
    """Llamar desde main.py después de crear JarvisLive."""
    global _jarvis_ref, _ui_ref, _port
    _jarvis_ref = jarvis_live
    _ui_ref     = ui
    _port       = port

    # Interceptar write_log para capturar el log en buffer
    original_write_log = ui.write_log
    def patched_write_log(text: str):
        global _log_buffer
        _log_buffer.append(f"[{time.strftime('%H:%M:%S')}] {text}")
        if len(_log_buffer) > 50:
            _log_buffer = _log_buffer[-50:]
        original_write_log(text)
    ui.write_log = patched_write_log

    t = threading.Thread(target=_start_server, daemon=True)
    t.start()
    local_ip = _get_local_ip()
    ui.write_log(f"SYS: 🌐 Dashboard móvil → http://{local_ip}:{port}")


def _start_server():
    try:
        server = HTTPServer(("0.0.0.0", _port), _Handler)
        server.serve_forever()
    except Exception as e:
        print(f"[Dashboard] Error: {e}")


def _get_local_ip() -> str:
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


HTML_PAGE = """<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>JARVIS Dashboard</title>
<style>
  *{box-sizing:border-box;margin:0;padding:0}
  body{background:#000;color:#00d4ff;font-family:'Courier New',monospace;padding:16px}
  h1{font-size:20px;text-align:center;letter-spacing:4px;margin-bottom:4px}
  .sub{text-align:center;font-size:10px;color:#007a99;margin-bottom:20px}
  .card{border:1px solid #007a99;border-radius:6px;padding:12px;margin-bottom:14px;background:#010c10}
  .card h2{font-size:11px;color:#007a99;letter-spacing:2px;margin-bottom:10px}
  .status{font-size:22px;font-weight:bold;text-align:center;padding:10px 0}
  .stat-grid{display:grid;grid-template-columns:1fr 1fr;gap:8px}
  .stat{background:#001520;border-radius:4px;padding:8px;text-align:center}
  .stat-label{font-size:9px;color:#007a99;display:block;margin-bottom:2px}
  .stat-val{font-size:13px}
  #log{height:200px;overflow-y:auto;font-size:11px;line-height:1.8;background:#000;padding:8px;border-radius:4px}
  .log-you{color:#e8e8e8}.log-ai{color:#00d4ff}.log-err{color:#ff3366}.log-sys{color:#ffcc00}
  .input-row{display:flex;gap:8px;margin-top:10px}
  input[type=text]{flex:1;background:#001520;border:1px solid #007a99;color:#00d4ff;
    font-family:'Courier New';font-size:13px;padding:10px;border-radius:4px;outline:none}
  button{background:#007a99;color:#000;border:none;border-radius:4px;
    font-family:'Courier New';font-weight:bold;font-size:12px;padding:10px 14px;cursor:pointer}
  button:active{opacity:.7}
  .quick-btns{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:10px}
  .qbtn{background:transparent;border:1px solid #007a99;color:#00d4ff;border-radius:4px;
    font-family:'Courier New';font-size:11px;padding:8px;cursor:pointer;text-align:center}
  .qbtn:active{background:#007a99;color:#000}
  .dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px}
  .dot-green{background:#00ff88}.dot-blue{background:#00d4ff}
  .dot-yellow{background:#ffcc00}.dot-red{background:#ff3366}
  #refresh-badge{font-size:9px;color:#003344;float:right}
</style>
</head>
<body>
<h1>J.A.R.V.I.S</h1>
<div class="sub">MARK XXXV — DASHBOARD REMOTO</div>

<div class="card">
  <h2>ESTADO <span id="refresh-badge">auto-refresh 3s</span></h2>
  <div class="status" id="status-text">---</div>
  <div class="stat-grid" style="margin-top:10px">
    <div class="stat"><span class="stat-label">USUARIO</span><span class="stat-val" id="user-val">---</span></div>
    <div class="stat"><span class="stat-label">SILENCIADO</span><span class="stat-val" id="mute-val">---</span></div>
    <div class="stat"><span class="stat-label">CPU</span><span class="stat-val" id="cpu-val">---</span></div>
    <div class="stat"><span class="stat-label">RAM</span><span class="stat-val" id="ram-val">---</span></div>
  </div>
</div>

<div class="card">
  <h2>ENVIAR COMANDO</h2>
  <div class="input-row">
    <input type="text" id="cmd-input" placeholder="Escribe un comando..." onkeydown="if(event.key==='Enter')sendCmd()">
    <button onclick="sendCmd()">▸</button>
  </div>
  <div class="quick-btns">
    <div class="qbtn" onclick="sendQuick('Jarvis, captura la pantalla')">📷 Captura</div>
    <div class="qbtn" onclick="sendQuick('Jarvis, sube el volumen')">🔊 Vol +</div>
    <div class="qbtn" onclick="sendQuick('Jarvis, baja el volumen')">🔉 Vol -</div>
    <div class="qbtn" onclick="sendQuick('Jarvis, pausa la música')">⏸ Pausa</div>
  </div>
</div>

<div class="card">
  <h2>LOG EN VIVO</h2>
  <div id="log"></div>
</div>

<script>
function colorLine(line){
  const l=line.toLowerCase();
  if(l.includes('] you:'))return'<span class="log-you">'+line+'</span>';
  if(l.includes('] jarvis:')||l.includes('] ai:'))return'<span class="log-ai">'+line+'</span>';
  if(l.includes('] err:')||l.includes('error'))return'<span class="log-err">'+line+'</span>';
  return'<span class="log-sys">'+line+'</span>';
}
function stateColor(s){
  const m={LISTENING:'dot-green',SPEAKING:'dot-blue',THINKING:'dot-yellow',PROCESSING:'dot-yellow',MUTED:'dot-red'};
  return m[s]||'dot-blue';
}
async function refresh(){
  try{
    const r=await fetch('/api/status');
    const d=await r.json();
    const st=d.state||'---';
    document.getElementById('status-text').innerHTML=
      '<span class="dot '+stateColor(st)+'"></span>'+st;
    document.getElementById('user-val').textContent=d.user||'---';
    document.getElementById('mute-val').textContent=d.muted?'SÍ':'NO';
    document.getElementById('cpu-val').textContent=d.cpu||'---';
    document.getElementById('ram-val').textContent=d.ram||'---';
    const logEl=document.getElementById('log');
    const atBottom=logEl.scrollHeight-logEl.scrollTop<=logEl.clientHeight+20;
    logEl.innerHTML=(d.log||[]).map(colorLine).join('<br>');
    if(atBottom)logEl.scrollTop=logEl.scrollHeight;
  }catch(e){}
}
async function sendCmd(){
  const inp=document.getElementById('cmd-input');
  const text=inp.value.trim();
  if(!text)return;
  inp.value='';
  await fetch('/api/command',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text})});
  setTimeout(refresh,400);
}
function sendQuick(cmd){
  fetch('/api/command',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:cmd})});
  setTimeout(refresh,400);
}
refresh();
setInterval(refresh,3000);
</script>
</body>
</html>"""


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # silenciar logs del servidor

    def do_GET(self):
        if self.path == "/" or self.path == "/index.html":
            self._send_html(HTML_PAGE)
        elif self.path == "/api/status":
            self._send_json(self._build_status())
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        if self.path == "/api/command":
            length = int(self.headers.get("Content-Length", 0))
            body   = self.rfile.read(length)
            try:
                data = json.loads(body)
                text = data.get("text", "").strip()
                if text and _jarvis_ref:
                    _jarvis_ref._on_text_command(text)
                self._send_json({"ok": True})
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)})
        else:
            self.send_response(404)
            self.end_headers()

    def _build_status(self) -> dict:
        state = "OFFLINE"
        user  = "---"
        muted = False
        cpu   = "---"
        ram   = "---"

        if _ui_ref:
            state = getattr(_ui_ref, "_jarvis_state", "OFFLINE")
            user  = getattr(_ui_ref, "current_user", None) or "---"
            muted = getattr(_ui_ref, "muted", False)

        try:
            import psutil
            cpu = f"{psutil.cpu_percent(interval=None):.0f}%"
            m   = psutil.virtual_memory()
            ram = f"{m.used/(1024**3):.1f}/{m.total/(1024**3):.1f}GB"
        except Exception:
            pass

        return {
            "state": state,
            "user":  user,
            "muted": muted,
            "cpu":   cpu,
            "ram":   ram,
            "log":   list(_log_buffer[-30:]),
            "ip":    _get_local_ip(),
            "port":  _port,
        }

    def _send_html(self, html: str):
        enc = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(enc)))
        self.end_headers()
        self.wfile.write(enc)

    def _send_json(self, data: dict):
        enc = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(enc)))
        self.end_headers()
        self.wfile.write(enc)
