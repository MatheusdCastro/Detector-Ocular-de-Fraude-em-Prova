import json
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QByteArray, QObject, Signal, Slot
from PySide6.QtNetwork import QHostAddress
from PySide6.QtWebSockets import QWebSocketProtocol, QWebSocketServer

from monitoring import read_monitoring
from supervisor_protocol import (
    SUPERVISOR_HOST,
    SUPERVISOR_PORT,
    decode_message,
    decode_status,
    encode_message,
    public_exam,
    valid_answers,
    valid_exam,
)

EXAM_PATH = Path(__file__).with_name("exam_questions.json")


class SupervisorServer(QObject):
    connection_changed = Signal(bool, bool, str)
    status_received = Signal(bool, object, str)
    exam_changed = Signal(str, bool)
    exam_progress_changed = Signal(int, int, bool)
    result_changed = Signal(object)
    monitoring_changed = Signal(object)
    monitoring_finished = Signal(str, str, object)
    frame_received = Signal(QByteArray)

    def __init__(self, parent=None, *, exam_dev_mode=False):
        super().__init__(parent)
        self._server = QWebSocketServer(
            "Supervisor", QWebSocketServer.SslMode.NonSecureMode, self
        )
        self._server.newConnection.connect(self._accept_connections)
        self._client = None
        self._exam_dev_mode = exam_dev_mode
        self._ready = False
        self._attempt = None
        self._attached = False

    def toggle_server(self):
        if self._server.isListening():
            self.stop()
        else:
            self.start()

    def start(self):
        if self._server.listen(QHostAddress(SUPERVISOR_HOST), SUPERVISOR_PORT):
            self.connection_changed.emit(True, False, "Aguardando usuário")
        else:
            self.connection_changed.emit(
                False, False, f"Erro ao iniciar servidor: {self._server.errorString()}"
            )

    def stop(self):
        self._server.close()
        if self._client is not None:
            client = self._client
            self._client = None
            client.close(QWebSocketProtocol.CloseCode.CloseCodeGoingAway, "Servidor parado.")
            client.deleteLater()
        self._clear_exam()
        self._reset_participant()
        self.connection_changed.emit(False, False, "Servidor parado")

    def _accept_connections(self):
        while self._server.hasPendingConnections():
            client = self._server.nextPendingConnection()
            client.setParent(self)
            if self._client is not None:
                client.close(
                    QWebSocketProtocol.CloseCode.CloseCodePolicyViolated, "Supervisor ocupado."
                )
                client.deleteLater()
                continue

            self._client = client
            client.disconnected.connect(self._on_disconnected)
            client.textMessageReceived.connect(self._receive_message)
            client.binaryMessageReceived.connect(self.frame_received)
            self.connection_changed.emit(True, True, "Usuário conectado")
            self._update_exam()

    @Slot()
    def _on_disconnected(self):
        client = self.sender()
        if self._client is not None and client is self._client:
            self._client = None
            client.deleteLater()
            self.connection_changed.emit(True, False, "Usuário desconectado. Aguardando usuário")
            self._reset_participant()

    def _reset_participant(self):
        self._ready = False
        self._attached = False
        self._update_exam()

    def _monitoring_permits_exam(self):
        return self._exam_dev_mode or self._ready

    def _can_resend_release(self):
        return self._attempt is not None and self._attempt["state"] == "released" and not self._attached

    def _can_release(self):
        return (
            self._client is not None
            and self._monitoring_permits_exam()
            and (self._attempt is None or self._can_resend_release())
        )

    def _update_exam(self):
        attempt = self._attempt
        if attempt is None:
            label = "Pronta para liberar" if self._can_release() else "Aguardando preparação"
        elif attempt["state"] == "submitted":
            label = "Entregue"
        elif self._can_resend_release() and self._can_release():
            label = "Liberação não confirmada · pode reenviar"
        elif not self._attached or not self._monitoring_permits_exam():
            label = "Pausada" if attempt["state"] == "started" else "Liberada · aguardando participante"
        else:
            label = {
                "released": "Aguardando confirmação",
                "received": "Liberada",
                "started": "Em andamento",
            }[attempt["state"]]
        self.exam_changed.emit(label, self._can_release())

    def _send(self, message_type, **fields):
        return self._client.sendTextMessage(encode_message(message_type, **fields)) > 0

    def _send_release(self, attempt_id, exam):
        release = {"attempt_id": attempt_id, "exam": exam}
        if self._exam_dev_mode:
            release["exam_dev_mode"] = True
        if not self._send("exam_released", **release):
            self.exam_changed.emit("Falha ao enviar a prova", self._can_release())
            return False
        self._attached = True
        return True

    def _clear_exam(self):
        self._attempt = None
        self._attached = False
        self.monitoring_changed.emit(None)
        self.result_changed.emit(None)
        self.exam_progress_changed.emit(0, 0, False)

    def prepare_next_exam(self):
        if self._attempt is not None and self._attempt["state"] == "submitted":
            self._clear_exam()
            self._update_exam()

    def release_exam(self):
        if not self._can_release():
            return
        if self._attempt is not None:
            if self._send_release(self._attempt["id"], self._attempt["exam"]):
                self._update_exam()
            return
        try:
            exam = json.loads(EXAM_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            self.exam_changed.emit("Erro ao ler o arquivo de questões", True)
            return
        if not valid_exam(exam):
            self.exam_changed.emit("Arquivo de questões inválido", True)
            return

        answer_key = exam.get("answer_key")
        if not valid_answers(exam, answer_key):
            self.exam_changed.emit("Gabarito inválido", True)
            return

        attempt_id = uuid4().hex
        exam = public_exam(exam)
        if not self._send_release(attempt_id, exam):
            return
        self._attempt = {
            "id": attempt_id,
            "exam": exam,
            "answer_key": answer_key,
            "state": "released",
            "answered_count": 0,
            "answers": None,
            "result": None,
            "monitoring": None,
        }
        self.exam_progress_changed.emit(0, len(exam["questions"]), False)
        self._update_exam()

    @Slot(str)
    def _receive_message(self, raw_message):
        if self.sender() is not self._client or self._client is None:
            return
        message = decode_message(raw_message)
        status = decode_status(message)
        if status is not None:
            camera_active, _, calibration = status
            ready = camera_active and calibration == "ready"
            self.status_received.emit(*status)
            if self._ready != ready:
                self._ready = ready
                self._update_exam()
            return

        kind = message.get("type")
        attempt = self._attempt
        attempt_id = message.get("attempt_id")
        if attempt is None or attempt_id != attempt["id"]:
            if kind == "exam_resume":
                self._send("exam_unavailable", attempt_id=attempt_id)
            return

        if kind == "exam_resume":
            self._attached = True
        elif not self._attached:
            return
        elif kind == "exam_received":
            if attempt["state"] == "released":
                attempt["state"] = "received"
        elif kind == "exam_started":
            if attempt["state"] == "received" and self._monitoring_permits_exam():
                attempt["state"] = "started"
        elif kind == "exam_monitoring":
            if attempt["state"] == "started":
                self._receive_monitoring(attempt, message)
            return
        elif kind == "exam_progress":
            self._receive_exam_progress(attempt, message.get("answered"))
            return
        elif kind == "exam_submitted":
            if (
                attempt["state"] == "started" and self._monitoring_permits_exam()
                and valid_answers(attempt["exam"], message.get("answers"))
            ):
                attempt["answers"] = message["answers"]
                answer_key = attempt["answer_key"]
                result = {
                    "correct": sum(attempt["answers"][key] == value for key, value in answer_key.items()),
                    "total": len(answer_key),
                }
                attempt["result"] = result
                attempt["state"] = "submitted"
                attempt["answered_count"] = result["total"]
                self.exam_progress_changed.emit(result["total"], result["total"], True)
                self.result_changed.emit(result)
                report = read_monitoring(message.get("monitoring"))
                prefix = attempt["monitoring"]
                if report is not None and prefix is not None and (
                    report["started_at"] != prefix["started_at"]
                    or report["events"][:len(prefix["events"])] != prefix["events"]
                ):
                    report = None
                if report is not None:
                    self.monitoring_changed.emit(report)
                self.monitoring_finished.emit(attempt_id, attempt["exam"]["title"], report)
        else:
            return

        if attempt["state"] == "submitted":
            self._send("exam_submission_ack", attempt_id=attempt_id, result=attempt["result"])
        else:
            self._send("exam_state", attempt_id=attempt_id, state=attempt["state"])
        self._update_exam()

    def _receive_monitoring(self, attempt, message):
        chunk, offset = message.get("monitoring"), message.get("offset")
        if not isinstance(chunk, dict) or not isinstance(chunk.get("events"), list):
            return
        previous = attempt["monitoring"]
        events = previous["events"] if previous is not None else []
        if type(offset) is not int or offset not in (0, len(events)):
            return
        snapshot = read_monitoring({**chunk, "events": events[:offset] + chunk["events"]}, final=False)
        if snapshot is None:
            return
        if previous is not None and (
            snapshot["started_at"] != previous["started_at"]
            or snapshot["events"][:len(events)] != events
        ):
            return
        attempt["monitoring"] = snapshot
        self.monitoring_changed.emit(snapshot)

    def _receive_exam_progress(self, attempt, answered):
        total = len(attempt["exam"]["questions"])
        if (
            attempt["state"] == "started" and self._monitoring_permits_exam()
            and type(answered) is int and 0 <= answered <= total
            and answered != attempt["answered_count"]
        ):
            attempt["answered_count"] = answered
            self.exam_progress_changed.emit(answered, total, False)
