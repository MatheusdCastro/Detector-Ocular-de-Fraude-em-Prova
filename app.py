import sys
import time

import cv2
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from exam_ui import ExamCard
from gaze_tracking.gaze_tracking import GazeTracking
from ocular_ui import Card, State, Workspace, action, video_card
from screen_calibration import CalibrationOverlay
from supervisor_client import SupervisorClient
from supervisor_protocol import DIRECTION_LABELS, SUPERVISOR_URL

CAMERA_INDEX = 0
# Tempo contínuo olhando para fora da tela antes de publicar "off_screen".
# Valor inicial provisório, a ajustar com testes reais.
OFF_SCREEN_GRACE_S = 1.0
FRAME_INTERVAL_MS = 15  # intervalo entre leituras da câmera (~60 fps no máximo)


class App(QWidget):
    def __init__(self):
        super().__init__()

        self._off_screen_since = None  # início do período contínuo fora da tela
        self.gaze = None  # criado apenas ao ligar a câmera (carrega o modelo dlib)
        self.capture = None
        self.running = False
        self._calibration = "pending"
        self._calibration_overlay = None

        self.timer = QTimer(self)
        self.timer.setInterval(FRAME_INTERVAL_MS)
        self.timer.timeout.connect(self._update_frame)

        self.supervisor = SupervisorClient(self)
        self.supervisor.connection_changed.connect(self._update_supervisor_connection)

        self._build_ui()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        self.workspace = Workspace(self, "Monitoramento", "Participante")
        self.camera_card, self.video_label = video_card("Prévia da câmera", "Câmera desligada")
        self.monitor_summary = QLabel()
        self.monitor_summary.setObjectName("examMeta")
        self.monitor_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.monitor_summary.setWordWrap(True)
        self.monitor_summary.hide()
        self.camera_card.body.insertWidget(1, self.monitor_summary)
        self.camera_button = action("Ligar câmera", "camera", primary=True)
        self.camera_button.clicked.connect(self.toggle_camera)
        self.camera_card.body.addWidget(self.camera_button)

        self.monitor_card = Card("Estado do monitoramento", "eye")
        self.camera_state = State("Câmera", "Desligada", "camera")
        self.calibration_state = State("Calibração", "Não realizada", "target")
        self.gaze_state = State("Direção do olhar", "Aguardando câmera", "eye")
        self.connection_state = State(
            "Conexão com o supervisor", "Desconectado do supervisor.", "connection"
        )
        self.connection_label = self.connection_state.value
        for state in (self.camera_state, self.calibration_state, self.gaze_state,
                      self.connection_state):
            self.monitor_card.body.addWidget(state)

        self.calibrate_button = action("Calibrar tela", "target")
        self.calibrate_button.clicked.connect(self.start_screen_calibration)
        self.calibration_state.layout().addWidget(self.calibrate_button)

        address_label = QLabel("Endereço do supervisor")
        address_label.setObjectName("sectionLabel")
        self.supervisor_address = QLineEdit(SUPERVISOR_URL)
        address_label.setBuddy(self.supervisor_address)
        self.connection_button = action("Conectar", "connection", primary=True)
        self.connection_button.clicked.connect(self._toggle_supervisor_connection)
        for control in (address_label, self.supervisor_address, self.connection_button):
            self.connection_state.layout().addWidget(control)

        self.exam = ExamCard(self.supervisor)
        self.layout().addWidget(self.exam.behavior_notice)
        self.exam_sidebar = QWidget(self)
        sidebar = QVBoxLayout(self.exam_sidebar)
        sidebar.setContentsMargins(0, 0, 0, 0)
        sidebar.setSpacing(12)
        sidebar.addWidget(self.exam.exam_mode_notice)
        sidebar.addWidget(self.exam.exam_tools)
        self.exam_sidebar.hide()
        self.exam.stage_changed.connect(self._update_exam_layout)
        self.exam.stage_changed.connect(self._sample_exam_availability)
        self.exam.question_changed.connect(self._schedule_question_scroll)
        self.exam.tools_button.clicked.connect(self._reveal_exam_tools)
        self.workspace.column_layout_changed.connect(self._update_exam_tools_layout)
        self._exam_layout_active = False
        self.monitor_card.body.insertWidget(1, self.exam)
        self.monitor_card.body.addStretch()
        self.workspace.set_panels(self.camera_card, self.monitor_card)
        self._place_connection_controls()

    def _update_exam_layout(self):
        phase = self.exam.phase
        active = phase in ("released", "received", "started", "submitted")
        if self._exam_layout_active != active:
            self._exam_layout_active = active
            self.video_label.set_compact(active)
            self.monitor_summary.setVisible(active)
            self.gaze_state.setVisible(not active)
            if active:
                self._update_monitor_summary()
                self.workspace.set_panels(self.exam, self.exam_sidebar, weights=(3, 1), align_top=True)
                self.exam_sidebar.layout().addWidget(self.camera_card)
                self.exam_sidebar.layout().addWidget(self.monitor_card)
                self.exam_sidebar.show()
            else:
                self.monitor_card.body.insertWidget(1, self.exam)
                self.workspace.set_panels(self.camera_card, self.monitor_card)
                self.exam_sidebar.hide()

        self.workspace.page_title.setText({
            "released": "Preparação da avaliação",
            "received": "Preparação da avaliação",
            "started": "Avaliação em andamento",
            "submitted": "Resultado da avaliação",
        }.get(phase, "Monitoramento"))
        self._place_connection_controls()
        self.workspace.verticalScrollBar().setValue(0)

    def _schedule_question_scroll(self):
        QTimer.singleShot(0, self, self._reveal_question)

    def _reveal_question(self):
        if self.exam.question_number.isVisible() and self.exam.question_number.isEnabled():
            self.exam.question_number.setFocus()
            self.workspace.ensureWidgetVisible(self.exam.question_number, 0, 12)

    def _update_exam_tools_layout(self, wide):
        self.exam.tools_button.setVisible(not wide)

    def _reveal_exam_tools(self):
        self.exam.question_buttons[self.exam.current_question].setFocus()
        self.workspace.ensureWidgetVisible(self.exam.submit_button, 0, 12)

    def _place_connection_controls(self):
        if self.supervisor.is_connected():
            layout = self.monitor_card.body
            index = layout.count() - 1
        elif self._exam_layout_active:
            layout, index = self.exam.body, 2
        else:
            layout, index = self.camera_card.body, 1
        if layout.indexOf(self.connection_state) == -1:
            layout.insertWidget(index, self.connection_state)
            self.connection_state.show()

    def _reveal_connection(self):
        if not self.supervisor.is_connected():
            self.workspace.ensureWidgetVisible(self.connection_button, 0, 12)

    def _update_monitor_summary(self):
        if self._exam_layout_active:
            self.monitor_summary.setText(
                f"{self.connection_state.value.text()}\n"
                f"Câmera · {self.camera_state.value.text()}\n"
                f"Calibração · {self.calibration_state.value.text()}"
            )

    def _toggle_supervisor_connection(self):
        self.supervisor.toggle_connection(self.supervisor_address.text())

    def _update_supervisor_connection(self, connecting_or_connected, message):
        self.supervisor_address.setReadOnly(connecting_or_connected)
        connection_action = "Reconectar" if self._exam_layout_active else "Conectar"
        self.connection_button.setText("Desconectar" if connecting_or_connected else connection_action)
        tone = "neutral"
        if connecting_or_connected:
            tone = "positive" if message == "Conectado ao supervisor." else "progress"
        elif message.startswith(("Erro", "Endereço")):
            tone = "notice"
        self.connection_state.set_state(message, tone)
        if tone == "positive":
            self._sample_exam_availability()
        self._place_connection_controls()
        if not connecting_or_connected and self._exam_layout_active:
            QTimer.singleShot(0, self, self._reveal_connection)
        self._update_monitor_summary()

    # -------------------------------------------------------------- câmera
    def toggle_camera(self):
        if self.running:
            self.stop_camera()
        else:
            self.start_camera()

    def start_camera(self):
        capture = cv2.VideoCapture(CAMERA_INDEX)
        if not capture.isOpened():
            capture.release()
            self.camera_state.set_state("Câmera indisponível", "notice")
            self._update_monitor_summary()
            QMessageBox.critical(self, "Erro", "Não foi possível acessar a câmera.")
            return

        if self.gaze is None:
            self.gaze = GazeTracking()

        self.capture = capture
        self.running = True
        self.camera_button.setText("Desligar câmera")
        self.camera_state.set_state("Ligada", "positive")
        self.supervisor.set_status(True)
        self._update_exam_monitoring()
        self.timer.start()

    def stop_camera(self):
        self.running = False
        self.timer.stop()
        if self.capture is not None:
            self.capture.release()
            self.capture = None
        self.video_label.clear()
        self.video_label.setText("Câmera desligada")
        self.camera_state.set_state("Desligada")
        self.gaze_state.set_state("Aguardando câmera")
        self.camera_button.setText("Ligar câmera")
        self.supervisor.set_status(False)
        self._update_exam_monitoring()
        self._off_screen_since = None

    def _update_frame(self):
        ok, frame = self.capture.read()
        if not ok:
            self.stop_camera()
            self.camera_state.set_state("Falha de leitura", "notice")
            self._update_monitor_summary()
            QMessageBox.critical(self, "Erro", "Falha ao ler imagem da câmera.")
            return

        self.gaze.refresh(frame)
        self._sample_exam_gaze()
        annotated = self.gaze.annotated_frame()
        direction, description = self._gaze_status()
        tone = "notice" if direction in ("not_detected", "off_screen") else "neutral"
        self.gaze_state.set_state(description, tone)

        height, width = annotated.shape[:2]
        rgb = cv2.cvtColor(annotated, cv2.COLOR_BGR2RGB)
        image = QImage(rgb.data, width, height, 3 * width, QImage.Format_RGB888)
        self.video_label.set_frame(QPixmap.fromImage(image))

        self.supervisor.publish_frame(annotated, direction)

    REGION_LABELS = {
        "left": "esquerda",
        "right": "direita",
        "up": "cima",
        "down": "baixo",
        "center": "centro",
    }

    def _gaze_status(self):
        if self.gaze.is_blinking():
            # Piscar não interrompe nem inicia um período fora da tela.
            return "blinking", DIRECTION_LABELS["blinking"]

        region = self.gaze.gaze_region()
        if region is None:
            self._off_screen_since = None
            return "not_detected", DIRECTION_LABELS["not_detected"]

        horizontal, vertical = region
        parts = [self.REGION_LABELS[r] for r in (horizontal, vertical) if r != "center"]
        where = " + ".join(parts) if parts else "centro"

        yaw, pitch = self.gaze.gaze_angles()
        pose = self.gaze.head_pose
        h = self.gaze.horizontal_ratio()
        v = self.gaze.vertical_ratio()
        conf = self.gaze.pupil_confidence()
        metrics = (
            f"olhar: {yaw:+.0f}° / {pitch:+.0f}° | cabeça: {pose.yaw:+.0f}° / {pose.pitch:+.0f}°"
            f" | H: {h:.2f} | V: {v:.2f} | Confiança: {conf:.0%}"
        )

        if not self.gaze.screen_calibrated:
            # Sem calibração de tela os limiares não representam a tela:
            # mantém só a direção horizontal, sem afirmar dentro/fora.
            self._off_screen_since = None
            return horizontal, f"Olhando para: {where}  (sem calibração de tela | {metrics})"

        if self.gaze.on_screen():
            self._off_screen_since = None
            return "on_screen", f"Olhando para a tela  ({metrics})"

        now = time.monotonic()
        if self._off_screen_since is None:
            self._off_screen_since = now
        away = now - self._off_screen_since
        description = f"Fora da tela: {where}  ({away:.1f}s | {metrics})"
        if away >= OFF_SCREEN_GRACE_S:
            return "off_screen", description
        # Ainda dentro da tolerância: continua publicado como dentro da tela.
        return "on_screen", description

    def _sample_exam_gaze(self):
        if self.exam.phase != "started":
            return
        if not self.gaze.screen_calibrated:
            self.exam.sample_monitoring("uncalibrated")
        elif self.gaze.is_blinking():
            self.exam.sample_monitoring("blinking")
        elif self.gaze.landmarks is None:
            self.exam.sample_monitoring("no_face")
        else:
            region = self.gaze.gaze_region()
            if region is None:
                self.exam.sample_monitoring("tracking_lost")
            elif self.gaze.on_screen():
                self.exam.sample_monitoring("inside")
            else:
                direction = "_".join(axis for axis in region if axis != "center")
                self.exam.sample_monitoring("outside", direction)

    # ----------------------------------------------------------- calibração
    def _update_exam_monitoring(self):
        self.exam.set_monitoring(self.running and self._calibration == "ready")
        self._sample_exam_availability()

    def _sample_exam_availability(self):
        if self._calibration_overlay is not None:
            self.exam.sample_monitoring("calibrating")
        elif not self.running:
            self.exam.sample_monitoring("camera_off")
        elif self._calibration != "ready":
            self.exam.sample_monitoring("uncalibrated")
        self._update_monitor_summary()

    def start_screen_calibration(self):
        """Abre a tela de calibração fullscreen com pontos de referência."""
        if self.gaze is None:
            self.gaze = GazeTracking()

        # Abrir câmera se necessário
        self._cal_opened_camera = False
        if self.capture is None or not self.capture.isOpened():
            capture = cv2.VideoCapture(CAMERA_INDEX)
            if not capture.isOpened():
                capture.release()
                QMessageBox.critical(self, "Erro", "Não foi possível acessar a câmera.")
                return
            self.capture = capture
            self._cal_opened_camera = True

        # Zera a calibração anterior: os ângulos coletados descontam o offset
        # vigente e contaminariam o novo. Se cancelar, o snapshot é restaurado.
        self._prior_gaze_calibration = self.gaze.screen_calibration()
        self.gaze.reset_screen_calibration()
        self._off_screen_since = None

        # Pausar o loop principal durante a calibração
        self._cal_was_running = self.running
        self.running = False
        self.timer.stop()

        # Abrir a tela de calibração
        overlay = CalibrationOverlay(self.gaze, self.capture)
        overlay.finished.connect(self._on_calibration_done)
        self._calibration_overlay = overlay
        self._prior_calibration_text = self.calibration_state.value.text()
        self._prior_calibration_tone = self.calibration_state.value.property("tone")
        self.calibration_state.set_state("Em andamento", "progress")
        self.supervisor.set_calibration("running")
        self._update_exam_monitoring()
        overlay.start()

    def _on_calibration_done(self, data):
        """Aplica os resultados da calibração ao GazeTracking."""
        if data is not None:
            self._calibration = "ready"
            # Offsets do centro (corrige o ponto zero) e limiares das bordas da tela
            self.gaze.apply_screen_calibration(
                data["offsets"], data["thresholds"], data["pupil_limits"]
            )

            acc = data["verificacao"]["acuracia"]
            self.calibration_state.set_state(f"Aplicada · cobertura {acc:.0%}", "positive")
            h_t = data["thresholds"]["horizontal"]
            v_t = data["thresholds"]["vertical"]
            msg = (
                "Calibração aplicada!\n\n"
                "Cobertura da tela: {:.0%}\n"
                "Borda horizontal: {:.1f}°\n"
                "Borda vertical: {:.1f}°"
            ).format(acc, h_t, v_t)
            if data["pupil_limits"] is None:
                msg += "\n\nPupila: poucas detecções, mantidos os limites padrão"
            else:
                ret = data["pupil_retencao"]
                msg += "\n\nPupila: limites calibrados"
                if ret is not None:
                    msg += f" (retenção {ret:.0%})"
            QMessageBox.information(self, "Calibração", msg)
        else:
            self.gaze.restore_screen_calibration(self._prior_gaze_calibration)
            self.calibration_state.set_state(
                self._prior_calibration_text, self._prior_calibration_tone
            )

        # Retomar câmera se estava ligada, ou liberar se foi aberta só para calibrar
        if self._cal_was_running:
            self.running = True
            self.timer.start()
        elif self._cal_opened_camera:
            self.capture.release()
            self.capture = None

        self._calibration_overlay = None
        self.supervisor.set_calibration(self._calibration)
        self._update_exam_monitoring()

    # ------------------------------------------------------------- encerrar
    def closeEvent(self, event):
        self.stop_camera()
        self.supervisor.disconnect_from_supervisor()
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    window = App()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
