import json
import os

from config import DATA_DIR, PROJECT_ALIASES

PATH = os.path.join(DATA_DIR, "bindings.json")


def load():
    try:
        with open(PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save(data):
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def project_name(canonical):
    base = os.path.basename(canonical.rstrip("\\/")) or canonical
    return PROJECT_ALIASES.get(base, base)
