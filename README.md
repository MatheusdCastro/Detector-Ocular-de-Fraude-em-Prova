# Detector-Ocular-de-Fraude-em-Prova
Projeto final da disciplina de PDI. Sistema de Rastreamento Ocular para Detecção de Fraude em Provas

## Instalação

```bash
pip install -r requirements.txt
pip install --no-deps mediapipe==1.2.3
python app.py
```

O `mediapipe` é instalado à parte porque declara dependência de `opencv-contrib-python`, que conflita com o `opencv-python-headless` e com o Qt do PySide6.
O modelo `gaze_tracking/trained_models/face_landmarker.task` (MediaPipe Face Landmarker) precisa estar no repositório.
