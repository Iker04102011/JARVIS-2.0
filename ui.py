import os, json, time, math, random, threading
import tkinter as tk
from collections import deque
from PIL import Image, ImageTk, ImageDraw
import sys
from pathlib import Path


def get_base_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent


BASE_DIR    = get_base_dir()
MEMORY_FILE = BASE_DIR / "memory" / "long_term.json"
CONFIG_DIR  = BASE_DIR / "config"
API_FILE    = CONFIG_DIR / "api_keys.json"

SYSTEM_NAME = "J.A.R.V.I.S"
MODEL_BADGE = "MARK XXX"

THEMES = {
    "cyberpunk": {"BG":"#000000","PRI":"#00d4ff","MID":"#007a99","ACC":"#ff6600","ACC2":"#ffcc00","GREEN":"#00ff88","RED":"#ff3366","TEXT":"#8ffcff","MUTED":"#ff3366","PANEL":"#010c10","DIM":"#003344","DIMMER":"#001520"},
    "matrix":    {"BG":"#000000","PRI":"#00ff41","MID":"#008f11","ACC":"#00ff41","ACC2":"#00ff41","GREEN":"#00ff41","RED":"#ff0044","TEXT":"#00ff41","MUTED":"#ff3366","PANEL":"#001a00","DIM":"#003300","DIMMER":"#000f00"},
    "red":       {"BG":"#1a0000","PRI":"#ff3333","MID":"#990000","ACC":"#ff6666","ACC2":"#ff9999","GREEN":"#ff8866","RED":"#ff0000","TEXT":"#ffaaaa","MUTED":"#ff7777","PANEL":"#2a0000","DIM":"#660000","DIMMER":"#1a0000"},
    "purple":    {"BG":"#0f001a","PRI":"#c724ff","MID":"#7a00b3","ACC":"#ff66ff","ACC2":"#ff99ff","GREEN":"#c766ff","RED":"#ff3388","TEXT":"#e0aaff","MUTED":"#ff66aa","PANEL":"#1a0033","DIM":"#4d007a","DIMMER":"#0f001f"},
    "orange":    {"BG":"#1a0f00","PRI":"#ff8800","MID":"#b36600","ACC":"#ffaa44","ACC2":"#ffcc88","GREEN":"#ffcc66","RED":"#ff4444","TEXT":"#ffddaa","MUTED":"#ff7766","PANEL":"#2a1a00","DIM":"#664400","DIMMER":"#1a0f00"},
}

CURRENT_THEME = "cyberpunk"
theme = THEMES[CURRENT_THEME]
C_BG=theme["BG"]; C_PRI=theme["PRI"]; C_MID=theme["MID"]; C_ACC=theme["ACC"]
C_ACC2=theme["ACC2"]; C_GREEN=theme["GREEN"]; C_RED=theme["RED"]; C_TEXT=theme["TEXT"]
C_MUTED=theme["MUTED"]; C_PANEL=theme["PANEL"]; C_DIM=theme["DIM"]; C_DIMMER=theme["DIMMER"]


class JarvisUI:
    # ── FPS / rendimiento ──────────────────────────────────────────────────────
    # 30 FPS son suficientes para una UI fluida; 60 fps triplicaba el uso de CPU
    _FRAME_MS       = 33   # ~30 fps
    _SPECS_INTERVAL = 60   # actualizar specs cada 60 frames (~2 s)

    def __init__(self, face_path, size=None):
        self.root = tk.Tk()
        self.root.title("J.A.R.V.I.S — MARK XXXV")
        self.root.configure(bg=C_BG)

        self.logged_in   = False
        self.current_user = None

        self.root.attributes("-fullscreen", True)
        self.fullscreen = True
        self.root.bind("<F11>", self._toggle_fullscreen)
        self.root.bind("<Escape>", lambda e: self.root.attributes("-fullscreen", False))

        self.W = self.root.winfo_screenwidth()
        self.H = self.root.winfo_screenheight()

        self.FACE_SZ = min(int(self.H * 0.48), 460)
        self.FCX     = self.W // 2
        self.FCY     = int(self.H * 0.22) + self.FACE_SZ // 2

        self.speaking     = False
        self.muted        = False
        self.scale        = 1.0
        self.target_scale = 1.0
        self.halo_a       = 60.0
        self.target_halo  = 60.0
        self.last_t       = time.time()
        self.tick         = 0
        self.scan_angle   = 0.0
        self.scan2_angle  = 180.0
        self.rings_spin   = [0.0, 120.0, 240.0]
        self.pulse_r      = [0.0, self.FACE_SZ * 0.26, self.FACE_SZ * 0.52]
        self.status_text  = "INITIALISING"
        self.status_blink = True
        self._jarvis_state = "INITIALISING"

        # Lluvia de caracteres
        self._rain_chars = (
            "アイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワヲン"
            "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#$%^&*<>?/\\|[]{}~"
        )
        self._rain_drops_left  = []
        self._rain_drops_right = []
        self._rain_initialized = False

        self.typing_queue = deque()
        self.is_typing    = False
        self.on_text_command = None

        self._face_pil         = None
        self._has_face         = False
        self._face_scale_cache = None

        # Cache de specs del sistema — se recalcula cada ~2 s, no 60 veces/s
        self._specs_cache      = []
        self._specs_tick       = -999

        # Cache de colores RGB para no parsear hex cada frame
        self._pri_rgb = (0, 0, 0)
        self._update_color_cache()

        self._load_face(face_path)

        self.bg = tk.Canvas(self.root, width=self.W, height=self.H, bg=C_BG, highlightthickness=0)
        self.bg.place(x=0, y=0)

        # Log Area
        LW = int(self.W * 0.72)
        LH = 145
        LOG_Y = self.H - LH - 120
        self.log_frame = tk.Frame(self.root, bg=C_PANEL, highlightbackground=C_MID, highlightthickness=2)
        self.log_frame.place(x=(self.W - LW)//2, y=LOG_Y, width=LW, height=LH)
        self.log_text = tk.Text(self.log_frame, fg=C_TEXT, bg=C_PANEL, insertbackground=C_TEXT,
                                borderwidth=0, wrap="word", font=("Courier", 10), padx=12, pady=10)
        self.log_text.pack(fill="both", expand=True)
        self.log_text.configure(state="disabled")
        self.log_text.tag_config("you", foreground="#e8e8e8")
        self.log_text.tag_config("ai",  foreground=C_PRI)
        self.log_text.tag_config("sys", foreground=C_ACC2)
        self.log_text.tag_config("err", foreground=C_RED)

        INPUT_Y = LOG_Y + LH + 15
        self._build_input_bar(LW, INPUT_Y)
        self._build_mute_button()

        self.root.bind("<F4>", lambda e: self._toggle_mute())

        self._api_key_ready = self._api_keys_exist()
        if not self._api_key_ready:
            self._show_setup_ui()

        self.root.protocol("WM_DELETE_WINDOW", self._minimize_to_tray)

        self.login_frame = tk.Frame(self.root, bg=C_BG)
        self.login_frame.place(relx=0.5, rely=0.5, anchor="center")
        tk.Label(self.login_frame, text="J.A.R.V.I.S", font=("Courier", 28, "bold"), fg=C_PRI, bg=C_BG).pack(pady=20)
        tk.Label(self.login_frame, text="Iniciar Sesión", font=("Courier", 14), fg=C_TEXT, bg=C_BG).pack(pady=10)
        tk.Label(self.login_frame, text="Nombre:",    font=("Courier", 11), fg=C_TEXT, bg=C_BG).pack(pady=(10,2))
        self.username_entry = tk.Entry(self.login_frame, font=("Courier", 12), width=25, bg="#001a22", fg=C_TEXT)
        self.username_entry.pack(pady=5)
        tk.Label(self.login_frame, text="Contraseña:", font=("Courier", 11), fg=C_TEXT, bg=C_BG).pack(pady=(10,2))
        self.password_entry = tk.Entry(self.login_frame, font=("Courier", 12), width=25, bg="#001a22", fg=C_TEXT, show="*")
        self.password_entry.pack(pady=5)
        btn_frame = tk.Frame(self.login_frame, bg=C_BG)
        btn_frame.pack(pady=20)
        tk.Button(btn_frame, text="INICIAR SESIÓN", command=self.attempt_login,   bg=C_PRI, fg=C_BG, font=("Courier", 10, "bold")).pack(side="left", padx=10)
        tk.Button(btn_frame, text="REGISTRARSE",    command=self.attempt_register, bg=C_ACC, fg=C_BG, font=("Courier", 10, "bold")).pack(side="left", padx=10)
        self.login_status = tk.Label(self.login_frame, text="", fg=C_RED, bg=C_BG, font=("Courier", 9))
        self.login_status.pack(pady=10)

        self._animate()
        self.root.protocol("WM_DELETE_WINDOW", lambda: os._exit(0))

    # ── Color helpers ──────────────────────────────────────────────────────────
    def _update_color_cache(self):
        """Parsea los colores del tema una sola vez; se reutilizan cada frame."""
        global C_PRI
        try:
            self._pri_rgb = (int(C_PRI[1:3], 16), int(C_PRI[3:5], 16), int(C_PRI[5:7], 16))
        except Exception:
            self._pri_rgb = (0, 212, 255)

    @staticmethod
    def _ac(r, g, b, a):
        f = a / 255.0
        return f"#{int(r*f):02x}{int(g*f):02x}{int(b*f):02x}"

    def _pri_ac(self, a: int) -> str:
        """Color primario con alpha dado — evita parsear hex en cada llamada."""
        r, g, b = self._pri_rgb
        return self._ac(r, g, b, a)

    # ── Preferencias / Login ───────────────────────────────────────────────────
    def load_user_preferences(self):
        if not self.current_user:
            self.write_log("Bienvenido!")
            return
        try:
            from memory.memory_manager import get_user_preferences, get_user_name
            prefs     = get_user_preferences(self.current_user)
            user_name = get_user_name(self.current_user)
            label = user_name if (user_name and user_name != self.current_user) else self.current_user
            self.write_log(f"👋 Bienvenido de nuevo, {label}!")
            if prefs.get("theme"):
                self.change_theme(prefs["theme"])
        except Exception as e:
            print(f"Error cargando preferencias: {e}")
            self.write_log(f"👋 Bienvenido, {self.current_user}!")

    def attempt_login(self):
        username = self.username_entry.get().strip()
        password = self.password_entry.get().strip()
        if not username or not password:
            self.login_status.config(text="Por favor ingresa usuario y contraseña", fg=C_RED)
            return
        try:
            if MEMORY_FILE.exists():
                data  = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
                users = data.get("users", {})
                if username in users and users[username].get("password") == password:
                    self.logged_in    = True
                    self.current_user = username
                    self.login_frame.destroy()
                    self.start_main_interface()
                    return
        except Exception:
            pass
        self.login_status.config(text="Usuario o contraseña incorrectos", fg=C_RED)

    def attempt_register(self):
        username = self.username_entry.get().strip()
        password = self.password_entry.get().strip()
        if not username or not password:
            self.login_status.config(text="Por favor ingresa usuario y contraseña", fg=C_RED)
            return
        try:
            data = {"users": {}}
            if MEMORY_FILE.exists():
                data = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
                data.setdefault("users", {})
            data["users"][username] = {
                "password": password,
                "registered": time.strftime("%Y-%m-%d %H:%M"),
                "last_login": time.strftime("%Y-%m-%d %H:%M"),
            }
            MEMORY_FILE.parent.mkdir(parents=True, exist_ok=True)
            MEMORY_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            self.login_status.config(text=f"✅ Usuario '{username}' registrado", fg=C_GREEN)
            self.logged_in    = True
            self.current_user = username
            self.login_frame.destroy()
            self.start_main_interface()
        except Exception as e:
            self.login_status.config(text=f"Error al registrar: {e}", fg=C_RED)

    def start_main_interface(self):
        self.write_log(f"✅ Bienvenido de nuevo, {self.current_user}!")
        self.set_state("LISTENING")

    # ── Tema ───────────────────────────────────────────────────────────────────
    def change_theme(self, theme_name: str):
        global C_BG, C_PRI, C_MID, C_ACC, C_ACC2, C_GREEN, C_RED, C_TEXT
        global C_MUTED, C_PANEL, C_DIM, C_DIMMER, CURRENT_THEME
        theme_name = theme_name.lower().strip()
        if theme_name not in THEMES:
            self.write_log(f"❌ Tema '{theme_name}' no encontrado. Disponibles: {', '.join(THEMES)}")
            return False
        CURRENT_THEME = theme_name
        t = THEMES[theme_name]
        C_BG=t["BG"]; C_PRI=t["PRI"]; C_MID=t["MID"]; C_ACC=t["ACC"]
        C_ACC2=t.get("ACC2","#ffcc00"); C_GREEN=t["GREEN"]; C_RED=t["RED"]; C_TEXT=t["TEXT"]
        C_MUTED=t["MUTED"]; C_PANEL=t.get("PANEL","#010c10"); C_DIM=t.get("DIM","#003344"); C_DIMMER=t.get("DIMMER","#001520")
        self._update_color_cache()
        self.root.configure(bg=C_BG)
        self.bg.configure(bg=C_BG)
        if hasattr(self, "log_frame"):
            self.log_frame.configure(bg=C_PANEL, highlightbackground=C_MID)
            self.log_text.configure(fg=C_TEXT, bg=C_PANEL)
        if hasattr(self, "_input_entry"):
            self._input_entry.configure(bg=C_PANEL, fg=C_TEXT, insertbackground=C_PRI, highlightbackground=C_MID, highlightcolor=C_PRI)
        if hasattr(self, "_send_btn"):
            self._send_btn.configure(bg=C_PANEL, fg=C_PRI)
        self.bg.delete("all")
        self.write_log(f"🎨 Tema: {theme_name.upper()}")
        return True

    # ── Mute button ────────────────────────────────────────────────────────────
    def _build_mute_button(self):
        self._mute_canvas = tk.Canvas(self.root, width=110, height=32, bg=C_BG, highlightthickness=0, cursor="hand2")
        self._mute_canvas.place(x=18, y=self.H - 70)
        self._mute_canvas.bind("<Button-1>", lambda e: self._toggle_mute())
        self._draw_mute_button()

    def _draw_mute_button(self):
        c = self._mute_canvas
        c.delete("all")
        if self.muted:
            c.create_rectangle(0, 0, 110, 32, outline=C_MUTED, fill="#1a0008", width=1)
            c.create_text(55, 16, text="🔇 MUTED", fill=C_MUTED, font=("Courier", 10, "bold"))
        else:
            c.create_rectangle(0, 0, 110, 32, outline=C_MID, fill=C_PANEL, width=1)
            c.create_text(55, 16, text="🎙 LIVE",  fill=C_GREEN, font=("Courier", 10, "bold"))

    def _toggle_mute(self):
        self.muted = not self.muted
        self._draw_mute_button()
        if self.muted:
            self.set_state("MUTED")
            self.write_log("SYS: Microphone muted.")
        else:
            self.set_state("LISTENING")
            self.write_log("SYS: Microphone active.")

    # ── Input bar ──────────────────────────────────────────────────────────────
    def _build_input_bar(self, lw: int, y: int):
        x0    = (self.W - lw) // 2
        BTN_W = 100
        INP_W = lw - BTN_W - 12
        self._input_var   = tk.StringVar()
        self._input_entry = tk.Entry(
            self.root, textvariable=self._input_var,
            fg=C_TEXT, bg="#000d12", insertbackground=C_TEXT,
            borderwidth=0, font=("Courier", 11),
            highlightthickness=3, highlightbackground=C_PRI, highlightcolor=C_PRI,
        )
        self._input_entry.place(x=x0, y=y, width=INP_W, height=48)
        self._input_entry.bind("<Return>", self._on_input_submit)
        self._input_entry.focus_set()
        self._send_btn = tk.Button(
            self.root, text="ENVIAR ▸", command=self._on_input_submit,
            fg=C_PRI, bg=C_PANEL,
            activeforeground=C_BG, activebackground=C_PRI,
            font=("Courier", 10, "bold"), borderwidth=0, cursor="hand2",
        )
        self._send_btn.place(x=x0 + INP_W + 10, y=y, width=BTN_W, height=48)

    def _on_input_submit(self, event=None):
        text = self._input_var.get().strip()
        if not text:
            return
        self._input_var.set("")
        self.write_log(f"You: {text}")
        if self.on_text_command:
            threading.Thread(target=self.on_text_command, args=(text,), daemon=True).start()

    # ── Estado ─────────────────────────────────────────────────────────────────
    def set_state(self, state: str):
        self._jarvis_state = state
        if state == "MUTED":
            self.status_text = "MUTED";      self.speaking = False
        elif state == "SPEAKING":
            self.status_text = "SPEAKING";   self.speaking = True
        elif state == "THINKING":
            self.status_text = "THINKING";   self.speaking = False
        elif state == "LISTENING":
            self.status_text = "LISTENING";  self.speaking = False
        elif state == "PROCESSING":
            self.status_text = "PROCESSING"; self.speaking = False
        else:
            self.status_text = state

    # ── Cara / imagen ──────────────────────────────────────────────────────────
    def _load_face(self, path):
        FW = self.FACE_SZ
        try:
            img  = Image.open(path).convert("RGBA").resize((FW, FW), Image.LANCZOS)
            mask = Image.new("L", (FW, FW), 0)
            ImageDraw.Draw(mask).ellipse((2, 2, FW - 2, FW - 2), fill=255)
            img.putalpha(mask)
            self._face_pil = img
            self._has_face = True
        except Exception:
            self._has_face = False

    # ── Panel de specs ─────────────────────────────────────────────────────────
    def _get_sys_specs(self):
        """Lee specs del sistema. Solo se llama cada ~2 segundos desde _draw."""
        import platform
        specs = []
        try:
            import psutil
            cpu_pct  = psutil.cpu_percent(interval=None)
            ram      = psutil.virtual_memory()
            disk     = psutil.disk_usage("/")
            specs += [
                ("CPU USAGE", f"{cpu_pct:5.1f} %"),
                ("RAM",       f"{ram.used/(1024**3):.1f}/{ram.total/(1024**3):.1f} GB"),
                ("RAM FREE",  f"{ram.available/(1024**3):.1f} GB"),
                ("DISK",      f"{disk.used/(1024**3):.0f}/{disk.total/(1024**3):.0f} GB"),
            ]
            # Mejora 15 — Batería del portátil
            try:
                bat = psutil.sensors_battery()
                if bat is not None:
                    pct_b   = int(bat.percent)
                    plug    = "⚡" if bat.power_plugged else "🔋"
                    bat_col = "LOW" if pct_b < 20 else ("OK" if pct_b < 80 else "FULL")
                    specs.append(("BATTERY", f"{plug} {pct_b}% {bat_col}"))
            except Exception:
                pass
        except ImportError:
            specs += [("PSUTIL", "NOT INSTALLED")]
        specs += [
            ("OS",      platform.system() + " " + platform.release()[:8]),
            ("ARCH",    platform.machine()),
            ("PYTHON",  platform.python_version()),
            ("UPTIME",  time.strftime("%H:%M:%S")),
            ("THEME",   CURRENT_THEME.upper()),
            ("STATE",   self._jarvis_state),
        ]
        return specs

    def _draw_specs_panel(self, c, W, H):
        PW = int(W * 0.16); PH = int(H * 0.55); PX = 12; PY = 75; PAD = 10; LH = 18
        pr, pg, pb = self._pri_rgb
        c.create_rectangle(PX, PY, PX+PW, PY+PH, fill=C_DIMMER, outline=C_MID, width=1)
        c.create_text(PX+PW//2, PY+PAD+6, text="[ SYS SPECS ]", fill=C_PRI, font=("Courier", 8, "bold"), anchor="n")
        c.create_line(PX+4, PY+PAD+20, PX+PW-4, PY+PAD+20, fill=C_MID, width=1)
        y0 = PY + PAD + 28
        for i, (key, val) in enumerate(self._specs_cache):
            ky = y0 + i * (LH + 2)
            if ky + LH > PY + PH - 8:
                break
            c.create_text(PX+PAD, ky, text=key, fill=C_MID, font=("Courier", 7, "bold"), anchor="nw")
            vcol = C_PRI
            if key == "CPU USAGE":
                try:
                    pct = float(val.strip().replace("%", ""))
                    vcol = C_RED if pct > 80 else (C_ACC if pct > 50 else C_GREEN)
                except Exception:
                    pass
            elif key == "STATE":
                vcol = C_ACC2
            c.create_text(PX+PW-PAD, ky, text=val, fill=vcol, font=("Courier", 7), anchor="ne")
            c.create_line(PX+4, ky+LH, PX+PW-4, ky+LH, fill=self._ac(pr,pg,pb,18), width=1)
        blen = 8; bc = self._ac(pr, pg, pb, 180)
        for bx, by, sdx, sdy in [(PX,PY,1,1),(PX+PW,PY,-1,1),(PX,PY+PH,1,-1),(PX+PW,PY+PH,-1,-1)]:
            c.create_line(bx, by, bx+sdx*blen, by, fill=bc, width=2)
            c.create_line(bx, by, bx, by+sdy*blen, fill=bc, width=2)

    def _draw_guide_panel(self, c, W, H):
        PW = int(W * 0.16); PH = int(H * 0.65); PX = W-PW-12; PY = 75; PAD = 10; LH = 15
        pr, pg, pb = self._pri_rgb
        COMMANDS = [
            ("VOICE",""),("  Wake word",'"Jarvis"'),("  Mute","F4"),("",""),
            ("BROWSER",""),("  Open web","busca X"),("  YouTube","pon video X"),("",""),
            ("SISTEMA",""),("  Apps","abre X"),("  Captura","screenshot"),("  Volumen","sube/baja"),("",""),
            ("ARCHIVOS",""),("  Buscar","encuentra X"),("  Crear","crea archivo"),("",""),
            ("CÓDIGO",""),("  Ayuda","ayúdame con"),("  Ejecutar","corre script"),("",""),
        ]
        c.create_rectangle(PX, PY, PX+PW, PY+PH, fill=C_DIMMER, outline=C_MID, width=1)
        c.create_text(PX+PW//2, PY+PAD+6, text="[ COMANDOS ]", fill=C_PRI, font=("Courier", 8, "bold"), anchor="n")
        c.create_line(PX+4, PY+PAD+20, PX+PW-4, PY+PAD+20, fill=C_MID, width=1)
        y0 = PY + PAD + 28
        for i, (key, val) in enumerate(COMMANDS):
            ky = y0 + i * (LH + 2)
            if ky + LH > PY + PH - 8:
                break
            if key == "" and val == "":
                continue
            is_header = not key.startswith(" ") and val == ""
            if is_header:
                c.create_text(PX+PAD, ky, text=f"▸ {key}", fill=C_ACC2, font=("Courier", 7, "bold"), anchor="nw")
            else:
                c.create_text(PX+PAD, ky, text=key, fill=C_MID, font=("Courier", 7), anchor="nw")
                if val:
                    c.create_text(PX+PW-PAD, ky, text=val, fill=C_PRI, font=("Courier", 7), anchor="ne")
        blen = 8; bc = self._ac(pr, pg, pb, 180)
        for bx, by, sdx, sdy in [(PX,PY,1,1),(PX+PW,PY,-1,1),(PX,PY+PH,1,-1),(PX+PW,PY+PH,-1,-1)]:
            c.create_line(bx, by, bx+sdx*blen, by, fill=bc, width=2)
            c.create_line(bx, by, bx, by+sdy*blen, fill=bc, width=2)

    # ── Lluvia de caracteres ───────────────────────────────────────────────────
    def _init_rain(self):
        CHAR_W = 14
        ZONE_W = int(self.W * 0.18)
        self._rain_zone_w = ZONE_W
        for side in ("left", "right"):
            drops = []
            for i in range(ZONE_W // CHAR_W):
                x = i * CHAR_W + CHAR_W // 2 if side == "left" else (self.W - ZONE_W) + i * CHAR_W + CHAR_W // 2
                drops.append({
                    "x": x, "y": random.randint(-self.H, 0),
                    "spd": random.uniform(8, 22),
                    "trail": [], "trail_len": random.randint(6, 18),
                    "char": random.choice(self._rain_chars),
                })
            if side == "left":
                self._rain_drops_left = drops
            else:
                self._rain_drops_right = drops
        self._rain_initialized = True

    def _update_rain(self):
        if not self._rain_initialized:
            self._init_rain()
            return
        for drop in self._rain_drops_left + self._rain_drops_right:
            drop["trail"].append((drop["y"], drop["char"]))
            if len(drop["trail"]) > drop["trail_len"]:
                drop["trail"].pop(0)
            drop["y"]   += drop["spd"]
            drop["char"]  = random.choice(self._rain_chars)
            if drop["y"] > self.H + 20:
                drop["y"]         = random.randint(-120, -10)
                drop["spd"]       = random.uniform(8, 22)
                drop["trail"]     = []
                drop["trail_len"] = random.randint(6, 18)

    def _draw_rain(self, c):
        if not self._rain_initialized:
            return
        ZONE_W = self._rain_zone_w
        pr, pg, pb = self._pri_rgb
        for drop, is_left in ([(d, True) for d in self._rain_drops_left] + [(d, False) for d in self._rain_drops_right]):
            x = drop["x"]
            if is_left and x > ZONE_W:
                continue
            if not is_left and x < (self.W - ZONE_W):
                continue
            tlen = max(1, len(drop["trail"]))
            for idx, (ty, tchar) in enumerate(drop["trail"]):
                frac  = (idx + 1) / tlen
                alpha = max(0, int(200 * frac * frac))
                color = "#ffffff" if idx == tlen - 1 else self._ac(pr, pg, pb, alpha)
                if 0 < ty < self.H:
                    c.create_text(x, ty, text=tchar, fill=color, font=("Courier", 11, "bold"))
            if 0 < drop["y"] < self.H:
                c.create_text(x, drop["y"], text=drop["char"], fill="#ffffff", font=("Courier", 11, "bold"))

    # ── Bucle de animación ─────────────────────────────────────────────────────
    def _animate(self):
        self.tick += 1
        t   = self.tick
        now = time.time()

        if now - self.last_t > (0.14 if self.speaking else 0.55):
            if self.speaking:
                self.target_scale = random.uniform(1.05, 1.11)
                self.target_halo  = random.uniform(138, 182)
            elif self.muted:
                self.target_scale = random.uniform(0.998, 1.001)
                self.target_halo  = random.uniform(20, 32)
            else:
                self.target_scale = random.uniform(1.001, 1.007)
                self.target_halo  = random.uniform(50, 68)
            self.last_t = now

        sp = 0.35 if self.speaking else 0.16
        self.scale  += (self.target_scale - self.scale) * sp
        self.halo_a += (self.target_halo  - self.halo_a) * sp

        for i, spd in enumerate([1.2, -0.8, 1.9] if self.speaking else [0.5, -0.3, 0.82]):
            self.rings_spin[i] = (self.rings_spin[i] + spd) % 360

        self.scan_angle  = (self.scan_angle  + (2.8 if self.speaking else 1.2)) % 360
        self.scan2_angle = (self.scan2_angle + (-1.7 if self.speaking else -0.68)) % 360

        pspd  = 3.8 if self.speaking else 1.8
        limit = self.FACE_SZ * 0.72
        new_p = [r + pspd for r in self.pulse_r if r + pspd < limit]
        if len(new_p) < 3 and random.random() < (0.06 if self.speaking else 0.022):
            new_p.append(0.0)
        self.pulse_r = new_p

        if t % 20 == 0:
            self.status_blink = not self.status_blink

        # Actualizar specs solo cada _SPECS_INTERVAL frames
        if t - self._specs_tick >= self._SPECS_INTERVAL:
            self._specs_cache = self._get_sys_specs()
            self._specs_tick  = t

        self._update_rain()
        self._draw()
        self.root.after(self._FRAME_MS, self._animate)   # 30 fps en vez de 60+

    # ── Dibujado principal ─────────────────────────────────────────────────────
    def _draw(self):
        c    = self.bg
        W, H = self.W, self.H
        FCX  = self.FCX
        FCY  = self.FCY
        FW   = self.FACE_SZ
        t    = self.tick
        pr, pg, pb = self._pri_rgb

        c.delete("all")
        c.configure(bg=C_BG)

        # Grid de fondo — una sola línea horizontal + una vertical cada N px
        # MUCHO más rápido que crear miles de rectángulos 1×1 individuales
        for x in range(0, W, 44):
            c.create_line(x, 0, x, H, fill=C_DIMMER, width=1)
        for y in range(0, H, 44):
            c.create_line(0, y, W, y, fill=C_DIMMER, width=1)

        self._draw_rain(c)

        # Halo exterior
        for r in range(int(FW * 0.54), int(FW * 0.28), -22):
            frac = 1.0 - (r - FW * 0.28) / (FW * 0.26)
            ga   = max(0, min(255, int(self.halo_a * 0.09 * frac)))
            c.create_oval(FCX-r, FCY-r, FCX+r, FCY+r, outline=self._pri_ac(ga), width=2)

        # Pulsos
        for pr_r in self.pulse_r:
            pa = max(0, int(220 * (1.0 - pr_r / (FW * 0.72))))
            r  = int(pr_r)
            if self.muted:
                color = self._ac(255, 30, 80, pa // 3)
            else:
                color = self._pri_ac(pa)
            c.create_oval(FCX-r, FCY-r, FCX+r, FCY+r, outline=color, width=2)

        # Anillos giratorios
        mute_col_base = (255, 30, 80)
        for idx, (r_frac, w_ring, arc_l, gap) in enumerate([(0.47,3,110,75),(0.39,2,75,55),(0.31,1,55,38)]):
            ring_r = int(FW * r_frac)
            base_a = self.rings_spin[idx]
            a_val  = max(0, min(255, int(self.halo_a * (1.0 - idx * 0.18))))
            col    = self._ac(*mute_col_base, a_val) if self.muted else self._pri_ac(a_val)
            for s in range(360 // (arc_l + gap)):
                start = (base_a + s * (arc_l + gap)) % 360
                c.create_arc(FCX-ring_r, FCY-ring_r, FCX+ring_r, FCY+ring_r,
                             start=start, extent=arc_l, outline=col, width=w_ring, style="arc")

        # Barrido
        sr       = int(FW * 0.49)
        scan_a   = min(255, int(self.halo_a * 1.4))
        arc_ext  = 70 if self.speaking else 42
        scan_col = self._ac(255, 30, 80, scan_a) if self.muted else self._pri_ac(scan_a)
        c.create_arc(FCX-sr, FCY-sr, FCX+sr, FCY+sr, start=self.scan_angle,  extent=arc_ext, outline=scan_col, width=3, style="arc")
        c.create_arc(FCX-sr, FCY-sr, FCX+sr, FCY+sr, start=self.scan2_angle, extent=arc_ext, outline=self._ac(255,100,0,scan_a//2), width=2, style="arc")

        # Marcas de grado
        t_out = int(FW * 0.495)
        t_in  = int(FW * 0.472)
        a_mk  = self._pri_ac(155)
        for deg in range(0, 360, 10):
            rad = math.radians(deg)
            inn = t_in if deg % 30 == 0 else t_in + 5
            c.create_line(FCX + t_out*math.cos(rad), FCY - t_out*math.sin(rad),
                          FCX + inn*math.cos(rad),   FCY - inn*math.sin(rad),
                          fill=a_mk, width=1)

        # Crosshair
        ch_r = int(FW * 0.50)
        gap  = int(FW * 0.15)
        ch_a = self._pri_ac(int(self.halo_a * 0.55))
        for x1, y1, x2, y2 in [(FCX-ch_r,FCY,FCX-gap,FCY),(FCX+gap,FCY,FCX+ch_r,FCY),(FCX,FCY-ch_r,FCX,FCY-gap),(FCX,FCY+gap,FCX,FCY+ch_r)]:
            c.create_line(x1, y1, x2, y2, fill=ch_a, width=1)

        # Esquinas
        blen = 22; bc = self._pri_ac(200)
        hl = FCX - FW//2; hr = FCX + FW//2; ht = FCY - FW//2; hb = FCY + FW//2
        for bx, by, sdx, sdy in [(hl,ht,1,1),(hr,ht,-1,1),(hl,hb,1,-1),(hr,hb,-1,-1)]:
            c.create_line(bx, by, bx+sdx*blen, by, fill=bc, width=2)
            c.create_line(bx, by, bx, by+sdy*blen, fill=bc, width=2)

        # Cara / orb
        if self._has_face and self._face_pil:
            fw = int(FW * self.scale)
            if self._face_scale_cache is None or abs(self._face_scale_cache[0] - self.scale) > 0.004:
                scaled = self._face_pil.resize((fw, fw), Image.BILINEAR)
                self._face_scale_cache = (self.scale, ImageTk.PhotoImage(scaled))
            c.create_image(FCX, FCY, image=self._face_scale_cache[1])
        else:
            orb_r = int(FW * 0.27 * self.scale)
            orb_color = (255, 30, 80) if self.muted else (pr, pg, pb)
            for i in range(7, 0, -1):
                r2 = int(orb_r * i / 7)
                ga = max(0, min(255, int(self.halo_a * 1.1 * i/7)))
                c.create_oval(FCX-r2, FCY-r2, FCX+r2, FCY+r2,
                              fill=self._ac(int(orb_color[0]*i/7), int(orb_color[1]*i/7), int(orb_color[2]*i/7), ga),
                              outline="")

        # Header
        c.create_rectangle(0, 0, W, 62, fill=C_BG, outline="")
        c.create_line(0, 62, W, 62, fill=C_MID, width=1)
        c.create_text(W//2, 22, text=SYSTEM_NAME,                              fill=C_PRI, font=("Courier", 18, "bold"))
        c.create_text(W//2, 44, text="Just A Rather Very Intelligent System",  fill=C_MID, font=("Courier", 9))
        c.create_text(16,   31, text=MODEL_BADGE,                              fill=C_DIM, font=("Courier", 9), anchor="w")
        c.create_text(W-16, 31, text=time.strftime("%H:%M:%S"),                fill=C_PRI, font=("Courier", 14, "bold"), anchor="e")

        # Mejora 10 — Nombre del usuario logueado en el header
        if getattr(self, "current_user", None):
            c.create_text(16, 52, text=f"● {self.current_user.upper()}", fill=C_GREEN, font=("Courier", 8, "bold"), anchor="w")
        # Estado
        sy = FCY + FW//2 + 45
        if self.muted:
            stat, sc = "⊘ MUTED", C_MUTED
        elif self.speaking:
            stat, sc = "● SPEAKING", C_ACC
        elif self._jarvis_state == "THINKING":
            sym = "◈" if self.status_blink else "◇"; stat, sc = f"{sym} THINKING", C_ACC2
        elif self._jarvis_state == "PROCESSING":
            sym = "▷" if self.status_blink else "▶"; stat, sc = f"{sym} PROCESSING", C_ACC2
        elif self._jarvis_state == "LISTENING":
            sym = "●" if self.status_blink else "○"; stat, sc = f"{sym} LISTENING", C_GREEN
        else:
            sym = "●" if self.status_blink else "○"; stat, sc = f"{sym} {self.status_text}", C_PRI
        c.create_text(W//2, sy, text=stat, fill=sc, font=("Courier", 11, "bold"))

        # Barra de ondas
        wy = sy + 22; N = 32; BH = 18; bw = 8
        wx0 = (W - N * bw) // 2
        for i in range(N):
            if self.muted:
                hb_val, col = 2, C_MUTED
            elif self.speaking:
                hb_val = random.randint(3, BH); col = C_PRI if hb_val > BH * 0.6 else C_MID
            else:
                hb_val = int(3 + 2 * math.sin(t * 0.08 + i * 0.55)); col = C_DIM
            bx = wx0 + i * bw
            c.create_rectangle(bx, wy+BH-hb_val, bx+bw-1, wy+BH, fill=col, outline="")

        # Footer
        c.create_rectangle(0, H-28, W, H, fill=C_BG, outline="")
        c.create_line(0, H-28, W, H-28, fill=C_DIM, width=1)
        c.create_text(W-16, H-14, fill=C_DIM, font=("Courier", 8), text="[F4] MUTE", anchor="e")
        c.create_text(W//2, H-14, fill=C_DIM, font=("Courier", 8), text="FatihMakes Industries  ·  CLASSIFIED  ·  MARK XXXV")

        # Paneles laterales
        self._draw_specs_panel(c, W, H)
        self._draw_guide_panel(c, W, H)

    # ── Log / typing ───────────────────────────────────────────────────────────
    def write_log(self, text: str):
        self.typing_queue.append(text)
        tl = text.lower()
        if tl.startswith("you:"):
            self.set_state("PROCESSING")
        elif tl.startswith("jarvis:") or tl.startswith("ai:"):
            self.set_state("SPEAKING")
        if not self.is_typing:
            self._start_typing()

    def _start_typing(self):
        if not self.typing_queue:
            self.is_typing = False
            if not self.speaking and not self.muted:
                self.set_state("LISTENING")
            return
        self.is_typing = True
        text = self.typing_queue.popleft()
        tl   = text.lower()
        if tl.startswith("you:"):          tag = "you"
        elif tl.startswith("jarvis:") or tl.startswith("ai:"): tag = "ai"
        elif tl.startswith("err:") or "error" in tl or "failed" in tl: tag = "err"
        else: tag = "sys"
        self.log_text.configure(state="normal")
        self._type_char(text, 0, tag)

    def _type_char(self, text, i, tag):
        if i < len(text):
            self.log_text.insert(tk.END, text[i], tag)
            self.log_text.see(tk.END)
            self.root.after(8, self._type_char, text, i+1, tag)
        else:
            self.log_text.insert(tk.END, "\n")
            self.log_text.configure(state="disabled")
            self.root.after(25, self._start_typing)

    # ── API / setup ────────────────────────────────────────────────────────────
    def _api_keys_exist(self):
        return API_FILE.exists()

    def wait_for_api_key(self):
        while not self._api_key_ready:
            time.sleep(0.1)

    def _show_setup_ui(self):
        pass

    def _save_api_keys(self):
        pass

    # ── Bandeja del sistema ────────────────────────────────────────────────────
    def _minimize_to_tray(self):
        self.root.withdraw()
        self._create_system_tray()

    def _create_system_tray(self):
        try:
            import pystray
            icon_path = Path("face.png")
            icon_img  = Image.open(icon_path).resize((64, 64)) if icon_path.exists() else Image.new("RGB", (64, 64), "#00d4ff")
            self.tray_icon = pystray.Icon(
                name="JARVIS", icon=icon_img, title="J.A.R.V.I.S — MARK XXXV",
                menu=pystray.Menu(
                    pystray.MenuItem("Abrir JARVIS",    self._restore_window, default=True),
                    pystray.MenuItem("Silenciar JARVIS", self._toggle_mute),
                    pystray.MenuItem("Salir",            self._exit_app),
                )
            )
            threading.Thread(target=self.tray_icon.run, daemon=True).start()
        except Exception as e:
            print(f"Error bandeja: {e}")

    def _restore_window(self):
        self.root.deiconify()
        self.root.attributes("-fullscreen", True)

    def _exit_app(self):
        if hasattr(self, "tray_icon"):
            self.tray_icon.stop()
        os._exit(0)

    def _toggle_fullscreen(self, event=None):
        self.fullscreen = not self.fullscreen
        self.root.attributes("-fullscreen", self.fullscreen)

    def start_speaking(self):
        self.set_state("SPEAKING")

    def stop_speaking(self):
        if not self.muted:
            self.set_state("LISTENING")

    def _toggle_jarvis_mute(self):
        self._toggle_mute()


if __name__ == "__main__":
    app = JarvisUI("face.png")
    app.root.mainloop()
