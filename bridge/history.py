import json
import os
import threading
import time
import uuid

from config import DATA_DIR

PATH = os.path.join(DATA_DIR, "history.jsonl")
_lock = threading.Lock()


def _read_all():
    try:
        with open(PATH, encoding="utf-8") as f:
            lines = f.readlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return out


def _write_all(entries):
    tmp = PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    os.replace(tmp, PATH)


def add(entry):
    entry = {"id": uuid.uuid4().hex[:10], "ts": time.time(), "heard": False, **entry}
    with _lock, open(PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def all_entries():
    with _lock:
        return _read_all()


def items(limit=50):
    with _lock:
        data = _read_all()
    return list(reversed(data[-limit:]))


def get(entry_id):
    with _lock:
        for e in _read_all():
            if e.get("id") == entry_id:
                return e
    return None


def find_audio(audio):
    with _lock:
        for e in reversed(_read_all()):
            if e.get("audio") == audio:
                return e
    return None


def latest():
    with _lock:
        data = _read_all()
    return data[-1] if data else None


def unheard(limit=5):
    with _lock:
        data = _read_all()
    new = [e for e in data if e.get("heard") is False]
    return new[:limit]


def unheard_count():
    with _lock:
        return sum(1 for e in _read_all() if e.get("heard") is False)


def mark_heard(audio=None, entry_id=None):
    changed = 0
    with _lock:
        data = _read_all()
        for e in data:
            if e.get("heard") is False and ((audio and e.get("audio") == audio) or (entry_id and e.get("id") == entry_id)):
                e["heard"] = True
                changed += 1
        if changed:
            _write_all(data)
    return changed
