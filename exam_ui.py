from PySide6.QtCore import Qt
from PySide6.QtWidgets import QButtonGroup, QLabel, QRadioButton, QVBoxLayout, QWidget

from ocular_ui import Card, State, action
from supervisor_protocol import format_exam_result, valid_exam


class ExamCard(Card):
    def __init__(self, supervisor):
        super().__init__("Avaliação", "history")
        self.supervisor = supervisor
        self.attempt_id = None
        self.phase = None
        self.waiting = False
        self.monitoring = False
        self.groups = {}
        self.result_text = None

        self.status = State("Prova", "Aguardando liberação do supervisor", "history")
        self.body.addWidget(self.status)
        self.result_state = State("Resultado final", "", "target")
        self.result_state.hide()
        self.body.addWidget(self.result_state)
        self.start_button = action("Iniciar avaliação", "connection", primary=True)
        self.start_button.clicked.connect(self._start)
        self.body.addWidget(self.start_button)

        self.questions = QWidget()
        self.questions.setLayout(QVBoxLayout())
        self.body.addWidget(self.questions)
        self.submit_button = action("Entregar prova", "connection", primary=True)
        self.submit_button.clicked.connect(self._submit)
        self.body.addWidget(self.submit_button)

        supervisor.message_received.connect(self._receive)
        supervisor.connected.connect(self._resume)
        supervisor.connection_changed.connect(self._connection_changed)
        self._refresh()

    def set_monitoring(self, monitoring):
        self.monitoring = monitoring
        self._refresh()

    def _connection_changed(self, connecting_or_connected, _message):
        if not connecting_or_connected:
            self.waiting = False
        self._refresh()

    def _resume(self):
        if self.attempt_id is not None and self.phase != "submitted":
            self._send("exam_resume")

    def _ready(self):
        return self.monitoring and self.supervisor.is_connected()

    def _refresh(self):
        phase = self.phase
        ready = self._ready() and not self.waiting
        self.start_button.setVisible(phase == "received")
        self.start_button.setEnabled(ready)
        self.questions.setVisible(phase == "started")
        self.questions.setEnabled(ready)
        self.submit_button.setVisible(phase == "started")
        self.submit_button.setEnabled(
            phase == "started" and ready
            and all(group.checkedButton() is not None for group in self.groups.values())
        )

        self.result_state.setVisible(phase == "submitted" and self.result_text is not None)
        if phase == "submitted":
            if self.result_text is not None:
                tone = "positive" if self.result_text.startswith("Aprovado") else "notice"
                self.result_state.set_state(self.result_text, tone)
            self.status.set_state("Prova entregue", "positive")
        elif phase == "unavailable":
            self.status.set_state("Sessão encerrada · aguardando nova liberação", "notice")
        elif phase is None:
            self.status.set_state("Aguardando liberação do supervisor")
        elif not self._ready():
            self.status.set_state("Aguardando conexão, câmera e calibração", "notice")
        elif self.waiting:
            self.status.set_state("Aguardando confirmação do supervisor", "progress")
        elif phase == "started":
            self.status.set_state("Em andamento · responda a todas as questões", "progress")
        else:
            self.status.set_state("Prova liberada", "positive")

    def _send(self, kind, **fields):
        self.waiting = self.supervisor.send_message(kind, attempt_id=self.attempt_id, **fields)
        self._refresh()

    def _start(self):
        self._send("exam_started")

    def _submit(self):
        answers = {
            question_id: group.checkedButton().property("option_id")
            for question_id, group in self.groups.items()
        }
        self._send("exam_submitted", answers=answers)

    def _receive(self, message):
        kind = message.get("type")
        attempt_id = message.get("attempt_id")
        if kind == "exam_released":
            exam = message.get("exam")
            if not isinstance(attempt_id, str) or not attempt_id or not valid_exam(exam):
                return
            if attempt_id != self.attempt_id:
                self._show_exam(exam)
                self.attempt_id = attempt_id
                self.phase = "released"
                self.result_text = None
            self._send("exam_received")
            return

        if self.attempt_id is None or attempt_id != self.attempt_id:
            return
        if kind == "exam_submission_ack":
            self.result_text = format_exam_result(message.get("result"))
            self.phase = "submitted"
        elif kind == "exam_unavailable":
            self.phase = "unavailable"
            self.attempt_id = None
        elif kind == "exam_state":
            phase = message.get("state")
            if phase == "released":
                self._send("exam_received")
                return
            if phase not in ("received", "started", "submitted"):
                return
            self.phase = phase
        else:
            return
        self.waiting = False
        self._refresh()

    def _show_exam(self, exam):
        layout = self.questions.layout()
        for group in self.groups.values():
            group.deleteLater()
        self.groups.clear()
        while layout.count():
            layout.takeAt(0).widget().deleteLater()

        title = QLabel(exam["title"])
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setWordWrap(True)
        layout.addWidget(title)
        for number, question in enumerate(exam["questions"], 1):
            prompt = QLabel(f'{number}. {question["prompt"]}')
            prompt.setTextFormat(Qt.TextFormat.PlainText)
            prompt.setWordWrap(True)
            layout.addWidget(prompt)
            group = QButtonGroup(self.questions)
            group.buttonToggled.connect(self._refresh)
            self.groups[question["id"]] = group
            for option in question["options"]:
                button = QRadioButton(option["text"].replace("&", "&&"))
                button.setProperty("option_id", option["id"])
                group.addButton(button)
                layout.addWidget(button)
