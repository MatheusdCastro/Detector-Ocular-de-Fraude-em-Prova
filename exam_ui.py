from time import monotonic, time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from monitoring import Monitor, WARNINGS
from ocular_ui import Card, State, action, answer_counts
from supervisor_protocol import EXAM_DEV_MODE_NOTICE, EXAM_PASS_RULE, format_exam_result, valid_exam


def text_label(text="", style="examMeta"):
    label = QLabel(text)
    label.setObjectName(style)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


class ExamOption(QPushButton):
    """A checkable button with a fully wrapping label and native keyboard focus."""

    def __init__(self, letter, option):
        super().__init__()
        self.setObjectName("examOption")
        self.setCheckable(True)
        self.setProperty("option_id", option["id"])
        text = f'{letter}.  {option["text"]}'
        self.setAccessibleName(text)
        label = text_label(text, "optionText")
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.addWidget(label)
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def sizeHint(self):
        return self.layout().sizeHint()

    def minimumSizeHint(self):
        return self.layout().minimumSize()

    def heightForWidth(self, width):
        return self.layout().heightForWidth(width)


class ExamCard(Card):
    stage_changed = Signal()
    question_changed = Signal()

    def __init__(self, supervisor):
        super().__init__("Avaliação", "history")
        self.supervisor = supervisor
        self.attempt_id = None
        self.phase = None
        self.waiting = False
        self.delivery_error = False
        self.monitoring = False
        self.exam_dev_mode = False
        self.groups = {}
        self.question_pages = []
        self.question_buttons = []
        self.current_question = 0
        self.result = None
        self._monitor = None
        self._monitoring_sent = 0
        self._monitoring_attached = False
        self._submitting = False

        self.status = State("Situação da prova", "Aguardando liberação do supervisor", "history")
        self.body.addWidget(self.status)
        self.behavior_notice = text_label("", "behaviorNotice")
        self.behavior_notice.hide()
        self._monitor_watchdog = QTimer(self)
        self._monitor_watchdog.setInterval(250)
        self._monitor_watchdog.timeout.connect(self._check_tracking_gap)
        self._build_introduction()
        self._build_question_view()
        self._build_exam_tools()

        self.result_state = State("Resultado acadêmico", "", "target")
        self.result_details = text_label()
        self.result_state.layout().addWidget(self.result_details)
        self.body.addWidget(self.result_state)

        supervisor.message_received.connect(self._receive)
        supervisor.connected.connect(self._resume)
        supervisor.connection_changed.connect(self._connection_changed)
        self._refresh()

    def _build_introduction(self):
        self.introduction = QWidget()
        layout = QVBoxLayout(self.introduction)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        self.exam_title = text_label(style="examTitle")
        self.exam_description = text_label()
        self.exam_rules = text_label()
        self.exam_instructions = text_label()
        self.start_button = action("&Iniciar avaliação", "connection", primary=True)
        self.start_button.clicked.connect(self._start)
        for widget in (
            self.exam_title, self.exam_description, self.exam_rules,
            self.exam_instructions, self.start_button,
        ):
            layout.addWidget(widget)
        self.body.addWidget(self.introduction)

    def _build_question_view(self):
        self.questions = QWidget()
        layout = QVBoxLayout(self.questions)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        self.question_number = text_label(style="examQuestionNumber")
        self.question_number.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.tools_button = QPushButton("Ir para questões e entrega")
        self.tools_button.hide()
        self.progress = QProgressBar()
        self.progress.setAccessibleName("Progresso de respostas")
        self.progress.setFormat("%v de %m respondidas")
        self.question_body = QVBoxLayout()
        self.question_body.setSpacing(0)

        navigation = QHBoxLayout()
        self.previous_button = QPushButton("&Anterior")
        self.next_button = QPushButton("&Próxima")
        self.previous_button.clicked.connect(lambda: self._show_question(self.current_question - 1))
        self.next_button.clicked.connect(lambda: self._show_question(self.current_question + 1))
        navigation.addWidget(self.previous_button)
        navigation.addStretch()
        navigation.addWidget(self.next_button)

        layout.addWidget(self.tools_button)
        layout.addWidget(self.progress)
        layout.addWidget(self.question_number)
        layout.addLayout(self.question_body)
        layout.addLayout(navigation)
        self.body.addWidget(self.questions)

    def _build_exam_tools(self):
        self.exam_tools = Card("Questões e entrega", "history")
        self.counts = text_label()
        self.number_grid = QGridLayout()
        self.number_grid.setSpacing(5)
        self.number_group = QButtonGroup(self.exam_tools)
        self.number_group.idClicked.connect(self._show_question)
        self.submit_button = action("&Entregar prova", "connection", primary=True)
        self.submit_button.clicked.connect(self._submit)
        self.exam_tools.body.addWidget(self.counts)
        self.exam_tools.body.addLayout(self.number_grid)
        self.exam_tools.body.addWidget(text_label("✓ Respondida · contorno azul indica a questão atual"))
        self.delivery_hint = text_label("Responda às questões pendentes para habilitar a entrega.")
        self.exam_tools.body.addWidget(self.delivery_hint)
        self.exam_tools.body.addWidget(self.submit_button)

        self.exam_mode_notice = State("Sessão de teste", EXAM_DEV_MODE_NOTICE, "history")

    def set_monitoring(self, monitoring):
        self.monitoring = monitoring
        self._refresh()

    def _connection_changed(self, connecting_or_connected, _message):
        if not connecting_or_connected:
            self.waiting = False
            self._submitting = False
            self._monitoring_sent = 0
            self._monitoring_attached = False
            self.sample_monitoring("paused")
        self._refresh()

    def _resume(self):
        if self.attempt_id is not None and self.phase != "submitted":
            self._send("exam_resume")

    def _ready(self):
        return self.supervisor.is_connected() and (self.exam_dev_mode or self.monitoring)

    def sample_monitoring(self, state, direction=None):
        if self._monitor is None or self._submitting:
            return
        if not self.supervisor.is_connected():
            state, direction = "paused", None
        self._monitor.observe(monotonic(), state, direction)
        level = self._monitor.warning
        text = WARNINGS.get(level, "")
        if self.behavior_notice.text() != text:
            self.behavior_notice.setText(text)
        self.behavior_notice.setVisible(level is not None)
        self._publish_monitoring()

    def _check_tracking_gap(self):
        monitor = self._monitor
        if (
            monitor is not None and monitor.state in ("inside", "outside", "blinking", "no_face")
            and monotonic() - monitor.start - monitor.last > monitor.config.max_sample_gap
        ):
            self.sample_monitoring("tracking_lost")

    def _publish_monitoring(self):
        monitor = self._monitor
        if (
            monitor is None or not self._monitoring_attached
            or len(monitor.events) == self._monitoring_sent
        ):
            return
        snapshot = monitor.snapshot(monotonic())
        snapshot["events"] = snapshot["events"][self._monitoring_sent:]
        if self.supervisor.send_message(
            "exam_monitoring", attempt_id=self.attempt_id, offset=self._monitoring_sent,
            monitoring=snapshot,
        ):
            self._monitoring_sent = len(monitor.events)

    def _stop_monitoring(self):
        self._monitor_watchdog.stop()
        self._monitor = None
        self._monitoring_sent = 0
        self._monitoring_attached = False
        self._submitting = False
        self.behavior_notice.hide()

    def _answers(self):
        return {
            question_id: group.checkedButton().property("option_id")
            for question_id, group in self.groups.items()
            if group.checkedButton() is not None
        }

    def _refresh(self):
        phase = self.phase
        ready = self._ready() and not self.waiting
        started = phase == "started"
        self.exam_mode_notice.setVisible(self.exam_dev_mode)
        self.introduction.setVisible(phase in ("released", "received"))
        self.start_button.setEnabled(phase == "received" and ready)
        self.questions.setVisible(started)
        self.questions.setEnabled(started and ready and not self.delivery_error)
        self.exam_tools.setVisible(started)
        self.exam_tools.setEnabled(started and ready)
        complete = len(self._answers()) == len(self.groups)
        self.submit_button.setEnabled(started and ready and complete)
        self.delivery_hint.setVisible(started and not complete)

        result_text = format_exam_result(self.result)
        self.result_state.setVisible(phase == "submitted" and result_text is not None)
        if phase == "submitted":
            self.status.set_state("Prova entregue", "positive")
            if result_text is not None:
                tone = "positive" if result_text.startswith("Aprovado") else "notice"
                self.result_state.set_state(result_text, tone)
                total = self.result["total"]
                correct = self.result["correct"]
                errors = total - correct
                self.result_details.setText(
                    f"{total} {'questão' if total == 1 else 'questões'} · "
                    f"{correct} {'acerto' if correct == 1 else 'acertos'} · "
                    f"{errors} {'erro' if errors == 1 else 'erros'}"
                )
        elif phase == "unavailable":
            self.status.set_state("Sessão encerrada · aguardando nova liberação", "notice")
        elif phase is None:
            self.status.set_state("Aguardando liberação do supervisor")
        elif not self.supervisor.is_connected():
            self.status.set_state(
                "Prova pausada · reconecte ao supervisor" if started else "Aguardando conexão com o supervisor",
                "notice",
            )
        elif not self._ready():
            self.status.set_state(
                "Prova pausada · confira câmera e calibração" if started else "Aguardando câmera e calibração",
                "notice",
            )
        elif self.waiting:
            self.status.set_state("Aguardando confirmação do supervisor", "progress")
        elif self.delivery_error:
            self.status.set_state("Confirmação de entrega inválida · tente entregar novamente", "notice")
        elif started:
            self.status.set_state("Em andamento", "progress")
        else:
            self.status.set_state("Prova liberada", "positive")

    def _send(self, kind, **fields):
        self.waiting = self.supervisor.send_message(kind, attempt_id=self.attempt_id, **fields)
        self._refresh()

    def _publish_progress(self, answered):
        if self.phase == "started" and self._ready() and not self.waiting:
            self.supervisor.send_message("exam_progress", attempt_id=self.attempt_id, answered=answered)

    def _start(self):
        if self.phase == "received" and self._ready() and not self.waiting:
            self._send("exam_started")

    def _submit(self):
        if not self.submit_button.isEnabled():
            return
        attempt_id = self.attempt_id
        answers = self._answers()
        counts = answer_counts(len(answers), len(self.groups))
        dialog = QMessageBox(
            QMessageBox.Icon.Question, "Confirmar entrega",
            f"{counts}.\n\nDepois da entrega, as respostas não poderão ser alteradas.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            self,
        )
        dialog.button(QMessageBox.StandardButton.Yes).setText("&Entregar")
        dialog.button(QMessageBox.StandardButton.No).setText("&Revisar")
        dialog.setDefaultButton(QMessageBox.StandardButton.No)
        dialog.setEscapeButton(QMessageBox.StandardButton.No)
        choice = dialog.exec()
        dialog.deleteLater()
        if (
            choice == QMessageBox.StandardButton.Yes and self.attempt_id == attempt_id
            and self.submit_button.isEnabled()
        ):
            report = self._monitor.snapshot(monotonic(), final=True) if self._monitor else None
            self._send("exam_submitted", answers=answers, monitoring=report)
            self._submitting = self.waiting
            if self._submitting:
                self.behavior_notice.hide()

    def _receive(self, message):
        kind = message.get("type")
        attempt_id = message.get("attempt_id")
        old_phase = self.phase
        was_waiting = self.waiting
        if kind == "exam_released":
            exam = message.get("exam")
            if not isinstance(attempt_id, str) or not attempt_id or not valid_exam(exam):
                return
            if attempt_id != self.attempt_id:
                self._stop_monitoring()
                self.attempt_id = attempt_id
                self.exam_dev_mode = message.get("exam_dev_mode") is True
                self.phase = "released"
                self.result = None
                self.delivery_error = False
                self._show_exam(exam)
            self._send("exam_received")
        elif self.attempt_id is None or attempt_id != self.attempt_id:
            return
        elif kind == "exam_submission_ack":
            result = message.get("result")
            if self.phase != "started":
                return
            if format_exam_result(result) is None or result["total"] != len(self.groups):
                self._submitting = False
                if self.waiting:
                    self.delivery_error = True
                    self.waiting = False
                    self._refresh()
                return
            self.result = result
            self._stop_monitoring()
            self.phase = "submitted"
            self.waiting = False
            self.delivery_error = False
        elif kind == "exam_unavailable":
            self._stop_monitoring()
            self.phase = "unavailable"
            self.attempt_id = None
            self.exam_dev_mode = False
            self.waiting = False
            self.delivery_error = False
        elif kind == "exam_state":
            phase = message.get("state")
            if phase == "released" and self.phase == "released":
                self._send("exam_received")
                return
            if (
                phase not in ("received", "started") or self.phase == "submitted"
                or (phase == "received" and self.phase == "started")
            ):
                return
            self.phase = phase
            self.waiting = False
            self._submitting = False
            if phase == "started":
                self._monitoring_attached = True
                if self._monitor is None:
                    self._monitor = Monitor(monotonic(), time())
                    self._monitor_watchdog.start()
            self._publish_monitoring()
            self.delivery_error = False
        else:
            return

        self._refresh()
        if self.phase != old_phase:
            self.stage_changed.emit()
        if kind == "exam_state" and self.phase == "started":
            if self.phase != old_phase or was_waiting:
                self.question_changed.emit()
            self._publish_progress(len(self._answers()))

    def _show_exam(self, exam):
        for page in self.question_pages:
            self.question_body.removeWidget(page)
            page.hide()
            page.deleteLater()
        for button in self.question_buttons:
            self.number_group.removeButton(button)
            self.number_grid.removeWidget(button)
            button.hide()
            button.deleteLater()
        self.groups.clear()
        self.question_pages.clear()
        self.question_buttons.clear()

        self.exam_title.setText(exam["title"])
        self.exam_description.setText(exam.get("description", "Avaliação de múltipla escolha."))
        self.exam_instructions.setText(exam.get(
            "instructions",
            "Escolha uma alternativa por questão. Revise suas respostas antes de entregar.",
        ))
        total = len(exam["questions"])
        self.exam_rules.setText(f"{total} {'questão' if total == 1 else 'questões'} · {EXAM_PASS_RULE}")

        for index, question in enumerate(exam["questions"]):
            page = QWidget()
            layout = QVBoxLayout(page)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(10)
            layout.addWidget(text_label(question["prompt"], "examPrompt"))
            group = QButtonGroup(page)
            self.groups[question["id"]] = group
            group.buttonClicked.connect(self._answer_selected)
            for letter, option in enumerate(question["options"]):
                button = ExamOption(chr(ord("A") + letter), option)
                group.addButton(button)
                layout.addWidget(button)
            self.question_body.addWidget(page)
            self.question_pages.append(page)

            number = QPushButton()
            number.setObjectName("examNav")
            number.setCheckable(True)
            number.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.number_group.addButton(number, index)
            self.number_grid.addWidget(number, index // 5, index % 5)
            self.question_buttons.append(number)

        self.progress.setRange(0, total)
        self._show_question(0)
        self._update_progress()

    def _show_question(self, index):
        if not 0 <= index < len(self.question_pages):
            return
        self.current_question = index
        for position, page in enumerate(self.question_pages):
            page.setVisible(position == index)
        self.question_buttons[index].setChecked(True)
        self.question_number.setText(f"Questão {index + 1} de {len(self.question_pages)}")
        self.previous_button.setEnabled(index > 0)
        self.next_button.setEnabled(index + 1 < len(self.question_pages))
        order = [self.question_number, *self.question_pages[index].findChildren(ExamOption),
                 self.previous_button, self.next_button, self.tools_button]
        for source, target in zip(order, order[1:]):
            QWidget.setTabOrder(source, target)
        self._update_question_buttons()
        if self.phase == "started":
            self.question_changed.emit()

    def _update_question_buttons(self):
        for index, (number, group) in enumerate(zip(self.question_buttons, self.groups.values()), 1):
            answered = group.checkedButton() is not None
            if number.property("answered") != answered:
                number.setProperty("answered", answered)
                number.style().unpolish(number)
                number.style().polish(number)
            number.setText(f"{index}✓" if answered else str(index))
            state = "respondida" if answered else "pendente"
            current = " · atual" if number.isChecked() else ""
            number.setAccessibleName(f"Questão {index} · {state}{current}")
            number.setToolTip(number.accessibleName())

    def _update_progress(self):
        answered = len(self._answers())
        self.progress.setValue(answered)
        self.counts.setText(answer_counts(answered, len(self.groups)))
        self._update_question_buttons()

    def _answer_selected(self):
        previous = self.progress.value()
        self._update_progress()
        self._refresh()
        if self.progress.value() != previous:
            self._publish_progress(self.progress.value())
