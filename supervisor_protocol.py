import json


SUPERVISOR_HOST = "127.0.0.1"
SUPERVISOR_PORT = 8765
SUPERVISOR_URL = f"ws://{SUPERVISOR_HOST}:{SUPERVISOR_PORT}"
VIDEO_SIZE = (640, 480)
EXAM_DEV_MODE_NOTICE = "Modo de desenvolvimento · monitoramento não obrigatório"
EXAM_PASS_RULE = "Aprovação com mais de 50% de acertos"

DIRECTION_LABELS = {
    "left": "Olhando para a esquerda",
    "right": "Olhando para a direita",
    "center": "Olhando para o centro",
    "on_screen": "Olhando para a tela",
    "off_screen": "Olhando para fora da tela",
    "blinking": "Piscando",
    "not_detected": "Rosto/pupilas não detectados",
}


CALIBRATION_STATES = {
    "pending": "Não realizada",
    "running": "Em andamento",
    "ready": "Concluída",
}


def encode_message(message_type, **fields):
    return json.dumps({"type": message_type, **fields})


def encode_status(camera_active, direction, calibration="pending"):
    return encode_message(
        "status", camera_active=camera_active, direction=direction, calibration=calibration
    )


def decode_message(message):
    try:
        status = json.loads(message)
    except (ValueError, RecursionError):
        return {}

    return status if isinstance(status, dict) else {}


def decode_status(status):
    if status.get("type") != "status":
        return None
    if type(status.get("camera_active")) is not bool or "direction" not in status:
        return None

    camera_active = status["camera_active"]
    direction = status["direction"]
    if direction is not None:
        if not camera_active or not isinstance(direction, str) or direction not in DIRECTION_LABELS:
            return None
    calibration = status.get("calibration", "pending")
    if not isinstance(calibration, str) or calibration not in CALIBRATION_STATES:
        return None
    return camera_active, direction, calibration


def _valid_items(items, label):
    if not isinstance(items, list) or not items:
        return False
    ids = set()
    for item in items:
        if not isinstance(item, dict):
            return False
        item_id = item.get("id")
        if not isinstance(item_id, str) or not item_id or item_id in ids:
            return False
        if not isinstance(item.get(label), str) or not item[label].strip():
            return False
        ids.add(item_id)
    return True


def valid_exam(exam):
    if not isinstance(exam, dict) or not _valid_items([exam], "title"):
        return False
    questions = exam.get("questions")
    return _valid_items(questions, "prompt") and all(
        question.get("type") == "single_choice"
        and _valid_items(question.get("options"), "text")
        and len(question["options"]) >= 2
        for question in questions
    )


def valid_answers(exam, answers):
    questions = exam["questions"]
    return isinstance(answers, dict) and len(answers) == len(questions) and all(
        answers.get(question["id"]) in [option["id"] for option in question["options"]]
        for question in questions
    )


def public_exam(exam):
    """Copy only fields that belong in the participant's question payload."""
    public = {key: exam[key] for key in ("id", "title")}
    for key in ("description", "instructions"):
        if isinstance(exam.get(key), str):
            public[key] = exam[key]
    public["questions"] = [
        {
            "id": question["id"],
            "type": question["type"],
            "prompt": question["prompt"],
            "options": [
                {"id": option["id"], "text": option["text"]}
                for option in question["options"]
            ],
        }
        for question in exam["questions"]
    ]
    return public


def format_exam_result(result):
    if not isinstance(result, dict):
        return None
    correct = result.get("correct")
    total = result.get("total")
    if type(correct) is not int or type(total) is not int or not 0 <= correct <= total or not total:
        return None
    outcome = "Aprovado" if 2 * correct > total else "Reprovado"
    percent = f"{100 * correct / total:.2f}".rstrip("0").rstrip(".").replace(".", ",")
    return f"{outcome} · {correct} de {total} acertos ({percent}%)"
