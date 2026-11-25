import math
from dataclasses import dataclass

import numpy as np

# Índices da malha de 478 pontos do MediaPipe Face Mesh usados na pose da cabeça.
FOREHEAD = 10
CHIN = 152
EYE_OUTER_CORNER_RIGHT = 33  # canto externo do olho direito da pessoa (esquerda na imagem)
EYE_OUTER_CORNER_LEFT = 263  # canto externo do olho esquerdo da pessoa (direita na imagem)

LANDMARK_IDS = [FOREHEAD, CHIN, EYE_OUTER_CORNER_RIGHT, EYE_OUTER_CORNER_LEFT]


@dataclass(frozen=True)
class HeadPose:
    """Orientação da cabeça, em graus, do ponto de vista da pessoa.

    yaw:   positivo = cabeça virada para a direita da pessoa (mesma convenção de
           GazeTracking.is_right), negativo = para a esquerda.
    pitch: positivo = cabeça olhando para cima, negativo = para baixo.
    roll:  positivo = cabeça inclinada no sentido horário, como vista na imagem.
    """

    yaw: float
    pitch: float
    roll: float


def estimate_head_pose(landmarks):
    """Estima a pose da cabeça a partir dos landmarks 3D do Face Mesh.

    Arguments:
        landmarks (numpy.ndarray): array (N, 3) com x e y em pixels (x para a
            direita, y para baixo) e z na mesma escala de x, onde z menor significa
            mais perto da câmera (convenção do MediaPipe).

    Em vez de ajustar um modelo 3D genérico, usa dois vetores medidos direto na
    malha: o que liga os cantos externos dos olhos (yaw e roll) e o que liga a
    testa ao queixo (pitch). Isso continua válido com a cabeça muito virada.
    """
    eyes = landmarks[EYE_OUTER_CORNER_LEFT] - landmarks[EYE_OUTER_CORNER_RIGHT]
    face = landmarks[CHIN] - landmarks[FOREHEAD]

    # Virar para a direita da pessoa afasta o olho direito (esquerda da imagem) e
    # aproxima o esquerdo: dz do vetor dos olhos fica negativo.
    yaw = math.degrees(math.atan2(-eyes[2], eyes[0]))
    # Olhar para cima leva o queixo para a frente: dz do vetor testa->queixo fica negativo.
    pitch = math.degrees(math.atan2(-face[2], face[1]))
    # Com y para baixo, o sentido horário na imagem dá ângulo positivo.
    roll = math.degrees(math.atan2(eyes[1], eyes[0]))
    return HeadPose(yaw=yaw, pitch=pitch, roll=roll)
