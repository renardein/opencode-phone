import json
import os
import re

from i18n import t as _t
from config import (
    ARI_APP,
    ARI_PASS,
    ARI_URL,
    ARI_USER,
    DATA_DIR,
    MAX_SPEECH_CHARS,
    OPENCODE_CLI,
    PHONE_ENDPOINT,
    RESULT_OUTPUT,
    ROOT,
    VOICE_HINT,
    WHISPER_MODEL,
    WORK_DIR,
)

PATH = os.path.join(DATA_DIR, "settings.json")
OUTPUTS = ("phone", "pc", "both")
CALL_VIA = ("phone", "cell")

DEFAULTS = {
    "output": RESULT_OUTPUT,
    "opencode_cli": OPENCODE_CLI,
    "opencode_url": "",
    "opencode_password": "",
    "work_dir": WORK_DIR,
    "voice_hint": VOICE_HINT,
    "max_speech_chars": MAX_SPEECH_CHARS,
    "job_timeout": 1800,
    "pickup_delay": 3,
    "hear_tries": 5,
    "web_host": os.environ.get("WEB_HOST") or "127.0.0.1",
    "web_password": "",
    "ari_url": ARI_URL,
    "ari_user": ARI_USER,
    "ari_pass": ARI_PASS,
    "ari_app": ARI_APP,
    "phone_endpoint": PHONE_ENDPOINT,
    "caller_id": '"opencode" <200>',
    "wsl_distro": "Ubuntu",
    "phone_ip": "192.168.1.50",
    "phone_gateway": "",
    "pc_ip": "192.168.1.10",
    "xml_port": 8092,
    "mwi": True,
    "screen_push": True,
    "dnd": False,
    "lang": "en",
    "stay_on_line_sec": 30,
    "ring_by_type": False,
    "ring_alert_template": "Bellcore-dr{n}",
    "quick_dial": "200,220,230,240,500",
    "project_aliases": {},
    "agent_max_pending": 20,
    "agent_ttl_hours": 24,
    "working_interval": 10,
    "whisper_model": WHISPER_MODEL,
    "ntfy_url": "",
    "auto_answer": True,
    "tts_provider": "local",
    "stt_provider": "local",
    "yandex_api_key": "",
    "yandex_folder": "",
    "yandex_voice": "filipp",
    "yandex_emotion": "neutral",
    "yandex_speed": 1.0,
    "call_via": "phone",
    "dial_out": False,
    "cell_number": "",
    "cell_trunk": "android-gw",
    "cell_allowed": [],
    "cell_pin": "",
}
INT_RANGES = {"max_speech_chars": (100, 5000), "job_timeout": (60, 86400), "pickup_delay": (0, 10), "hear_tries": (1, 10), "stay_on_line_sec": (0, 600), "xml_port": (1024, 65535), "agent_max_pending": (1, 200), "agent_ttl_hours": (1, 720), "working_interval": (5, 60)}
WHISPER_MODELS = ("tiny", "base", "small", "medium")
BOOL_KEYS = ("mwi", "screen_push", "auto_answer", "dnd", "ring_by_type", "dial_out")
PROVIDERS = ("local", "yandex")
FLOAT_RANGES = {"yandex_speed": (0.1, 3.0)}
SECRET_KEYS = ("ari_pass", "yandex_api_key", "opencode_password", "web_password", "cell_pin")
YANDEX_TTS_KEYS = ("tts_provider", "yandex_voice", "yandex_emotion", "yandex_speed")
ARI_KEYS = ("ari_url", "ari_user", "ari_pass", "ari_app")


def _read():
    try:
        with open(PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def load():
    raw = _read()
    cur = dict(DEFAULTS)
    for k in DEFAULTS:
        v = raw.get(k)
        if v is None or v == "":
            continue
        if k in BOOL_KEYS:
            v = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes", "on")
        elif k in INT_RANGES:
            try:
                lo, hi = INT_RANGES[k]
                v = max(lo, min(hi, int(v)))
            except (TypeError, ValueError):
                continue
        elif k in FLOAT_RANGES:
            try:
                lo, hi = FLOAT_RANGES[k]
                v = max(lo, min(hi, float(v)))
            except (TypeError, ValueError):
                continue
        elif k == "output" and v not in OUTPUTS:
            continue
        elif k == "lang" and v not in ("ru", "en"):
            continue
        elif k == "project_aliases" and not isinstance(v, dict):
            continue
        elif k == "call_via" and v not in CALL_VIA:
            continue
        elif k == "cell_allowed" and not isinstance(v, list):
            continue
        elif k == "whisper_model" and v not in WHISPER_MODELS:
            continue
        elif k in ("tts_provider", "stt_provider") and v not in PROVIDERS:
            continue
        cur[k] = v
    return cur


def xml_credentials():
    raw = _read()
    secret = raw.get("xml_pass")
    if not secret:
        import secrets

        secret = secrets.token_hex(6)
        raw["xml_pass"] = secret
        with open(PATH, "w", encoding="utf-8") as f:
            json.dump(raw, f, ensure_ascii=False, indent=2)
    return "opencode", secret


def get(key):
    return load()[key]


def output():
    out = get("output")
    if os.name != "nt" and out in ("pc", "both"):
        return "phone"  # динамиков нет там, где нет Windows-звука
    return out


def _aliases(v):
    """Псевдонимы проектов: словарь или строки «папка = как произносить»."""
    if isinstance(v, dict):
        pairs = list(v.items())
    else:
        pairs = []
        for line in str(v or "").splitlines():
            if not line.strip():
                continue
            if "=" not in line:
                raise ValueError(_t("val.aliases"))
            a, b = line.split("=", 1)
            pairs.append((a, b))
    out = {}
    for a, b in pairs:
        a, b = str(a).strip(), str(b).strip()
        if not a or not b or len(a) > 80 or len(b) > 80:
            raise ValueError(_t("val.aliases"))
        out[a] = b
    if len(out) > 200:
        raise ValueError(_t("val.aliases"))
    return out


def _quick_dial(v):
    codes = [c for c in re.split(r"[\s,;]+", str(v or "").strip()) if c]
    if not codes or len(codes) > 10 or any(not re.match(r"^\d{1,4}$", c) for c in codes):
        raise ValueError(_t("val.quick"))
    return ",".join(codes)


def _cell_allowed(v):
    items = v if isinstance(v, list) else re.split(r"[\s,;]+", str(v or ""))
    out = []
    for n in items:
        n = str(n).strip()
        if not n:
            continue
        if not re.match(r"^\+?\d{3,20}$", n):
            raise ValueError(_t("val.cell_allowed"))
        if n not in out:
            out.append(n)
    if len(out) > 20:
        raise ValueError(_t("val.cell_allowed"))
    return out


def _validate(k, v):
    if k == "project_aliases":
        return _aliases(v)
    if k == "cell_allowed":
        return _cell_allowed(v)
    if k == "call_via":
        v = str(v).strip()
        if v not in CALL_VIA:
            raise ValueError(_t("val.call_via"))
        return v
    if k == "cell_number":
        v = re.sub(r"[\s\-()]", "", str(v or ""))
        if v and not re.match(r"^\+?\d{3,20}$", v):
            raise ValueError(_t("val.cell_number"))
        return v
    if k == "cell_trunk":
        v = str(v).strip()
        if not re.match(r"^[\w.\-]+$", v):
            raise ValueError(_t("val.cell_trunk"))
        return v
    if k == "cell_pin":
        v = str(v).strip()
        if not re.match(r"^\d{4,8}$", v):
            raise ValueError(_t("val.cell_pin"))
        return v
    if k == "quick_dial":
        return _quick_dial(v)
    if k == "whisper_model":
        v = str(v).strip()
        if v not in WHISPER_MODELS:
            raise ValueError(_t("val.whisper"))
        return v
    if k in BOOL_KEYS:
        return v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes", "on")
    if k == "web_host":
        v = str(v).strip()
        if not re.match(r"^(\d{1,3}\.){3}\d{1,3}$", v):
            raise ValueError(_t("val.web_host"))
        return v
    if k == "web_password":
        v = str(v)
        if len(v) < 8 or re.search(r"\s", v):
            raise ValueError(_t("val.web_password"))
        return v
    if k == "phone_gateway":
        v = str(v).strip()
        if v and not re.match(r"^(\d{1,3}\.){3}\d{1,3}$", v):
            raise ValueError(_t("val.gateway"))
        return v
    if k in ("phone_ip", "pc_ip"):
        v = str(v).strip()
        if not re.match(r"^(\d{1,3}\.){3}\d{1,3}$", v):
            raise ValueError(_t("val.ipv4", k=k))
        return v
    if k in INT_RANGES:
        lo, hi = INT_RANGES[k]
        try:
            n = int(v)
        except (TypeError, ValueError):
            raise ValueError(_t("val.number", k=k))
        if not lo <= n <= hi:
            raise ValueError(_t("val.range", k=k, lo=lo, hi=hi))
        return n
    if k in FLOAT_RANGES:
        lo, hi = FLOAT_RANGES[k]
        try:
            x = float(v)
        except (TypeError, ValueError):
            raise ValueError(_t("val.number", k=k))
        if not lo <= x <= hi:
            raise ValueError(_t("val.range", k=k, lo=lo, hi=hi))
        return x
    v = str(v).strip()
    if k in ("tts_provider", "stt_provider") and v not in PROVIDERS:
        raise ValueError(_t("val.provider", k=k))
    if k in ("yandex_voice", "yandex_emotion") and not re.match(r"^[\w\-]+$", v):
        raise ValueError(_t("val.chars", k=k))
    if k == "yandex_folder" and v and not re.match(r"^[\w\-]{1,50}$", v):
        raise ValueError(_t("val.folder"))
    if k == "yandex_api_key" and re.search(r"\s", v):
        raise ValueError(_t("val.api_key"))
    if k == "output" and v not in OUTPUTS:
        raise ValueError(_t("val.output"))
    if k == "lang" and v not in ("ru", "en"):
        raise ValueError(_t("val.lang"))
    if k == "ring_alert_template":
        v = str(v).strip()
        if not v or len(v) > 80 or re.search(r"[\r\n]", v):
            raise ValueError(_t("val.ring_template"))
        return v
    if k == "ntfy_url":
        if v and not re.match(r"^https?://[^\s]+$", v):
            raise ValueError(_t("val.ntfy"))
        return v
    if k == "opencode_url":
        v = v.rstrip("/")
        if v and not re.match(r"^https?://[^\s/]+(:\d+)?$", v):
            raise ValueError(_t("val.oc_url"))
        return v
    if k == "ari_url":
        if not re.match(r"^https?://[^\s/]+(:\d+)?$", v.rstrip("/")):
            raise ValueError(_t("val.ari_url"))
        v = v.rstrip("/")
    if k == "phone_endpoint" and not re.match(r"^[A-Za-z]+/[\w.\-]+$", v):
        raise ValueError(_t("val.endpoint"))
    if k == "wsl_distro" and not re.match(r"^[\w.\-]+$", v):
        raise ValueError(_t("val.wsl"))
    if k in ("opencode_cli", "ari_user", "ari_app", "voice_hint") and not v:
        raise ValueError(_t("val.empty", k=k))
    return v


def save(patch):
    raw = _read()
    for k, v in (patch or {}).items():
        if k not in DEFAULTS:
            continue
        if k in SECRET_KEYS and not str(v).strip():
            continue
        raw[k] = _validate(k, v)
    via = raw.get("call_via", DEFAULTS["call_via"])
    if via == "cell" and not raw.get("cell_number"):
        raise ValueError(_t("val.cell_need_number"))
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False, indent=2)
    return load()


def clear_secret(key):
    if key not in SECRET_KEYS:
        return
    raw = _read()
    raw.pop(key, None)
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False, indent=2)
