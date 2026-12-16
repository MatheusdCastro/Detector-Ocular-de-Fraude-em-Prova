from pathlib import Path

import cv2
import dlib

from .calibration import Calibration
from .eye import Eye
from .smoothing import ExponentialSmoothing
from .head_pose import LANDMARK_IDS, HeadPoseEstimator


class GazeTracking:
    """
    This class tracks the user's gaze.
    It provides useful information like the position of the eyes
    and pupils and lets you know if the eyes are open or closed.
    """

    # Limiares (em graus) para classificar a região do olhar. Valores iniciais,
    # a serem ajustados com testes reais.
    HORIZONTAL_THRESHOLD_DEG = 15
    VERTICAL_THRESHOLD_DEG = 10
    # Conversão aproximada do deslocamento da pupila (razão 0.5 = centro) em graus.
    EYE_DEGREES_PER_RATIO = 60

    def __init__(self):
        self.frame = None
        self.eye_left = None
        self.eye_right = None
        self.landmarks = None
        self.head_pose = None
        self.calibration = Calibration()
        self._head_pose_estimator = HeadPoseEstimator()

        # Offsets de calibração (zerados até a calibração de tela ser feita)
        self._yaw_offset = 0.0
        self._pitch_offset = 0.0
        self.screen_calibrated = False

        # _face_detector is used to detect faces
        self._face_detector = dlib.get_frontal_face_detector()

        # _predictor is used to get facial landmarks of a given face
        model_path = Path(__file__).parent / "trained_models" / "shape_predictor_68_face_landmarks.dat"
        self._predictor = dlib.shape_predictor(str(model_path))

        # Suavização temporal
        self._smooth_left = ExponentialSmoothing(alpha=0.4)
        self._smooth_right = ExponentialSmoothing(alpha=0.4)
        self._smooth_h = ExponentialSmoothing(alpha=0.4)
        self._smooth_v = ExponentialSmoothing(alpha=0.4)

    @property
    def pupils_located(self):
        """Check that the pupils have been located"""
        try:
            int(self.eye_left.pupil.x)
            int(self.eye_left.pupil.y)
            int(self.eye_right.pupil.x)
            int(self.eye_right.pupil.y)
            return True
        except (AttributeError, TypeError):
            return False

    def _analyze(self):
        """Detects the face and initializes Eye objects"""
        frame = cv2.cvtColor(self.frame, cv2.COLOR_BGR2GRAY)
        faces = self._face_detector(frame)

        try:
            landmarks = self._predictor(frame, faces[0])
            self.landmarks = landmarks
            self.eye_left = Eye(frame, landmarks, 0, self.calibration)
            self.eye_right = Eye(frame, landmarks, 1, self.calibration)
            height, width = frame.shape[:2]
            self.head_pose = self._head_pose_estimator.estimate(landmarks, (width, height))

        except IndexError:
            self.landmarks = None
            self.head_pose = None
            self.eye_left = None
            self.eye_right = None

        # Atualiza valores suavizados
        if self.pupils_located:
            raw_left = (self.eye_left.origin[0] + self.eye_left.pupil.x,
                        self.eye_left.origin[1] + self.eye_left.pupil.y)
            raw_right = (self.eye_right.origin[0] + self.eye_right.pupil.x,
                         self.eye_right.origin[1] + self.eye_right.pupil.y)
            self._smooth_left.update(raw_left)
            self._smooth_right.update(raw_right)

            h_left = self.eye_left.pupil.x / (self.eye_left.center[0] * 2 - 10)
            h_right = self.eye_right.pupil.x / (self.eye_right.center[0] * 2 - 10)
            self._smooth_h.update((h_left + h_right) / 2)

            v_left = self.eye_left.pupil.y / (self.eye_left.center[1] * 2 - 10)
            v_right = self.eye_right.pupil.y / (self.eye_right.center[1] * 2 - 10)
            self._smooth_v.update((v_left + v_right) / 2)

    def refresh(self, frame):
        """Refreshes the frame and analyzes it.

        Arguments:
            frame (numpy.ndarray): The frame to analyze
        """
        self.frame = frame
        self._analyze()

    def pupil_left_coords(self):
        """Returns the smoothed coordinates of the left pupil"""
        if self.pupils_located and self._smooth_left.value is not None:
            x, y = self._smooth_left.value
            return (int(x), int(y))

    def pupil_right_coords(self):
        """Returns the smoothed coordinates of the right pupil"""
        if self.pupils_located and self._smooth_right.value is not None:
            x, y = self._smooth_right.value
            return (int(x), int(y))

    def horizontal_ratio(self):
        """Returns a smoothed number between 0.0 and 1.0 that indicates the
        horizontal direction of the gaze. The extreme right is 0.0,
        the center is 0.5 and the extreme left is 1.0
        """
        if self.pupils_located and self._smooth_h.value is not None:
            return self._smooth_h.value

    def vertical_ratio(self):
        """Returns a smoothed number between 0.0 and 1.0 that indicates the
        vertical direction of the gaze. The extreme top is 0.0,
        the center is 0.5 and the extreme bottom is 1.0
        """
        if self.pupils_located and self._smooth_v.value is not None:
            return self._smooth_v.value

    def pupil_confidence(self):
        # Confiança combinada
        if self.pupils_located:
            left = self.eye_left.pupil.confidence
            right = self.eye_right.pupil.confidence
            return (left + right) / 2
        return 0.0

    def is_right(self):
        """Returns true if the user is looking to the right"""
        if self.pupils_located:
            return self.horizontal_ratio() <= 0.35

    def is_left(self):
        """Returns true if the user is looking to the left"""
        if self.pupils_located:
            return self.horizontal_ratio() >= 0.65

    def is_up(self):
        """Returns true if the user is looking up.

        The vertical range of pupil movement is smaller than the horizontal,
        so the thresholds are tighter (closer to 0.5).
        """
        if self.pupils_located:
            v = self.vertical_ratio()
            return v is not None and v <= 0.40

    def is_down(self):
        """Returns true if the user is looking down.

        The vertical range of pupil movement is smaller than the horizontal,
        so the thresholds are tighter (closer to 0.5).
        """
        if self.pupils_located:
            v = self.vertical_ratio()
            return v is not None and v >= 0.60

    def is_center(self):
        """Returns true if the user is looking at the center"""
        if self.pupils_located:
            return (self.is_right() is not True
                    and self.is_left() is not True
                    and self.is_up() is not True
                    and self.is_down() is not True)

    def is_blinking(self):
        """Returns true if the user closes his eyes"""
        if self.pupils_located:
            blinking_ratio = (self.eye_left.blinking + self.eye_right.blinking) / 2
            if blinking_ratio > 3.8:
                v_left = self.eye_left.pupil.y / (self.eye_left.center[1] * 2 - 10)
                v_right = self.eye_right.pupil.y / (self.eye_right.center[1] * 2 - 10)
                raw_v = (v_left + v_right) / 2
                if raw_v > 0.55 and self.pupil_confidence() > 0.35:
                    return False
                return True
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
        return (self.head_pose.yaw + eye_yaw - self._yaw_offset,
                self.head_pose.pitch + eye_pitch - self._pitch_offset)

    def screen_calibration(self):
        """Snapshot da calibração de tela atual (para restaurar se cancelada)."""
        return {
            "yaw_offset": self._yaw_offset,
            "pitch_offset": self._pitch_offset,
            "horizontal": self.HORIZONTAL_THRESHOLD_DEG,
            "vertical": self.VERTICAL_THRESHOLD_DEG,
            "calibrated": self.screen_calibrated,
            "pupil_limits": self.calibration.pupil_limits,
        }

    def restore_screen_calibration(self, state):
        """Restaura um snapshot gerado por screen_calibration()."""
        self._yaw_offset = state["yaw_offset"]
        self._pitch_offset = state["pitch_offset"]
        self.HORIZONTAL_THRESHOLD_DEG = state["horizontal"]
        self.VERTICAL_THRESHOLD_DEG = state["vertical"]
        self.screen_calibrated = state["calibrated"]
        self.calibration.pupil_limits = state.get("pupil_limits")

    def reset_screen_calibration(self):
        """Volta offsets e limiares aos padrões. Deve ser chamado antes de uma
        nova calibração de tela: os ângulos coletados já descontam o offset
        vigente, então um offset antigo contaminaria o novo."""
        cls = type(self)
        self.restore_screen_calibration({
            "yaw_offset": 0.0,
            "pitch_offset": 0.0,
            "horizontal": cls.HORIZONTAL_THRESHOLD_DEG,
            "vertical": cls.VERTICAL_THRESHOLD_DEG,
            "calibrated": False,
            "pupil_limits": None,
        })

    def apply_screen_calibration(self, offsets, thresholds, pupil_limits=None):
        """Aplica o resultado da calibração de tela (offsets e limiares em graus)."""
        self.restore_screen_calibration({
            "yaw_offset": offsets["yaw"],
            "pitch_offset": offsets["pitch"],
            "horizontal": thresholds["horizontal"],
            "vertical": thresholds["vertical"],
            "calibrated": True,
            "pupil_limits": pupil_limits,
        })

    def on_screen(self):
        """True se o olhar está dentro da área calibrada, False se está fora,
        None se não foi possível determinar. Só tem significado de "tela" depois
        da calibração de tela (veja screen_calibrated)."""
        region = self.gaze_region()
        if region is None:
            return None
        return region == ("center", "center")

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

        if self.pupils_located:
            color = (0, 255, 0)
            x_left, y_left = self.pupil_left_coords()
            x_right, y_right = self.pupil_right_coords()
            cv2.line(frame, (x_left - 5, y_left), (x_left + 5, y_left), color)
            cv2.line(frame, (x_left, y_left - 5), (x_left, y_left + 5), color)
            cv2.line(frame, (x_right - 5, y_right), (x_right + 5, y_right), color)
            cv2.line(frame, (x_right, y_right - 5), (x_right, y_right + 5), color)

        for eye in (self.eye_left, self.eye_right):
            if eye is not None and eye.landmark_points is not None:
                cv2.polylines(frame, [eye.landmark_points], True, (255, 200, 0), 1)

        if self.landmarks is not None:
            # Landmarks usados na pose da cabeça (nariz, queixo, boca e cantos dos olhos)
            for point_id in LANDMARK_IDS:
                part = self.landmarks.part(point_id)
                cv2.circle(frame, (part.x, part.y), 2, (0, 0, 255), -1)

        return frame

    def save_segmentation_steps(self, output_dir="debug_segmentacao", scale=4):
        """Salva as imagens resultantes de cada etapa da segmentação dos olhos.

        Etapas salvas por olho (left / right):
            01_crop, 02_clahe, 03_masked, 04_bilateral, 05_erode,
            06_threshold, 07_contours_result.

        Arguments:
            output_dir (str | Path): Pasta de destino das imagens
            scale (int): Fator de ampliação com INTER_NEAREST (útil para
                visualizar recortes pequenos em relatórios). Use 1 para tamanho original.

        Returns:
            list[str]: Caminhos dos arquivos salvos
        """
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        saved = []

        if self.frame is not None:
            frame_path = out / "00_frame_anotado.png"
            can_annotate = (
                not self.pupils_located
                or (self.pupil_left_coords() is not None and self.pupil_right_coords() is not None)
            )
            frame_img = self.annotated_frame() if can_annotate else self.frame
            cv2.imwrite(str(frame_path), frame_img)
            saved.append(str(frame_path))

        for side_name, eye in (("left", self.eye_left), ("right", self.eye_right)):
            if eye is None:
                continue
            steps = dict(eye.steps)
            if eye.pupil is not None:
                steps.update(eye.pupil.steps)

            for step_name, img in steps.items():
                if img is None or img.size == 0:
                    continue
                out_img = img
                if scale > 1:
                    out_img = cv2.resize(
                        img, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST
                    )
                path = out / f"{side_name}_{step_name}.png"
                cv2.imwrite(str(path), out_img)
                saved.append(str(path))

        return saved