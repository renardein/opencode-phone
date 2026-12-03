import json
import os

from config import DATA_DIR
from names import project_name  # noqa: F401

PATH = os.path.join(DATA_DIR, "bindings.json")


def load():
    try:
        with open(PATH, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return {}
    for b in data.values():
        b["name"] = project_name(b.get("dir") or b.get("name") or "")
    return data


def save(data):
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

