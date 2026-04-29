# actions/gesture_recognition.py
import time
from pathlib import Path
# cv2 y mediapipe se importan lazy al llamar gesture_recognition()

class GestureRecognizer:
    def __init__(self, player=None):
        self.player = player
        self.mp_hands = mp.solutions.hands
        self.mp_draw = mp.solutions.drawing_utils
        self.hands = self.mp_hands.Hands(
            static_image_mode=False,
            max_num_hands=2,
            min_detection_confidence=0.75,
            min_tracking_confidence=0.6
        )
        self.cap = None
        self.running = False
        self.last_gesture = None
        self.gesture_cooldown = time.time()

    def detect_gesture(self, hand_landmarks):
        """Detecta gestos comunes con la mano"""
        if not hand_landmarks:
            return "none"

        # Puntos clave
        thumb_tip = hand_landmarks.landmark[4]
        index_tip = hand_landmarks.landmark[8]
        middle_tip = hand_landmarks.landmark[12]
        ring_tip = hand_landmarks.landmark[16]
        pinky_tip = hand_landmarks.landmark[20]

        # Pulgar arriba (Thumbs Up)
        if thumb_tip.y < index_tip.y - 0.08:
            return "thumbs_up"

        # Pulgar abajo (Thumbs Down)
        if thumb_tip.y > index_tip.y + 0.15:
            return "thumbs_down"

        # Mano abierta (saludo / stop)
        if index_tip.y < thumb_tip.y and middle_tip.y < thumb_tip.y:
            return "hand_open"

        # Puño cerrado
        if (index_tip.y > thumb_tip.y and 
            middle_tip.y > thumb_tip.y and 
            ring_tip.y > thumb_tip.y and 
            pinky_tip.y > thumb_tip.y):
            return "fist"

        # Señal de paz / victoria (dedos índice y medio levantados)
        if (index_tip.y < middle_tip.y - 0.05 and 
            pinky_tip.y > middle_tip.y):
            return "peace"

        # OK (círculo con pulgar e índice)
        distance_thumb_index = ((thumb_tip.x - index_tip.x)**2 + 
                               (thumb_tip.y - index_tip.y)**2)**0.5
        if distance_thumb_index < 0.08:
            return "ok"

        return "hand_detected"

    def start(self):
        """Inicia la detección de gestos en tiempo real"""
        self.cap = cv2.VideoCapture(0)
        if not self.cap.isOpened():
            return "❌ No se pudo abrir la cámara"

        self.running = True
        print("[Gestos] 🎥 Reconocimiento de gestos activado - Presiona 'q' para salir")

        while self.running:
            ret, frame = self.cap.read()
            if not ret:
                break

            frame = cv2.flip(frame, 1)
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = self.hands.process(rgb_frame)

            current_gesture = "none"

            if results.multi_hand_landmarks:
                for hand_landmarks in results.multi_hand_landmarks:
                    self.mp_draw.draw_landmarks(frame, hand_landmarks, self.mp_hands.HAND_CONNECTIONS)
                    current_gesture = self.detect_gesture(hand_landmarks)

                    # Mostrar gesto en pantalla
                    cv2.putText(frame, f"Gesto: {current_gesture.upper()}", (10, 70),
                                cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 255, 0), 3)

            # Enviar gesto detectado a JARVIS
            if current_gesture != "none" and current_gesture != self.last_gesture:
                if time.time() - self.gesture_cooldown > 1.5:  # cooldown para evitar spam
                    if self.player:
                        self.player.write_log(f"🎭 Gesto detectado: {current_gesture}")
                    self.last_gesture = current_gesture
                    self.gesture_cooldown = time.time()

            cv2.imshow("JARVIS - Gesture Recognition", frame)

            if cv2.waitKey(1) & 0xFF == ord('q'):
                break

        self.stop()

    def stop(self):
        self.running = False
        if self.cap:
            self.cap.release()
        cv2.destroyAllWindows()
        print("[Gestos] Cámara cerrada")

# Función que llama JARVIS
def gesture_recognition(parameters=None, player=None):
    import cv2
import mediapipe as mp
    recognizer = GestureRecognizer(player=player)
    recognizer.start()
    return "✅ Reconocimiento de gestos activado. Usa tu mano frente a la cámara."