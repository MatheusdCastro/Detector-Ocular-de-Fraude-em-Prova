"""Regressions reproduced by the third-stage Ocular audit."""

import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication

from supervisor_protocol import decode_message, format_exam_result
from test_exam_flow import ExamFlowHarness


class ExamRefinementTest(ExamFlowHarness, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch(
            "supervisor_server.EXAM_PATH", Path(__file__).with_name("fixtures") / "exam_three_questions.json"
        ))

    def release(self):
        self.start_supervisor("1")
        self.connect_participant()
        self.wait_for(self.supervisor.release_button.isEnabled, "Habilitar liberação")
        self.supervisor.release_button.click()
        self.wait_for(self.exam.start_button.isEnabled, "Confirmar liberação")

    def start_exam(self):
        self.release()
        self.exam.start_button.click()
        self.wait_for(self.exam.questions.isVisible, "Mostrar questões")

    def disconnect(self):
        self.participant.connection_button.click()
        self.wait_for(
            lambda: self.supervisor.connection_state.value.text().startswith("Usuário desconectado"),
            "Confirmar a desconexão no servidor",
        )

    def visible_in_viewport(self, widget, window):
        viewport = window.workspace.viewport()
        return (
            widget.isVisible()
            and viewport.rect().contains(widget.mapTo(viewport, QPoint()))
            and viewport.rect().contains(widget.mapTo(viewport, widget.rect().bottomRight()))
        )

    def test_unconfirmed_release_can_be_resent_without_restart(self):
        self.start_supervisor("1")
        self.connect_participant()
        client = self.participant.supervisor
        receive = client._receive_message

        def miss_release(socket, raw):
            if decode_message(raw).get("type") != "exam_released":
                receive(socket, raw)

        with patch.object(client, "_receive_message", side_effect=miss_release):
            messages = QSignalSpy(client._socket.textMessageReceived)
            self.supervisor.release_button.click()
            self.wait_for(messages.count, "Simular perda da liberação no participante")
            original_id = decode_message(messages.at(0)[0])["attempt_id"]
            self.assertIsNone(self.exam.attempt_id)
            self.disconnect()

        self.connect_participant()
        self.wait_for(self.supervisor.release_button.isEnabled, "Permitir reenvio da prova não confirmada")
        self.supervisor.release_button.click()
        self.wait_for(self.exam.start_button.isEnabled, "Receber o reenvio pelo mesmo servidor")
        self.assertEqual(self.exam.attempt_id, original_id)

    def test_repeated_release_keeps_start_available(self):
        self.release()
        server = self.supervisor.server
        server._send("exam_released", attempt_id=self.exam.attempt_id, exam=server._attempt["exam"])
        QTest.qWait(75)
        self.assertTrue(self.exam.start_button.isEnabled())
        self.assertEqual(self.exam.phase, "received")

    def test_invalid_result_and_old_phase_cannot_finalize_or_reopen_exam(self):
        self.start_exam()
        server = self.supervisor.server
        for result in ({"correct": 4, "total": 3}, {"correct": 1, "total": 2}, None):
            server._send("exam_submission_ack", attempt_id=self.exam.attempt_id, result=result)
        QTest.qWait(75)
        self.assertTrue(self.exam.questions.isEnabled())
        self.assertFalse(self.exam.result_state.isVisible())

        for question in self.exam.groups:
            self.choose(question, "a")
        self.confirm_delivery()
        self.wait_for(self.exam.result_state.isVisible, "Confirmar a nota válida")
        grade = self.exam.result_state.value.text()
        server._send("exam_state", attempt_id=self.exam.attempt_id, state="started")
        QTest.qWait(75)
        self.assertEqual(self.exam.phase, "submitted")
        self.assertEqual(self.exam.result_state.value.text(), grade)
        self.assertFalse(self.exam.questions.isVisible())

    def test_invalid_ack_after_submission_allows_an_idempotent_retry(self):
        self.start_exam()
        for question in self.exam.groups:
            self.choose(question, "a")
        server = self.supervisor.server
        send = server._send
        grades = QSignalSpy(server.result_changed)

        def corrupt_ack(kind, **fields):
            if kind == "exam_submission_ack":
                fields["result"] = {"correct": 4, "total": 3}
            return send(kind, **fields)

        with patch.object(server, "_send", side_effect=corrupt_ack):
            self.confirm_delivery()
            self.wait_for(grades.count, "Confirmar que a correção ocorreu no servidor")
            self.wait_for(self.exam.submit_button.isEnabled, "Permitir reenviar após confirmação inválida")
            self.assertFalse(self.exam.result_state.isVisible())
            self.assertFalse(self.exam.questions.isEnabled())
            self.assertIn("tente entregar novamente", self.exam.status.value.text())

        self.confirm_delivery()
        self.wait_for(self.exam.result_state.isVisible, "Recuperar o resultado já calculado")
        self.assertEqual(grades.count(), 1)

    def test_narrow_preparation_and_disconnect_show_connection_controls(self):
        self.participant.resize(512, 740)
        QTest.qWait(50)
        self.assertTrue(self.visible_in_viewport(self.participant.connection_button, self.participant))
        self.start_exam()
        self.choose("q1", "c")
        self.disconnect()
        self.wait_for(
            lambda: self.visible_in_viewport(self.participant.connection_button, self.participant),
            "Mostrar reconexão junto da pausa",
        )
        self.assertIn("Reconectar", self.participant.connection_button.text())
        self.connect_participant()
        self.wait_for(self.exam.questions.isEnabled, "Retomar")
        self.assertEqual(self.exam.progress.value(), 1)

    def test_narrow_question_navigation_aligns_focus_and_explains_pending_delivery(self):
        self.participant.resize(512, 740)
        self.start_exam()
        self.participant.activateWindow()
        self.exam.next_button.click()
        self.wait_for(lambda: QApplication.focusWidget() is self.exam.question_number,
                      "Focar cabeçalho da nova questão")
        self.assertTrue(self.visible_in_viewport(self.exam.question_number, self.participant))
        QTest.keyClick(self.exam.question_number, Qt.Key.Key_Tab)
        self.assertIn(QApplication.focusWidget(), self.exam.groups["q2"].buttons())
        self.assertTrue(self.exam.tools_button.isVisible())
        self.exam.tools_button.click()
        self.wait_for(lambda: self.visible_in_viewport(self.exam.submit_button, self.participant),
                      "Acessar entrega em janela empilhada")
        self.assertIn("pendente", self.exam.delivery_hint.text())
        self.assertFalse(self.exam.submit_button.isEnabled())

    def test_narrow_supervisor_shows_video_and_progress_together(self):
        self.start_exam()
        self.supervisor.resize(512, 768)
        QTest.qWait(75)
        self.assertTrue(self.visible_in_viewport(self.supervisor.video_label, self.supervisor))
        self.assertTrue(self.visible_in_viewport(self.supervisor.exam_progress, self.supervisor))
        self.assertIn("Usuário conectado", self.supervisor.video_summary.text())

    def test_preparing_next_attempt_preserves_connection_and_clears_history(self):
        self.start_exam()
        client = self.participant.supervisor
        client.set_status(True, "off_screen")
        self.wait_for(self.supervisor.history.count, "Registrar evento de olhar")
        for question in self.exam.groups:
            self.choose(question, "a")
        original_id = self.exam.attempt_id
        self.confirm_delivery()
        self.wait_for(self.exam.result_state.isVisible, "Entregar primeira tentativa")

        self.supervisor.prepare_button.click()
        self.assertTrue(client.is_connected())
        self.assertFalse(self.supervisor.result_state.isVisible())
        self.assertEqual(self.supervisor.history.count(), 0)
        self.assertTrue(self.supervisor.release_button.isEnabled())
        self.supervisor.release_button.click()
        self.wait_for(self.exam.start_button.isEnabled, "Receber a próxima tentativa")
        self.assertNotEqual(self.exam.attempt_id, original_id)
        self.assertEqual(self.exam.progress.value(), 0)

    def test_release_error_has_warning_tone_and_allows_retry(self):
        self.start_supervisor("1")
        self.connect_participant()
        with patch("supervisor_server.EXAM_PATH", Path("/dev/null") / "exam.json"):
            self.supervisor.release_button.click()
        self.assertTrue(self.supervisor.release_button.isEnabled())
        self.assertEqual(self.supervisor.exam_state.value.property("tone"), "notice")


class PassingThresholdTest(unittest.TestCase):
    def test_strict_threshold_across_exam_sizes(self):
        for total in (1, 2, 3, 4, 14, 15, 16):
            with self.subTest(total=total):
                self.assertTrue(format_exam_result(
                    {"correct": total // 2, "total": total}
                ).startswith("Reprovado"))
                self.assertTrue(format_exam_result(
                    {"correct": total // 2 + 1, "total": total}
                ).startswith("Aprovado"))
