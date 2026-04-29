"""
Mejora 44 — Empaquetado como .exe con instalador
Ejecuta este script para generar JARVIS.exe en la carpeta dist/.

Uso:
  python extras/build_exe.py

Requiere:
  pip install pyinstaller
  (el resto de dependencias ya deben estar instaladas)
"""
import subprocess
import sys
import shutil
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def check_pyinstaller():
    try:
        import PyInstaller
        return True
    except ImportError:
        return False


def install_pyinstaller():
    print("[Build] Instalando PyInstaller...")
    subprocess.run([sys.executable, "-m", "pip", "install", "pyinstaller", "--quiet"], check=True)
    print("[Build] PyInstaller instalado ✅")


def clean_previous():
    for folder in ["dist", "build"]:
        p = BASE_DIR / folder
        if p.exists():
            shutil.rmtree(p)
            print(f"[Build] Carpeta '{folder}' limpiada")
    spec = BASE_DIR / "JARVIS.spec"
    if spec.exists():
        spec.unlink()


def build():
    print("\n[Build] 🔨 Construyendo JARVIS.exe...\n")

    # Archivos de datos a incluir en el exe
    datas = [
        (str(BASE_DIR / "core" / "prompt.txt"),   "core"),
        (str(BASE_DIR / "config" / "api_keys.json"), "config"),
        (str(BASE_DIR / "memory"),                "memory"),
    ]
    face_png = BASE_DIR / "face.png"
    if face_png.exists():
        datas.append((str(face_png), "."))

    # Módulos ocultos que PyInstaller no detecta automáticamente
    hidden_imports = [
        "sounddevice", "soundfile", "PIL", "PIL.Image", "PIL.ImageTk", "PIL.ImageDraw",
        "google.genai", "google.generativeai",
        "psutil", "tkinter", "tkinter.ttk",
        "actions.autonomous_agent",
        "extras.web_dashboard",
        "extras.rest_api",
        "extras.voice_cloner",
    ]

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",                          # un solo .exe
        "--windowed",                         # sin ventana de consola (GUI)
        "--name", "JARVIS",
        "--icon", str(face_png) if face_png.exists() else "NONE",
        "--distpath", str(BASE_DIR / "dist"),
        "--workpath", str(BASE_DIR / "build"),
        "--specpath", str(BASE_DIR),
        "--clean",
        "--noconfirm",
    ]

    for src, dst in datas:
        cmd += ["--add-data", f"{src};{dst}"]

    for hi in hidden_imports:
        cmd += ["--hidden-import", hi]

    cmd.append(str(BASE_DIR / "main.py"))

    result = subprocess.run(cmd, cwd=str(BASE_DIR))

    if result.returncode == 0:
        exe_path = BASE_DIR / "dist" / "JARVIS.exe"
        size_mb  = exe_path.stat().st_size / (1024 * 1024) if exe_path.exists() else 0
        print(f"\n✅ JARVIS.exe generado correctamente")
        print(f"   Ubicación: {exe_path}")
        print(f"   Tamaño:    {size_mb:.1f} MB")
        print(f"\n💡 Copia la carpeta 'dist/JARVIS.exe' y 'config/api_keys.json'")
        print(f"   al PC de destino. No necesita Python instalado.\n")
    else:
        print("\n❌ Error durante el build. Revisa los mensajes de arriba.")
        sys.exit(1)


def create_installer_bat():
    """Crea un .bat de instalación rápida en Windows."""
    bat_content = """@echo off
title JARVIS — Instalador
echo.
echo  J.A.R.V.I.S — Instalador automatico
echo  =====================================
echo.

:: Verificar Python
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python no esta instalado.
    echo Descarga Python desde https://python.org
    pause
    exit /b 1
)

echo [1/3] Instalando dependencias...
pip install -r requirements.txt --quiet
if errorlevel 1 (
    echo ERROR instalando dependencias.
    pause
    exit /b 1
)

echo [2/3] Creando acceso directo en el escritorio...
powershell -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut([Environment]::GetFolderPath('Desktop') + '\\JARVIS.lnk'); $s.TargetPath = '%~dp0start.bat'; $s.WorkingDirectory = '%~dp0'; $s.Save()"

echo [3/3] Configurando arranque automatico...
:: Opcional: arrancar con Windows
:: schtasks /create /tn "JARVIS" /tr "%~dp0start.bat" /sc onlogon /f >nul

echo.
echo  Instalacion completada!
echo  Ejecuta JARVIS desde el acceso directo del escritorio.
echo.
pause
"""
    bat_path = BASE_DIR / "install.bat"
    bat_path.write_text(bat_content, encoding="utf-8")
    print(f"[Build] Instalador generado: {bat_path}")


if __name__ == "__main__":
    print("=" * 50)
    print("  JARVIS — Build System")
    print("=" * 50)

    if not check_pyinstaller():
        install_pyinstaller()

    clean_previous()
    create_installer_bat()
    build()
