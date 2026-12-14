"""Session-local analysis of calibrated gaze samples."""

from collections import Counter, deque
from copy import copy
from dataclasses import dataclass
from datetime import datetime
from math import isfinite


STATES = {
    "inside": "Olhar dentro da região calibrada",
    "outside": "Olhar fora da região calibrada",
    "blinking": "Piscada detectada",
    "no_face": "Rosto ausente",
    "tracking_lost": "Rastreamento indisponível",
    "camera_off": "Câmera desativada",
    "uncalibrated": "Calibração indisponível",
    "calibrating": "Calibração em andamento",
    "paused": "Conexão interrompida",
}
DIRECTIONS = {
    "left": "Esquerda", "right": "Direita", "up": "Cima", "down": "Baixo",
    **{f"{h}_{v}": f"{label} e {vertical}"
       for h, label in (("left", "Esquerda"), ("right", "Direita"))
       for v, vertical in (("up", "cima"), ("down", "baixo"))},
}
WARNINGS = {
    "discreet": "Volte a olhar para a área da prova.",
    "attention": "Seu olhar permaneceu fora da área da prova. Volte à avaliação.",
    "recurrence": "Houve desvios repetidos. Mantenha a atenção na área da prova.",
}
VALID = ("inside", "outside")


@dataclass(frozen=True)
class MonitoringConfig:
    discreet: float = 2
    attention: float = 5
    recurrence_count: int = 3
    recurrence_window: float = 30
    tolerance: float = .35
    cooldown: float = 2
    max_sample_gap: float = .5


class Monitor:
    def __init__(self, start, started_at, config=MonitoringConfig()):
        self.config = config
        self.start = start
        self.started_at = started_at
        self.last = 0
        self.state = None
        self.direction = None
        self.valid = 0
        self.events = []
        self.episode = None
        self.relevant = deque()
        self.last_warning = float("-inf")
        self.warning = None

    def observe(self, now, state, direction=None):
        at = now - self.start
        if self.state is not None and at - self.last <= self.config.max_sample_gap:
            elapsed = at - self.last
            if self.state in VALID:
                self.valid += elapsed
            if self.state == "outside":
                episode = self.episode
                episode["directions"][self.direction] += elapsed
                episode["end"] = at
        elif self.state is not None:
            self._close()
        if self.episode is not None and (
            state in ("camera_off", "uncalibrated", "calibrating", "paused")
            or at - self.episode["end"] >= self.config.tolerance
        ):
            self._close()

        if state != self.state:
            event = {"kind": "state", "at": at, "state": state}
            if state == "outside":
                event["direction"] = direction
            self.events.append(event)
        self.last, self.state, self.direction = at, state, direction
        if state != "outside":
            return
        if self.episode is None:
            self.episode = {
                "start": at, "end": at, "directions": Counter({direction: 0}),
                "levels": set(), "relevant": False,
            }
        self._consider_warning(at)

    def _consider_warning(self, at):
        episode = self.episode
        duration = sum(episode["directions"].values())
        if duration <= self.config.discreet:
            return
        while self.relevant and at - self.relevant[0] > self.config.recurrence_window:
            self.relevant.popleft()
        if not episode["relevant"]:
            episode["relevant"] = True
            self.relevant.append(at)
        if at - self.last_warning < self.config.cooldown:
            return
        levels = episode["levels"]
        if len(self.relevant) >= self.config.recurrence_count and "recurrence" not in levels:
            level = "recurrence"
            self.relevant.clear()
        elif duration > self.config.attention and "attention" not in levels:
            level = "attention"
        elif not levels:
            level = "discreet"
        else:
            return
        levels.add(level)
        self.warning, self.last_warning = level, at
        self.events.append({"kind": "warning", "at": at, "level": level})

    def _close(self):
        episode = self.episode
        if episode is not None:
            direction, _ = episode["directions"].most_common(1)[0]
            self.events.append({
                "kind": "episode", "at": episode["start"], "end": episode["end"],
                "direction": direction, "outside": sum(episode["directions"].values()),
            })
        self.episode = self.warning = None

    def snapshot(self, now, *, final=False):
        """Close the report at the last observation without changing live state."""
        view = copy(self)
        view.events = self.events.copy()
        if final:
            view._close()
        return {
            "started_at": self.started_at, "elapsed": now - self.start, "valid": self.valid,
            "events": view.events, "final": final,
        }


def read_monitoring(data, *, final=True):
    """Validate a snapshot before displaying or retaining it on the supervisor."""
    def number(value, maximum):
        return type(value) in (int, float) and 0 <= value <= maximum and isfinite(value)

    if not isinstance(data, dict) or data.get("final") is not final:
        return None
    elapsed = data.get("elapsed")
    started_at = data.get("started_at")
    events = data.get("events")
    if (
        not number(elapsed, 10**8) or not number(started_at, 4 * 10**9)
        or not number(data.get("valid"), elapsed + 1e-6) or not isinstance(events, list)
    ):
        return None
    last_end = total_outside = 0
    for event in events:
        if not isinstance(event, dict) or not number(event.get("at"), elapsed):
            return None
        kind = event.get("kind")
        if kind == "episode":
            start, end, outside = event["at"], event.get("end"), event.get("outside")
            if (
                not number(end, elapsed) or start < last_end or end < start
                or not number(outside, end - start + 1e-6)
                or event.get("direction") not in tuple(DIRECTIONS)
            ):
                return None
            last_end = end
            total_outside += outside
        elif kind == "state":
            state = event.get("state")
            if state not in tuple(STATES) or (
                state == "outside" and event.get("direction") not in tuple(DIRECTIONS)
            ):
                return None
        elif kind == "warning":
            if event.get("level") not in tuple(WARNINGS):
                return None
        else:
            return None
    return data if total_outside <= data["valid"] + 1e-6 else None


def summarize(report):
    episodes = [event for event in report["events"] if event["kind"] == "episode"]
    return {
        "directions": dict(Counter(event["direction"] for event in episodes)),
        "warnings": sum(event["kind"] == "warning" for event in report["events"]),
        "outside": sum(event["outside"] for event in episodes),
        "longest": max((event["end"] - event["at"] for event in episodes), default=0),
        "valid": report["valid"],
    }


def event_text(started_at, event):
    def clock(offset):
        return datetime.fromtimestamp(started_at + offset).strftime("%H:%M:%S")

    at = event["at"]
    if event["kind"] == "episode":
        duration = event["end"] - at
        return (f"{clock(at)}–{clock(event['end'])}  Desvio · {DIRECTIONS[event['direction']]}"
                f" · {duration:.1f} s")
    if event["kind"] == "warning":
        return f"{clock(at)}  Aviso · {WARNINGS[event['level']]}"
    state = event["state"]
    detail = f" · {DIRECTIONS[event['direction']]}" if state == "outside" else ""
    return f"{clock(at)}  {STATES[state]}{detail}"
