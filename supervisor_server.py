import json
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QByteArray, QObject, Signal, Slot
from PySide6.QtNetwork import QHostAddress
from PySide6.QtWebSockets import QWebSocketProtocol, QWebSocketServer

from supervisor_protocol import (
    SUPERVISOR_HOST,
    SUPERVISOR_PORT,
    decode_message,
    decode_status,
    encode_message,
    valid_answers,
    valid_exam,
)


class SupervisorServer(QObject):
    connection_changed = Signal(bool, bool, str)
    status_received = Signal(bool, object, str)
    exam_changed = Signal(str, bool)
    result_changed = Signal(object)
    frame_received = Signal(QByteArray)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._server = QWebSocketServer(
            "Supervisor", QWebSocketServer.SslMode.NonSecureMode, self
        )
        self._server.newConnection.connect(self._accept_connections)
        self._client = None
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
        self._attempt = None
        self.result_changed.emit(None)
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

    def _can_release(self):
        return self._client is not None and self._ready and self._attempt is None

    def _update_exam(self):
        attempt = self._attempt
        if attempt is None:
            label = "Pronta para liberar" if self._can_release() else "Aguardando preparação"
        elif attempt["state"] == "submitted":
            label = "Entregue"
        elif not self._ready or not self._attached:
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

    def release_exam(self):
        if not self._can_release():
            return
        try:
            exam = json.loads(Path(__file__).with_name("exam_questions.json").read_text(
                encoding="utf-8"
            ))
        except (OSError, ValueError, RecursionError):
            self.exam_changed.emit("Erro ao ler o arquivo de questões", True)
            return
        if not valid_exam(exam):
            self.exam_changed.emit("Arquivo de questões inválido", True)
            return

        answer_key = exam.pop("answer_key", None)
        if not valid_answers(exam, answer_key):
            self.exam_changed.emit("Gabarito inválido", True)
            return

        attempt_id = uuid4().hex
        if not self._send("exam_released", attempt_id=attempt_id, exam=exam):
            self.exam_changed.emit("Falha ao enviar a prova", self._can_release())
            return
        self._attempt = {
            "id": attempt_id,
            "exam": exam,
            "answer_key": answer_key,
            "state": "released",
            "answers": None,
            "result": None,
        }
        self._attached = True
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
        elif kind == "exam_received" and attempt["state"] == "released":
            attempt["state"] = "received"
        elif kind == "exam_started" and self._ready and attempt["state"] == "received":
            attempt["state"] = "started"
        elif kind == "exam_submitted":
            if (
                attempt["state"] == "started" and self._ready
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
                self.result_changed.emit(result)
        else:
            if kind != "exam_started":
                return

        if attempt["state"] == "submitted":
            self._send("exam_submission_ack", attempt_id=attempt_id, result=attempt["result"])
        else:
            self._send("exam_state", attempt_id=attempt_id, state=attempt["state"])
        self._update_exam()
