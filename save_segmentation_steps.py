"""Captura um quadro (da webcam ou de uma imagem) e salva todas as etapas
da segmentação do olho e da pupila na pasta de destino.

Uso:
    python save_segmentation_steps.py
    python save_segmentation_steps.py --image caminho/para/foto.png --out etapas_olho
    python save_segmentation_steps.py --scale 1
"""

import argparse
import math
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from gaze_tracking.gaze_tracking import GazeTracking

STEP_LABELS = {
    "01_crop": "1. Recorte",
    "02_clahe": "2. CLAHE",
    "03_masked": "3. Mascara",
    "04_bilateral": "4. Bilateral",
    "05_erode": "5. Erosao",
    "06_threshold": "6. Binarizacao",
    "07_contours_result": "7. Contornos",
}


def capture_from_camera(gaze: GazeTracking, camera_index: int, timeout_s: float = 8.0):
    cap = cv2.VideoCapture(camera_index)
    if not cap.isOpened():
        raise RuntimeError(f"Não foi possível abrir a câmera {camera_index}.")

    try:
        deadline = time.monotonic() + timeout_s
        last_frame = None
        while time.monotonic() < deadline:
            ok, frame = cap.read()
            if not ok:
                continue
            last_frame = frame
            gaze.refresh(frame)
            if gaze.pupils_located and gaze.calibration.is_complete():
                return True
        if last_frame is not None:
            gaze.refresh(last_frame)
            return gaze.eye_left is not None or gaze.eye_right is not None
        return False
    finally:
        cap.release()


def create_eye_grid(output_dir: str, side: str = "left", cols: int = 3, padding: int = 16, header_h: int = 28):
    """Une as imagens do olho especificado (left_01..07 ou right_01..07) em uma grade ordenada."""
    out = Path(output_dir)
    paths = sorted(out.glob(f"{side}_[0-9][0-9]_*.png"))
    if not paths:
        raise FileNotFoundError(f"Nenhuma imagem '{side}_XX_*.png' encontrada em '{out}'.")

    tiles = []
    for path in paths:
        img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
        if img is None:
            continue
        if img.ndim == 2:
            img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
        elif img.shape[2] == 4:
            img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)

        step_key = path.stem.removeprefix(f"{side}_")
        label = STEP_LABELS.get(step_key, step_key)
        tiles.append((label, img))

    cell_w = max(img.shape[1] for _, img in tiles)
    cell_h = max(img.shape[0] for _, img in tiles)
    rows = math.ceil(len(tiles) / cols)

    grid_w = padding + cols * (cell_w + padding)
    grid_h = padding + rows * (cell_h + header_h + padding)
    canvas = np.full((grid_h, grid_w, 3), 255, dtype=np.uint8)

    for idx, (label, img) in enumerate(tiles):
        r, c = divmod(idx, cols)
        x0 = padding + c * (cell_w + padding)
        y0 = padding + r * (cell_h + header_h + padding)

        cv2.putText(
            canvas,
            label,
            (x0, y0 + header_h - 8),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (30, 30, 30),
            1,
            cv2.LINE_AA,
        )

        h, w = img.shape[:2]
        img_y = y0 + header_h
        canvas[img_y:img_y + h, x0:x0 + w] = img
        cv2.rectangle(canvas, (x0, img_y), (x0 + w - 1, img_y + h - 1), (200, 200, 200), 1)

    grid_path = out / f"{side}_etapas_grade.png"
    cv2.imwrite(str(grid_path), canvas)
    return str(grid_path)


def main():
    parser = argparse.ArgumentParser(description="Salva imagens de cada etapa da segmentação ocular.")
    parser.add_argument("--image", help="Caminho de uma imagem de entrada (opcional; padrão usa webcam).")
    parser.add_argument("--camera", type=int, default=0, help="Índice da webcam (padrão: 0).")
    parser.add_argument("--out", default="debug_segmentacao", help="Pasta de saída (padrão: debug_segmentacao).")
    parser.add_argument("--scale", type=int, default=4, help="Escala das imagens dos olhos (padrão: 4).")
    parser.add_argument("--grid-only", action="store_true", help="Apenas gera as grades dos olhos com as imagens já salvas.")
    args = parser.parse_args()

    if args.grid_only:
        for side in ("left", "right"):
            grid_path = create_eye_grid(args.out, side=side)
            print(f"Grade salva em '{grid_path}'.")
        return 0

    gaze = GazeTracking()

    if args.image:
        frame = cv2.imread(args.image)
        if frame is None:
            print(f"Erro: não foi possível ler a imagem '{args.image}'.", file=sys.stderr)
            return 1
        gaze.refresh(frame)
        ok = gaze.eye_left is not None or gaze.eye_right is not None
    else:
        ok = capture_from_camera(gaze, args.camera)

    if not ok:
        print("Nenhum rosto/olho detectado para salvar as etapas.", file=sys.stderr)
        return 1

    saved = gaze.save_segmentation_steps(output_dir=args.out, scale=args.scale)
    print(f"{len(saved)} imagens salvas em '{args.out}/':")
    for path in saved:
        print(f"  - {path}")

    for side in ("left", "right"):
        grid_path = create_eye_grid(args.out, side=side)
        print(f"Grade salva em '{grid_path}'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
