import json
import os

from config import DATA_DIR

PATH = os.path.join(DATA_DIR, "voice.json")
DEFAULT = {"speaker": "aidar", "speaker_en": "en_0", "rvc": True, "pitch": -2, "index_rate": 0.5}


def load():
    try:
        with open(PATH, encoding="utf-8") as f:
            return {**DEFAULT, **json.load(f)}
    except Exception:
        return dict(DEFAULT)


def save(data, lang="ru"):
    cur = load()
    key = "speaker_en" if lang == "en" else "speaker"
    clean = {
        "speaker": cur["speaker"],
        "speaker_en": cur["speaker_en"],
        "rvc": bool(data.get("rvc", True)),
        "pitch": max(-12, min(12, int(data.get("pitch", 0)))),
        "index_rate": max(0.0, min(1.0, float(data.get("index_rate", 0.5)))),
    }
    clean[key] = str(data.get("speaker") or DEFAULT[key])
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(clean, f, ensure_ascii=False, indent=2)
    return clean
