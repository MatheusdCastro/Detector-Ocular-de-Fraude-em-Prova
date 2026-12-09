"""Integration tests using real widgets and local WebSockets, without a webcam."""

import os
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from app import App
from supervisor import SupervisorWindow
from supervisor_protocol import format_exam_result


class ExamFlowHarness:
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])

    def setUp(self):
        port = patch("supervisor_server.SUPERVISOR_PORT", 0)
        port.start()
        self.addCleanup(port.stop)
        self.participant = App()
        self.addCleanup(self.participant.close)
        self.participant.show()
        self.exam = self.participant.exam

    def wait_for(self, predicate, description):
        deadline = time.monotonic() + 2
        while not predicate() and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertTrue(predicate(), description)

    def start_supervisor(self, mode):
        with patch.dict(os.environ):
            if mode is None:
                os.environ.pop("OCULAR_EXAM_DEV_MODE", None)
            else:
                os.environ["OCULAR_EXAM_DEV_MODE"] = mode
            self.supervisor = SupervisorWindow()
        self.addCleanup(self.supervisor.close)
        self.supervisor.show()
        self.supervisor.server_button.click()
        self.assertEqual(self.supervisor.connection_state.value.text(), "Aguardando usuário")

    def connect_participant(self):
        port = self.supervisor.server._server.serverPort()
        self.participant.supervisor_address.setText(f"ws://127.0.0.1:{port}")
        self.participant.connection_button.click()
        self.wait_for(
            lambda: self.participant.supervisor.is_connected()
            and self.supervisor.connection_state.value.text() == "Usuário conectado",
            "O participante deve conectar pelo WebSocket local",
        )

    def choose(self, question, option):
        self.exam.question_buttons[list(self.exam.groups).index(question)].click()
        for button in self.exam.groups[question].buttons():
            if button.property("option_id") == option:
                self.assertTrue(button.isVisible())
                button.click()
                self.assertTrue(button.isChecked())
                return
        self.fail(f"Alternativa ausente: {question}/{option}")

    def confirm_delivery(self, accept=True):
        summary = []

        def respond():
            dialog = QApplication.activeModalWidget()
            if isinstance(dialog, QMessageBox):
                summary.append(dialog.text())
                button = QMessageBox.StandardButton.Yes if accept else QMessageBox.StandardButton.No
                dialog.button(button).click()

        QTimer.singleShot(0, respond)
        self.exam.submit_button.click()
        return summary


class ExamFlowTest(ExamFlowHarness, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch(
            "supervisor_server.EXAM_PATH", Path(__file__).with_name("fixtures") / "exam_three_questions.json"
        ))

    def test_development_attempt_survives_camera_status_and_reconnect(self):
        self.start_supervisor("1")
        self.assertFalse(self.supervisor.release_button.isEnabled())
        self.connect_participant()
        self.wait_for(self.supervisor.release_button.isEnabled, "Liberar sem câmera")
        self.supervisor.release_button.click()
        self.wait_for(
            lambda: self.exam.start_button.isVisible() and self.exam.start_button.isEnabled(),
            "Iniciar sem calibração ou câmera",
        )
        self.assertTrue(self.supervisor.exam_mode_notice.isVisible())
        self.assertTrue(self.exam.exam_mode_notice.isVisible())
        self.assertFalse(self.participant.running)
        self.assertIsNone(self.participant.capture)
        self.assertEqual(self.supervisor.camera_state.value.text(), "Desligada")
        self.assertEqual(self.supervisor.calibration_state.value.text(), "Não realizada")

        self.exam.start_button.click()
        self.wait_for(self.exam.questions.isVisible, "Mostrar questões")
        self.choose("q1", "a")
        self.choose("q1", "c")
        self.wait_for(lambda: self.supervisor.exam_progress.value() == 1, "Registrar progresso")
        self.assertEqual(self.supervisor.exam_progress.maximum(), 3)
        self.assertFalse(self.exam.submit_button.isEnabled())
        messages = QSignalSpy(self.participant.supervisor.message_received)
        self.participant.supervisor.send_message(
            "exam_submitted", attempt_id=self.exam.attempt_id, answers={"q1": "c"}
        )
        self.wait_for(messages.count, "Receber confirmação de que a entrega parcial foi bloqueada")
        self.assertEqual(messages.at(0)[0]["state"], "started")
        self.assertFalse(self.supervisor.result_state.isVisible())
        self.participant.stop_camera()
        self.participant.supervisor.set_calibration("running")
        self.wait_for(
            lambda: self.supervisor.calibration_state.value.text() == "Em andamento",
            "Receber estado de calibração em andamento",
        )
        self.assertTrue(self.exam.questions.isEnabled())
        self.assertEqual(self.supervisor.exam_state.value.text(), "Em andamento")

        self.participant.connection_button.click()
        self.wait_for(
            lambda: self.supervisor.exam_state.value.text() == "Pausada",
            "Pausar a tentativa quando o socket cair",
        )
        self.assertFalse(self.exam.questions.isEnabled())
        self.assertFalse(self.exam.submit_button.isEnabled())
        self.connect_participant()
        self.wait_for(self.exam.questions.isEnabled, "Retomar a tentativa pelo WebSocket")
        self.assertEqual(self.exam.groups["q1"].checkedButton().property("option_id"), "c")
        self.assertEqual(self.exam.progress.value(), 1)
        self.assertEqual(self.supervisor.exam_progress.value(), 1)

        self.choose("q2", "b")
        self.choose("q3", "a")
        self.assertTrue(self.exam.submit_button.isEnabled())
        self.confirm_delivery()
        self.wait_for(self.exam.result_state.isVisible, "Exibir confirmação e resultado")
        expected = "Aprovado · 2 de 3 acertos (66,67%)"
        self.assertEqual(self.exam.result_state.value.text(), expected)
        self.assertTrue(self.supervisor.result_state.isVisible())
        self.assertEqual(self.supervisor.result_state.value.text(), expected)
        self.assertEqual(self.supervisor.delivery_state.value.text(), "Confirmada")
        self.assertFalse(self.supervisor.release_button.isEnabled())

    def test_normal_attempt_retains_monitoring_requirements(self):
        self.start_supervisor(None)
        self.connect_participant()
        self.wait_for(
            lambda: self.supervisor.camera_state.value.text() == "Desligada",
            "Receber o status com câmera desligada",
        )
        self.assertFalse(self.supervisor.release_button.isEnabled())
        self.supervisor.server.release_exam()
        self.assertIsNone(self.exam.attempt_id)

        # Exercita os estados do contrato de monitoramento sem usar hardware.
        self.participant.supervisor.set_status(True, "not_detected")
        self.wait_for(
            lambda: self.supervisor.camera_state.value.text() == "Ligada", "Receber câmera ativa"
        )
        self.assertFalse(self.supervisor.release_button.isEnabled())
        self.participant.supervisor.set_calibration("ready")
        self.wait_for(self.supervisor.release_button.isEnabled, "Liberar em modo normal")
        self.supervisor.release_button.click()
        self.wait_for(self.exam.start_button.isVisible, "Receber a prova")
        self.assertFalse(self.exam.start_button.isEnabled())
        self.assertFalse(self.supervisor.exam_mode_notice.isVisible())
        self.assertFalse(self.exam.exam_mode_notice.isVisible())

        self.participant.supervisor.set_calibration("running")
        self.wait_for(
            lambda: self.supervisor.calibration_state.value.text() == "Em andamento",
            "Receber recalibração",
        )
        messages = QSignalSpy(self.participant.supervisor.message_received)
        self.participant.supervisor.send_message("exam_started", attempt_id=self.exam.attempt_id)
        self.wait_for(messages.count, "Receber confirmação de que o início foi bloqueado")
        self.assertEqual(messages.at(0)[0]["state"], "received")
        self.assertFalse(self.exam.questions.isVisible())
        self.participant.supervisor.set_calibration("ready")
        self.participant.supervisor.set_status(True, "off_screen")
        self.participant.exam.set_monitoring(True)
        self.exam.start_button.click()
        self.wait_for(self.exam.questions.isVisible, "Iniciar com o monitoramento restabelecido")

        self.choose("q1", "c")
        self.choose("q2", "a")
        self.choose("q3", "a")
        self.participant.stop_camera()
        self.wait_for(
            lambda: self.supervisor.exam_state.value.text() == "Pausada", "Pausar sem câmera"
        )
        self.assertFalse(self.exam.submit_button.isEnabled())
        messages = QSignalSpy(self.participant.supervisor.message_received)
        self.participant.supervisor.send_message(
            "exam_submitted", attempt_id=self.exam.attempt_id, answers={"q1": "c", "q2": "a", "q3": "a"}
        )
        self.wait_for(messages.count, "Receber confirmação de que a entrega foi bloqueada")
        self.assertEqual(messages.at(0)[0]["state"], "started")
        self.assertFalse(self.supervisor.result_state.isVisible())
        self.participant.supervisor.set_status(True, "not_detected")
        self.participant.exam.set_monitoring(True)
        self.confirm_delivery()
        self.wait_for(self.exam.result_state.isVisible, "Entregar após recuperar o monitoramento")
        self.assertEqual(self.exam.result_state.value.text(), "Reprovado · 1 de 3 acertos (33,33%)")

    def test_server_restart_ends_the_unsubmitted_attempt(self):
        self.start_supervisor("1")
        self.connect_participant()
        self.wait_for(self.supervisor.release_button.isEnabled, "Liberar em desenvolvimento")
        self.supervisor.release_button.click()
        self.wait_for(self.exam.start_button.isEnabled, "Iniciar avaliação")
        self.exam.start_button.click()
        self.wait_for(self.exam.questions.isVisible, "Exibir questões da tentativa")
        self.supervisor.server_button.click()
        self.wait_for(lambda: not self.participant.supervisor.is_connected(), "Desconectar")
        self.assertFalse(self.exam.questions.isEnabled())
        self.supervisor.server_button.click()
        self.connect_participant()
        self.wait_for(lambda: not self.exam.questions.isVisible(), "Encerrar a tentativa anterior")
        self.assertIsNone(self.exam.attempt_id)
        self.assertFalse(self.exam.exam_mode_notice.isVisible())
        self.assertTrue(self.supervisor.release_button.isEnabled())


class ExamPlatformTest(ExamFlowHarness, unittest.TestCase):
    def release_default_exam(self):
        self.start_supervisor("1")
        self.connect_participant()
        self.wait_for(self.supervisor.release_button.isEnabled, "Liberar prova de PDI")
        messages = QSignalSpy(self.participant.supervisor.message_received)
        self.supervisor.release_button.click()
        self.wait_for(
            lambda: self.exam.start_button.isVisible() and self.exam.start_button.isEnabled(),
            "Mostrar preparação da prova e confirmar o recebimento",
        )
        return messages.at(0)[0]["exam"]

    def test_default_exam_preparation_and_public_payload(self):
        public_exam = self.release_default_exam()
        self.assertEqual(len(public_exam["questions"]), 15)
        self.assertEqual(self.exam.exam_title.text(), public_exam["title"])
        self.assertIn("15 questões", self.exam.exam_rules.text())
        self.assertIn("mais de 50%", self.exam.exam_rules.text())
        self.assertTrue(self.exam.exam_description.text())
        self.assertTrue(self.exam.exam_instructions.text())
        self.assertEqual(set(public_exam), {"id", "title", "description", "instructions", "questions"})
        for question in public_exam["questions"]:
            self.assertEqual(set(question), {"id", "type", "prompt", "options"})
            self.assertEqual(len(question["options"]), 4)
            self.assertTrue(all(set(option) == {"id", "text"} for option in question["options"]))

    def test_navigation_progress_confirmation_and_grade(self):
        public_exam = self.release_default_exam()
        self.exam.start_button.click()
        self.wait_for(self.exam.questions.isVisible, "Mostrar questão individual")
        self.assertFalse(self.exam.previous_button.isEnabled())
        self.assertFalse(self.exam.submit_button.isEnabled())
        self.exam.next_button.click()
        self.assertEqual(self.exam.current_question, 1)
        self.assertEqual(self.exam.progress.value(), 0)
        self.exam.previous_button.click()
        first = public_exam["questions"][0]["id"]
        self.choose(first, "a")
        option_b = self.exam.groups[first].buttons()[1]
        option_b.setFocus()
        QTest.keyClick(option_b, Qt.Key.Key_Space)
        self.assertTrue(option_b.isChecked())
        self.exam.question_buttons[-1].click()
        self.assertEqual(self.exam.current_question, 14)
        self.assertFalse(self.exam.next_button.isEnabled())
        self.assertEqual(self.exam.progress.value(), 1)
        self.assertTrue(self.exam.question_buttons[0].property("answered"))
        self.assertFalse(self.exam.question_buttons[-1].property("answered"))
        self.assertTrue(self.exam.question_buttons[-1].isChecked())
        self.wait_for(lambda: self.supervisor.exam_progress.value() == 1, "Atualizar supervisor")
        self.assertEqual(self.supervisor.exam_progress.maximum(), 15)
        self.assertIn("14 pendentes", self.supervisor.exam_counts.text())
        self.exam.question_buttons[0].click()
        self.assertEqual(self.exam.groups[first].checkedButton().property("option_id"), "b")
        self.assertFalse(self.exam.submit_button.isEnabled())

        for index, question in enumerate(public_exam["questions"]):
            self.exam.question_buttons[index].click()
            self.choose(question["id"], "a")
        self.wait_for(lambda: self.supervisor.exam_progress.value() == 15, "Completar progresso")
        self.assertIn("15 respondidas", self.confirm_delivery(accept=False)[0])
        self.assertTrue(self.exam.questions.isVisible())
        self.assertIn("0 pendentes", self.confirm_delivery()[0])
        self.wait_for(self.exam.result_state.isVisible, "Exibir resultado")
        expected = "Reprovado · 4 de 15 acertos (26,67%)"
        self.assertEqual(self.exam.result_state.value.text(), expected)
        self.assertEqual(self.supervisor.result_state.value.text(), expected)
        self.assertIn("11 erros", self.exam.result_details.text())
        self.assertFalse(self.exam.questions.isVisible())
        self.assertFalse(self.exam.submit_button.isVisible())
        self.assertFalse(self.exam.groups[first].buttons()[1].isEnabled())

    def test_invalid_progress_does_not_update_supervisor(self):
        public_exam = self.release_default_exam()
        self.exam.start_button.click()
        self.wait_for(self.exam.questions.isVisible, "Iniciar prova")
        self.choose(public_exam["questions"][0]["id"], "c")
        self.wait_for(lambda: self.supervisor.exam_progress.value() == 1, "Receber progresso válido")
        updates = QSignalSpy(self.supervisor.server.exam_progress_changed)
        client = self.participant.supervisor
        for value in (True, -1, 16, "2"):
            client.send_message("exam_progress", attempt_id=self.exam.attempt_id, answered=value)
        client.send_message("exam_progress", attempt_id="outro-id", answered=2)
        messages = QSignalSpy(client.message_received)
        client.send_message("exam_started", attempt_id=self.exam.attempt_id)
        self.wait_for(messages.count, "Aguardar o servidor processar as mensagens anteriores")
        self.assertEqual(updates.count(), 0)
        self.assertEqual(self.supervisor.exam_progress.value(), 1)

    def test_resizing_prioritizes_questions_and_preserves_frame_ratio(self):
        self.release_default_exam()
        self.exam.start_button.click()
        self.wait_for(self.exam.questions.isVisible, "Mostrar questão")
        frame = QPixmap(640, 480)
        frame.fill(QColor("teal"))
        for width, height in ((1180, 760), (820, 600), (360, 440)):
            for window in (self.participant, self.supervisor):
                window.resize(width, height)
            QTest.qWait(30)
            for window in (self.participant, self.supervisor):
                self.assertLessEqual(window.workspace.widget().width(), window.workspace.viewport().width())
            primary, side = (self.participant.workspace.panels.itemAt(i).widget() for i in (0, 1))
            self.assertIs(primary, self.exam)
            if width == 1180:
                self.assertGreater(primary.width(), 2.5 * side.width())
            elif width == 360:
                self.assertGreater(side.y(), primary.y())
            self.participant.video_label.set_frame(frame)
            shown = self.participant.video_label.pixmap()
            self.assertAlmostEqual(shown.width() / shown.height(), 4 / 3, delta=0.02)
            self.assertLessEqual(shown.height(), 140)

    def test_progress_and_jpeg_share_the_same_connection(self):
        public_exam = self.release_default_exam()
        self.exam.start_button.click()
        self.wait_for(self.exam.questions.isVisible, "Iniciar prova")
        self.choose(public_exam["questions"][0]["id"], "c")
        # A publicação de vídeo pula frames enquanto a fila do socket está ocupada.
        self.wait_for(lambda: self.supervisor.exam_progress.value() == 1, "Transmitir progresso")
        frame = np.full((240, 320, 3), 80, dtype=np.uint8)
        self.participant.supervisor.publish_frame(frame, "on_screen")
        self.wait_for(
            lambda: not self.supervisor.video_label.pixmap().isNull()
            and self.supervisor.exam_progress.value() == 1,
            "Receber o JPEG e o progresso no mesmo socket",
        )
        shown = self.supervisor.video_label.pixmap()
        self.assertAlmostEqual(shown.width() / shown.height(), 4 / 3, delta=0.02)


class ExamResultTest(unittest.TestCase):
    def test_exactly_half_is_not_a_passing_grade(self):
        self.assertEqual(format_exam_result({"correct": 1, "total": 2}),
                         "Reprovado · 1 de 2 acertos (50%)")
        self.assertEqual(format_exam_result({"correct": 2, "total": 3}),
                         "Aprovado · 2 de 3 acertos (66,67%)")


if __name__ == "__main__":
    unittest.main()

