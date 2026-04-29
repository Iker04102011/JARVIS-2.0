# backup_manager.py
from pathlib import Path
from datetime import datetime
import shutil

BASE_DIR = Path(__file__).parent
MEMORY_FILE = BASE_DIR / "memory" / "long_term.json"
BACKUP_DIR = BASE_DIR / "backups"

def create_backup():
    """Crea una copia de seguridad de la memoria"""
    BACKUP_DIR.mkdir(exist_ok=True)
    
    if MEMORY_FILE.exists():
        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M")
        backup_path = BACKUP_DIR / f"long_term_backup_{timestamp}.json"
        shutil.copy2(MEMORY_FILE, backup_path)
        print(f"✅ Backup creado: backups/long_term_backup_{timestamp}.json")
        return True
    else:
        print("⚠️ No se encontró el archivo de memoria.")
        return False

# Auto-ejecutar backup al importar
if __name__ == "__main__":
    create_backup()