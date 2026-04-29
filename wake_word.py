# wake_word.py - Versión Simple y Efectiva (Solo por nombre)
import sounddevice as sd
import numpy as np
import threading
import time
import collections
import re

class WakeWordDetector:
    def __init__(self, callback=None):
        self.callback = callback
        self.running = True
        self.buffer = collections.deque(maxlen=30)
        self.threshold = 0.085  # Sensibilidad de voz
        print("🎤 Wake Word activado: Solo responde cuando digas 'Jarvis'")

    def start(self):
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self):
        with sd.InputStream(samplerate=16000, channels=1, dtype='float32',
                            blocksize=1024, callback=self.audio_callback):
            while self.running:
                time.sleep(0.1)

    def audio_callback(self, indata, frames, time_info, status):
        volume = np.abs(indata).mean()
        self.buffer.append(volume)
        
        if len(self.buffer) < 15:
            return

        avg = sum(self.buffer) / len(self.buffer)
        
        # Detectar voz fuerte
        if volume > self.threshold and volume > avg * 2.8:
            print("🗣️ Voz detectada... esperando 'Jarvis'")

    # Esta función la llamaremos desde main.py cuando Gemini detecte la palabra
    def trigger(self):
        if self.callback:
            self.callback()


# Función auxiliar para comprobar si el usuario dijo "Jarvis"
def contains_wake_word(text: str) -> bool:
    text_lower = text.lower()
    wake_words = ["jarvis", "jarvís", "jervis", "jarviss"]
    return any(word in text_lower for word in wake_words)