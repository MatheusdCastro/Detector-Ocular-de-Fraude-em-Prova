import time
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision

from .head_pose import LANDMARK_IDS, estimate_head_pose
from .smoothing import ExponentialSmoothing

MODEL_PATH = Path(__file__).parent / "trained_models" / "face_landmarker.task"

# Pontos da malha de 478 landmarks do MediaPipe (468 do rosto + 10 da íris).
# "left"/"right" seguem a imagem (olho "left" = olho direito da pessoa), como no
# código original baseado em dlib.
IRIS_CENTER_LEFT = 468
IRIS_CENTER_RIGHT = 473
# Cantos do olho, ordenados da esquerda para a direita da imagem.
EYE_CORNERS_LEFT = (33, 133)
EYE_CORNERS_RIGHT = (362, 263)
# Pálpebras superior e inferior.
EYE_LIDS_LEFT = (159, 145)
EYE_LIDS_RIGHT = (386, 374)
EYE_CONTOUR_LEFT = [33, 246, 161, 160, 159, 158, 157, 173, 133, 155, 154, 153, 145, 144, 163, 7]
EYE_CONTOUR_RIGHT = [362, 398, 384, 385, 386, 387, 388, 466, 263, 249, 390, 373, 374, 380, 381, 382]


class GazeTracking:
    """
    This class tracks the user's gaze.
    It provides useful information like the position of the eyes
    and pupils and lets you know if the eyes are open or closed.

    Usa o MediaPipe Face Landmarker, que detecta o rosto, os 468 landmarks e os
    centros das íris num só modelo e continua funcionando com a cabeça virada.
    """

    # Limiares (em graus) para classificar a região do olhar. Valores iniciais,
    # a serem ajustados com testes reais.
    HORIZONTAL_THRESHOLD_DEG = 15
    VERTICAL_THRESHOLD_DEG = 10
    # Conversão aproximada do deslocamento da pupila (razão 0.5 = centro) em graus.
    EYE_DEGREES_PER_RATIO = 60
    # Pontuação (0 a 1) do blendshape eyeBlink acima da qual o olho conta como fechado.
    BLINK_THRESHOLD = 0.5
    # Fator da suavização temporal (0 a 1): maior segue o sinal bruto de perto.
    SMOOTHING_ALPHA = 0.4

    def __init__(self):
        self.frame = None
        self.landmarks = None  # array (478, 3): x, y em pixels e z na escala de x
        self.head_pose = None
        self._blink_scores = None
        self._last_timestamp_ms = -1

        # Suavização temporal das pupilas e das razões do olhar
        self._smooth_left = ExponentialSmoothing(alpha=self.SMOOTHING_ALPHA)
        self._smooth_right = ExponentialSmoothing(alpha=self.SMOOTHING_ALPHA)
        self._smooth_h = ExponentialSmoothing(alpha=self.SMOOTHING_ALPHA)
        self._smooth_v = ExponentialSmoothing(alpha=self.SMOOTHING_ALPHA)

        options = vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(MODEL_PATH)),
            running_mode=vision.RunningMode.VIDEO,
            num_faces=1,
            output_face_blendshapes=True,
        )
        self._landmarker = vision.FaceLandmarker.create_from_options(options)

    def close(self):
        """Releases the MediaPipe resources."""
        self._landmarker.close()

    @property
    def pupils_located(self):
        """Check that the pupils have been located"""
        return self.landmarks is not None

    def _analyze(self):
        """Detects the face and extracts the landmarks"""
        height, width = self.frame.shape[:2]
        rgb = np.ascontiguousarray(cv2.cvtColor(self.frame, cv2.COLOR_BGR2RGB))
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

        # O modo VIDEO exige timestamps estritamente crescentes.
        timestamp_ms = max(time.monotonic_ns() // 1_000_000, self._last_timestamp_ms + 1)
        self._last_timestamp_ms = timestamp_ms
        result = self._landmarker.detect_for_video(image, timestamp_ms)

        if not result.face_landmarks:
            self.landmarks = None
            self.head_pose = None
            self._blink_scores = None
            for smoother in (self._smooth_left, self._smooth_right, self._smooth_h, self._smooth_v):
                smoother.reset()
            return

        self.landmarks = np.array(
            [(p.x * width, p.y * height, p.z * width) for p in result.face_landmarks[0]],
            dtype=np.float64,
        )
        self.head_pose = estimate_head_pose(self.landmarks)

        self._smooth_left.update(tuple(self.landmarks[IRIS_CENTER_LEFT][:2]))
        self._smooth_right.update(tuple(self.landmarks[IRIS_CENTER_RIGHT][:2]))
        h_left, v_left = self._eye_ratios(IRIS_CENTER_LEFT, EYE_CORNERS_LEFT, EYE_LIDS_LEFT)
        h_right, v_right = self._eye_ratios(IRIS_CENTER_RIGHT, EYE_CORNERS_RIGHT, EYE_LIDS_RIGHT)
        self._smooth_h.update((h_left + h_right) / 2)
        self._smooth_v.update((v_left + v_right) / 2)

        self._blink_scores = None
        if result.face_blendshapes:
            scores = {c.category_name: c.score for c in result.face_blendshapes[0]}
            self._blink_scores = (scores.get("eyeBlinkLeft", 0.0), scores.get("eyeBlinkRight", 0.0))

    def refresh(self, frame):
        """Refreshes the frame and analyzes it.

        Arguments:
            frame (numpy.ndarray): The frame to analyze (BGR)
        """
        self.frame = frame
        self._analyze()

    def pupil_left_coords(self):
        """Returns the coordinates of the left pupil (left in the image)"""
        if self.pupils_located:
            x, y = self._smooth_left.value
            return (int(round(x)), int(round(y)))

    def pupil_right_coords(self):
        """Returns the coordinates of the right pupil (right in the image)"""
        if self.pupils_located:
            x, y = self._smooth_right.value
            return (int(round(x)), int(round(y)))

    def _eye_ratios(self, iris, corners, lids):
        """Position of the iris inside one eye as (horizontal, vertical), each
        between 0 and 1. Measured along the eye axis (corner to corner) and its
        perpendicular (lid to lid), so it stays valid when the head is tilted.
        """
        left, right = self.landmarks[corners[0]][:2], self.landmarks[corners[1]][:2]
        top, bottom = self.landmarks[lids[0]][:2], self.landmarks[lids[1]][:2]
        center = self.landmarks[iris][:2]

        axis = right - left
        horizontal = np.dot(center - left, axis) / np.dot(axis, axis)

        normal = np.array([-axis[1], axis[0]])
        if normal[1] < 0:  # garante que a normal aponte para baixo
            normal = -normal
        lid_span = np.dot(bottom - top, normal)
        vertical = np.dot(center - top, normal) / lid_span if lid_span > 0 else 0.5
        return float(horizontal), float(vertical)

    def horizontal_ratio(self):
        """Returns a smoothed number between 0.0 and 1.0 that indicates the
        horizontal direction of the gaze. The extreme right is 0.0,
        the center is 0.5 and the extreme left is 1.0
        """
        if self.pupils_located:
            return self._smooth_h.value

    def vertical_ratio(self):
        """Returns a smoothed number between 0.0 and 1.0 that indicates the
        vertical direction of the gaze. The extreme top is 0.0,
        the center is 0.5 and the extreme bottom is 1.0
        """
        if self.pupils_located:
            return self._smooth_v.value

    def is_right(self):
        """Returns true if the user is looking to the right"""
        if self.pupils_located:
            return self.horizontal_ratio() <= 0.35

    def is_left(self):
        """Returns true if the user is looking to the left"""
        if self.pupils_located:
            return self.horizontal_ratio() >= 0.65

    def is_center(self):
        """Returns true if the user is looking at the center"""
        if self.pupils_located:
            return self.is_right() is not True and self.is_left() is not True

    def is_blinking(self):
        """Returns true if the user closes his eyes"""
        if self.pupils_located and self._blink_scores is not None:
            return sum(self._blink_scores) / 2 > self.BLINK_THRESHOLD
        return False

    def gaze_angles(self):
        """Returns (yaw, pitch) in degrees combining the head pose with the
        pupil position inside the eyes. Yaw is positive to the person's right
        and pitch is positive when looking up. Returns None if the head pose
        or the pupils are unavailable.
        """
        if self.head_pose is None or not self.pupils_located:
            return None

        eye_yaw = (0.5 - self.horizontal_ratio()) * self.EYE_DEGREES_PER_RATIO
        eye_pitch = (0.5 - self.vertical_ratio()) * self.EYE_DEGREES_PER_RATIO
        return (self.head_pose.yaw + eye_yaw, self.head_pose.pitch + eye_pitch)

    def gaze_region(self):
        """Returns the region being looked at as (horizontal, vertical), where
        horizontal is "left", "center" or "right" and vertical is "up",
        "center" or "down". Returns None if it can't be determined.
        """
        angles = self.gaze_angles()
        if angles is None:
            return None

        yaw, pitch = angles
        if yaw >= self.HORIZONTAL_THRESHOLD_DEG:
            horizontal = "right"
        elif yaw <= -self.HORIZONTAL_THRESHOLD_DEG:
            horizontal = "left"
        else:
            horizontal = "center"

        if pitch >= self.VERTICAL_THRESHOLD_DEG:
            vertical = "up"
        elif pitch <= -self.VERTICAL_THRESHOLD_DEG:
            vertical = "down"
        else:
            vertical = "center"

        return (horizontal, vertical)

    def annotated_frame(self):
        """Returns the main frame with pupils highlighted"""
        frame = self.frame.copy()

        if self.landmarks is None:
            return frame

        color = (0, 255, 0)
        for x, y in (self.pupil_left_coords(), self.pupil_right_coords()):
            cv2.line(frame, (x - 5, y), (x + 5, y), color)
            cv2.line(frame, (x, y - 5), (x, y + 5), color)

        for contour in (EYE_CONTOUR_LEFT, EYE_CONTOUR_RIGHT):
            points = np.round(self.landmarks[contour][:, :2]).astype(np.int32)
            cv2.polylines(frame, [points], True, (255, 200, 0), 1)

        # Landmarks usados na pose da cabeça (testa, queixo e cantos externos dos olhos)
        for point_id in LANDMARK_IDS:
            x, y = np.round(self.landmarks[point_id][:2]).astype(int)
            cv2.circle(frame, (int(x), int(y)), 2, (0, 0, 255), -1)

        return frame
