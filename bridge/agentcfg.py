import json
import os

from config import DATA_DIR

PATH = os.path.join(DATA_DIR, "agent.json")
KEYS = ("agent", "model", "variant")


def load():
    try:
        with open(PATH, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = {}
    return {k: str(data.get(k) or "") for k in KEYS}


def clean(data):
    return {k: str((data or {}).get(k) or "") for k in KEYS}


def save(data):
    c = clean(data)
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False, indent=2)
    return c


def effective(override=None):
    base = load()
    for k, v in clean(override).items():
        if v:
            base[k] = v
    return base
