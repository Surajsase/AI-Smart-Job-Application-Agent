import json
from datetime import datetime
from pathlib import Path


LOG_PATH = Path(__file__).resolve().parents[1] / "data" / "app_events.jsonl"


def log_event(event_type: str, payload: dict):
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "ts": datetime.utcnow().isoformat() + "Z",
        "event_type": event_type,
        "payload": payload or {},
    }
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


def read_recent_events(limit: int = 200) -> list:
    if not LOG_PATH.exists():
        return []
    lines = LOG_PATH.read_text(encoding="utf-8").splitlines()
    out = []
    for line in lines[-limit:]:
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out[::-1]
