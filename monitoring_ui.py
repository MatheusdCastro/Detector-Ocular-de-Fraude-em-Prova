"""Live session events and supervisor dashboard."""

from collections import Counter
from datetime import datetime

from PySide6.QtWidgets import QComboBox, QListWidget, QLabel

from monitoring import DIRECTIONS, event_text, summarize
from ocular_ui import Card, State


class MonitoringHistory(QListWidget):
    def __init__(self):
        super().__init__()
        self.setAccessibleName("Histórico comportamental")
        self.setMinimumHeight(120)
        self.setWordWrap(True)
        self._live_count = 0

    def show_events(self, report, *, live=False):
        events = report["events"] if report else []
        if live and report is not None:
            self.addItems([
                event_text(report["started_at"], event) for event in events[self._live_count:]
            ])
            self._live_count = len(events)
            self.scrollToBottom()
        else:
            self.clear()
            self._live_count = 0
            if report:
                self.addItems([
                    event_text(report["started_at"], event)
                    for event in sorted(events, key=lambda event: event["at"])
                ])

def duration(seconds):
    return f"{seconds:.1f} s" if seconds < 60 else f"{int(seconds // 60)} min {seconds % 60:.1f} s"


class MonitoringReport(Card):
    def __init__(self):
        super().__init__("Relatório de monitoramento", "history")
        self._reports = {}
        self.attempts = QComboBox()
        self.attempts.setAccessibleName("Sessão de prova")
        self.attempts.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.attempts.currentIndexChanged.connect(self._select)
        self.body.addWidget(self.attempts)
        self.metrics = State("Resumo", "", "target")
        self.distribution = State("Distribuição temporal dos desvios", "", "history")
        self.body.addWidget(self.metrics)
        self.body.addWidget(self.distribution)
        label = QLabel("Histórico cronológico")
        label.setObjectName("sectionLabel")
        self.body.addWidget(label)
        self.history = MonitoringHistory()
        self.body.addWidget(self.history)
        self.hide()

    def add_report(self, attempt_id, title, report):
        self._reports[attempt_id] = report
        started = (datetime.fromtimestamp(report["started_at"]).strftime("%d/%m %H:%M:%S")
                   if report else "sem dados")
        self.attempts.addItem(f"{title} · {started} · {attempt_id[:8]}", attempt_id)
        self.attempts.setCurrentIndex(self.attempts.count() - 1)
        self.show()

    def _select(self, index):
        report = self._reports.get(self.attempts.itemData(index))
        self.history.show_events(report)
        self.distribution.setVisible(report is not None)
        if report is None:
            self.metrics.set_state("Dados de monitoramento indisponíveis", "notice")
            return
        values = summarize(report)
        elapsed = report["elapsed"]
        if values["valid"] > 0:
            directions = ", ".join(
                f"{DIRECTIONS[direction]}: {count}" for direction, count in values["directions"].items()
            ) or "Nenhum"
            details = (
                f"Desvios por direção · {directions}\n"
                f"Avisos emitidos · {values['warnings']}\n"
                f"Tempo acumulado fora · {duration(values['outside'])}\n"
                f"Maior desvio contínuo · {duration(values['longest'])}"
            )
        else:
            details = "Sem rastreamento válido para medir desvios ou emitir avisos."
        coverage = values["valid"] / elapsed if elapsed else 0
        self.metrics.set_state(
            f"Duração da avaliação · {duration(elapsed)}\n"
            f"Rastreamento válido · {coverage:.1%} ({duration(values['valid'])})\n{details}"
        )
        bins = Counter(int(event["at"] // 60) for event in report["events"] if event["kind"] == "episode")
        self.distribution.set_state(
            "\n".join(f"Minuto {minute + 1} · {count}" for minute, count in sorted(bins.items()))
            or ("Nenhum desvio registrado" if values["valid"] else "Sem rastreamento válido")
        )
