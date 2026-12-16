import cv2
import numpy as np
import math


class Pupil:
    """
    This class detects the iris of an eye and estimates
    the position of the pupil
    """
    # Valores padrão. A calibração de tela pode substituí-los por limites medidos
    # na pessoa/câmera (veja o parâmetro `limits` do construtor).
    MIN_AREA = 0.05
    MAX_AREA = 0.70
    LIM_CIRC = 0.50

    def __init__(self, eye_frame, threshold, limits=None):
        """
        Arguments:
            eye_frame (numpy.ndarray): Frame containing an eye and nothing else
            threshold (int): Limiar da calibração usado para binarizar o olho
            limits (dict): Limites calibrados com as chaves min_area, max_area,
                lim_circ e ideal_area. Se None, usa os padrões da classe
        """
        limits = limits or {}
        self.min_area = limits.get("min_area", self.MIN_AREA)
        self.max_area = limits.get("max_area", self.MAX_AREA)
        self.lim_circ = limits.get("lim_circ", self.LIM_CIRC)
        # Área considerada ideal na confiança; sem calibração, o meio da faixa
        self.ideal_area = limits.get("ideal_area") or (self.min_area + self.max_area) / 2
        self.iris_frame = None
        self.threshold = threshold
        self.x = None
        self.y = None
        self.valid = False
        self.area_ratio = None
        self.circularity = None
        self.steps = {}

        self.detect_iris(eye_frame)

    @property
    def confidence(self):
        # Medida de confiança da detecção da pupila
        if not self.valid:
            return 0.0
        area_range = (self.max_area - self.min_area) / 2
        area_score = max(0.0, 1.0 - abs(self.area_ratio - self.ideal_area) / area_range)
        return round(min(1.0, self.circularity * area_score), 3)
    
    @staticmethod
    def preprocess_steps(eye_frame):
        """Aplica filtro bilateral e erosão morfológica, retornando cada etapa."""
        kernel = np.ones((3, 3), np.uint8)
        bilateral = cv2.bilateralFilter(eye_frame, 10, 15, 15)
        eroded = cv2.erode(bilateral, kernel, iterations=3)
        return bilateral, eroded

    @staticmethod
    def preprocess(eye_frame):
        """Suaviza e erode o recorte do olho antes da binarização.
        Separado de image_processing para a calibração poder pré-processar
        uma vez e testar vários limiares."""
        _, eroded = Pupil.preprocess_steps(eye_frame)
        return eroded

    @staticmethod
    def image_processing(eye_frame, threshold):
        """Performs operations on the eye frame to isolate the iris

        Arguments:
            eye_frame (numpy.ndarray): Frame containing an eye and nothing else
            threshold (int): Threshold value used to binarize the eye frame

        Returns:
            A frame with a single element representing the iris
        """
        new_frame = Pupil.preprocess(eye_frame)
        return cv2.threshold(new_frame, threshold, 255, cv2.THRESH_BINARY)[1]

    def detect_iris(self, eye_frame):
        """Detects the iris and estimates the position of the pupil by
        calculating the centroid.

        Arguments:
            eye_frame (numpy.ndarray): Frame containing an eye and nothing else
        """
        bilateral, eroded = self.preprocess_steps(eye_frame)
        self.iris_frame = cv2.threshold(eroded, self.threshold, 255, cv2.THRESH_BINARY)[1]

        self.x = None
        self.y = None
        self.valid = False
        self.area_ratio = None
        self.circularity = None

        frame_area = self.iris_frame.shape[0] * self.iris_frame.shape[1]
        best = None
        best_score = 0.0
        contours, _ = cv2.findContours(self.iris_frame, cv2.RETR_TREE, cv2.CHAIN_APPROX_NONE)[-2:]
        accepted = []

        for contour in contours:
            # Área relativa
            area = cv2.contourArea(contour)
            area_ratio = area / frame_area
            if not (self.min_area <= area_ratio <= self.max_area):
                continue

            # Circularidade
            perimeter = cv2.arcLength(contour, True)
            if perimeter == 0:
                continue
            circularity = 4 * math.pi * area / (perimeter ** 2)
            if circularity < self.lim_circ:
                continue

            accepted.append(contour)
            # Encontrar o candidato com maior área x circularidade
            score = area * circularity
            if score > best_score:
                best_score = score
                best = (contour, area_ratio, circularity)

        contours_vis = cv2.cvtColor(eye_frame, cv2.COLOR_GRAY2BGR)
        cv2.drawContours(contours_vis, contours, -1, (180, 180, 0), 1)
        cv2.drawContours(contours_vis, accepted, -1, (0, 200, 255), 1)

        if best is not None:
            contour, area_ratio, circularity = best
            moments = cv2.moments(contour)
            if moments['m00'] != 0:
                self.x = int(moments['m10'] / moments['m00'])
                self.y = int(moments['m01'] / moments['m00'])
                self.area_ratio = area_ratio
                self.circularity = circularity
                self.valid = True
                cv2.drawContours(contours_vis, [contour], -1, (0, 255, 0), 1)
                cv2.drawMarker(contours_vis, (self.x, self.y), (0, 0, 255),
                               markerType=cv2.MARKER_CROSS, markerSize=6, thickness=1)

        self.steps = {
            "04_bilateral": bilateral,
            "05_erode": eroded,
            "06_threshold": self.iris_frame,
            "07_contours_result": contours_vis,
        }
