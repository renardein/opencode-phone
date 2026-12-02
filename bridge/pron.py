import json
import os
import re

from config import DATA_DIR

PATH = os.path.join(DATA_DIR, "pron.json")


def load():
    try:
        with open(PATH, encoding="utf-8") as f:
            data = json.load(f)
        return [{"from": str(x["from"]), "to": str(x["to"])} for x in data if x.get("from")]
    except Exception:
        return []


def save(items):
    clean = [{"from": str(x["from"]).strip(), "to": str(x["to"]).strip()} for x in items if str(x.get("from", "")).strip()]
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(clean, f, ensure_ascii=False, indent=2)
    return clean


def apply(text):
    items = sorted(load(), key=lambda x: len(x["from"]), reverse=True)
    for it in items:
        pat = r"(?<![\w])" + re.escape(it["from"]) + r"(?![\w])"
        text = re.sub(pat, lambda m, t=it["to"]: t, text, flags=re.IGNORECASE)
    return text
