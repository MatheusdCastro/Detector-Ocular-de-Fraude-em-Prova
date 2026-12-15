import os
import sys

from PySide6.QtCore import QTime, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QListWidget, QProgressBar, QVBoxLayout, QWidget

from monitoring_ui import MonitoringHistory, MonitoringReport
from ocular_ui import Card, State, Workspace, action, answer_counts, heading, video_card
from supervisor_protocol import (
    CALIBRATION_STATES,
    DIRECTION_LABELS,
    EXAM_DEV_MODE_NOTICE,
    format_exam_result,
)
from supervisor_server import SupervisorServer


HISTORY_LIMIT = 100


class SupervisorWindow(QWidget):
    def __init__(self):
        super().__init__()
        self._camera_active = False
        self._direction = None

        exam_dev_mode = os.environ.get("OCULAR_EXAM_DEV_MODE") == "1"
        self.server = SupervisorServer(self, exam_dev_mode=exam_dev_mode)
        self.server.connection_changed.connect(self._update_connection)
        self.server.status_received.connect(self._update_status)
        self.server.frame_received.connect(self._show_frame)
        self.server.exam_changed.connect(self._update_exam)
        self.server.exam_progress_changed.connect(self._update_exam_progress)
        self.server.result_changed.connect(self._update_result)

        self._build_ui(exam_dev_mode)
        self.server.monitoring_changed.connect(self._update_monitoring)
        self.server.monitoring_finished.connect(self._add_monitoring_report)

    def _build_ui(self, exam_dev_mode):
        self.workspace = Workspace(self, "Painel de supervisão", "Supervisor")
        video, self.video_label = video_card("Transmissão do participante", "Sem vídeo")
        self.video_summary = QLabel()
        self.video_summary.setObjectName("examMeta")
        self.video_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.video_summary.setWordWrap(True)
        video.body.insertWidget(1, self.video_summary)
        self.workspace.column_layout_changed.connect(self._update_video_layout)
        self.server_button = action("Iniciar servidor", "connection", primary=True)
        self.server_button.clicked.connect(self.server.toggle_server)
        video.body.addWidget(self.server_button)

        assessment = Card("Avaliação", "history")
        events = Card("Monitoramento e eventos", "eye")
        self.connection_state = State("Conexão", "Servidor parado", "connection")
        self.connection_label = self.connection_state.value
        self.camera_state = State("Câmera do participante", "Indisponível", "camera")
        self.direction_state = State("Direção do olhar", "Indisponível", "eye")
        self.calibration_state = State("Calibração do participante", "Indisponível", "target")
        self.exam_state = State("Situação da prova", "Aguardando preparação", "history")
        self.exam_mode_notice = State("Sessão de teste", EXAM_DEV_MODE_NOTICE, "history")
        self.exam_mode_notice.setVisible(exam_dev_mode)
        self.release_button = action("Liberar prova", "connection", primary=True)
        self.release_button.setEnabled(False)
        self.release_button.clicked.connect(self.server.release_exam)
        self.exam_state.layout().addWidget(self.release_button)
        self.prepare_button = action("Preparar nova tentativa", "history")
        self.prepare_button.setToolTip("Reinicia os indicadores para uma nova prova. Os relatórios continuam disponíveis.")
        self.prepare_button.clicked.connect(self.server.prepare_next_exam)
        self.prepare_button.hide()
        self.exam_state.layout().addWidget(self.prepare_button)
        self.exam_counts = QLabel()
        self.exam_counts.setWordWrap(True)
        self.exam_counts.setObjectName("examMeta")
        self.exam_progress = QProgressBar()
        self.exam_progress.setAccessibleName("Percentual de questões respondidas")
        self.exam_progress.setFormat("%p%")
        self.delivery_state = State("Entrega", "", "connection")
        self.result_state = State("Resultado acadêmico", "", "target")
        self.result_state.hide()
        self.report_button = action("Ver relatórios de monitoramento", "history")
        self.report_button.hide()
        self.report_button.clicked.connect(self._show_monitoring_report)
        for widget in (
            self.exam_state, self.exam_counts, self.exam_progress,
            self.exam_mode_notice, self.delivery_state, self.result_state, self.report_button,
        ):
            assessment.body.addWidget(widget)
        for state in (
            self.connection_state, self.camera_state, self.calibration_state,
            self.direction_state,
        ):
            events.body.addWidget(state)

        events.body.addWidget(heading("Histórico de eventos", "sectionLabel"))
        self.history = QListWidget()
        self.history.setAccessibleName("Histórico de eventos")
        self.history.setMinimumHeight(120)
        events.body.addWidget(self.history, 1)
        self.monitoring_history = MonitoringHistory()
        self.monitoring_history.hide()
        events.body.addWidget(self.monitoring_history, 1)
        self._update_exam_progress(0, 0, False)
        side = QWidget()
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(0, 0, 0, 0)
        side_layout.setSpacing(12)
        side_layout.addWidget(assessment)
        side_layout.addWidget(events)
        self.monitoring_report = MonitoringReport()
        side_layout.addWidget(self.monitoring_report)
        self.workspace.set_panels(video, side, align_top=True)
        self._update_video_summary()

    def _add_monitoring_report(self, attempt_id, title, report):
        self.monitoring_report.add_report(attempt_id, title, report)
        self.report_button.show()

    def _show_monitoring_report(self):
        self.workspace.ensureWidgetVisible(self.monitoring_report.attempts, 0, 24)
        self.monitoring_report.attempts.setFocus()

    def _update_monitoring(self, report):
        self.history.setVisible(report is None)
        self.monitoring_history.setVisible(report is not None)
        self.monitoring_history.show_events(report, live=True)

    def _update_video_layout(self, wide):
        self.video_label.set_compact(not wide, maximum_height=165)

    def _update_video_summary(self):
        self.video_summary.setText(
            f"{self.connection_state.value.text()}\n"
            f"Câmera · {self.camera_state.value.text()}  |  Calibração · {self.calibration_state.value.text()}\n"
            f"Olhar · {self.direction_state.value.text()}"
        )

    def _update_connection(self, listening, connected, message):
        tone = "positive" if connected else "progress" if listening else "neutral"
        if message.startswith("Erro"):
            tone = "notice"
        self.connection_state.set_state(message, tone)
        self.server_button.setText("Parar servidor" if listening else "Iniciar servidor")
        self._camera_active = False
        self._direction = None
        self.video_label.setText("Aguardando estado da câmera" if connected else "Sem vídeo")
        self.direction_state.set_state("Indisponível")
        self.calibration_state.set_state("Aguardando estado" if connected else "Indisponível")
        self.camera_state.set_state(
            "Aguardando estado" if connected else "Indisponível",
            "progress" if connected else "neutral",
        )
        self._update_video_summary()

    def _update_exam(self, label, can_release):
        retry = label.startswith("Liberação não confirmada")
        if retry or label.startswith(("Erro", "Falha")) or label.endswith("inválido") or label == "Pausada":
            tone = "notice"
        else:
            tone = "positive" if can_release or label == "Entregue" else "neutral"
        self.exam_state.set_state(label, tone)
        self.release_button.setText("Reenviar prova" if retry else "Liberar prova")
        self.release_button.setVisible(can_release or label == "Aguardando preparação")
        self.release_button.setEnabled(can_release)
        self.prepare_button.setVisible(label == "Entregue")

    def _update_exam_progress(self, answered, total, submitted):
        if total == 0:
            self.history.clear()
            self._direction = None
        self.exam_counts.setVisible(total > 0)
        self.exam_progress.setVisible(total > 0)
        self.delivery_state.setVisible(total > 0)
        self.exam_counts.setText(f"Total de questões: {total}\n{answer_counts(answered, total)}")
        self.exam_progress.setRange(0, total)
        self.exam_progress.setValue(answered)
        self.delivery_state.set_state(
            "Confirmada" if submitted else "Aguardando entrega",
            "positive" if submitted else "neutral",
        )

    def _update_result(self, result):
        label = format_exam_result(result)
        self.result_state.setVisible(label is not None)
        if label is not None:
            self.result_state.set_state(label, "positive" if label.startswith("Aprovado") else "notice")

    def _update_status(self, camera_active, direction, calibration):
        self.calibration_state.set_state(
            CALIBRATION_STATES[calibration], "positive" if calibration == "ready" else "neutral"
        )
        if not camera_active:
            self.video_label.setText("Câmera desligada")
        elif not self._camera_active:
            self.video_label.setText("Aguardando vídeo")
        self._camera_active = camera_active
        self.camera_state.set_state(
            "Ligada" if camera_active else "Desligada",
            "positive" if camera_active else "neutral",
        )

        description = DIRECTION_LABELS.get(direction, "Direção indisponível")
        tone = "notice" if direction in ("not_detected", "off_screen") else "neutral"
        self.direction_state.set_state(description, tone)
        if direction is not None and direction != self._direction:
            time = QTime.currentTime().toString("HH:mm:ss")
            self.history.addItem(f"{time}  {description}")
            if self.history.count() > HISTORY_LIMIT:
                self.history.takeItem(0)
            self.history.scrollToBottom()
        self._direction = direction
        self._update_video_summary()

    def _show_frame(self, jpeg):
        if not self._camera_active:
            return
        pixmap = QPixmap()
        if pixmap.loadFromData(jpeg, "JPEG"):
            self.video_label.set_frame(pixmap)

    def closeEvent(self, event):
        self.server.stop()
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    window = SupervisorWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
