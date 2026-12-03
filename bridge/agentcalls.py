"""Вопросы и объявления, которые агент отправляет пользователю по телефону (и «голосовая почта» для неотвеченных)."""
import json
import os
import threading
import time
import uuid

from config import DATA_DIR
from i18n import t as _t

PATH = os.path.join(DATA_DIR, "agent_calls.json")


def _max_pending():
    import settings

    return settings.get("agent_max_pending")


def _ttl():
    import settings

    return settings.get("agent_ttl_hours") * 3600
_lock = threading.Lock()

# queued -> calling -> asked -> answered | delivered | voicemail -> (answered | delivered) | expired
ACTIVE = ("queued", "calling", "asked")


def _load():
    try:
        with open(PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save(items):
    tmp = PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items[-200:], f, ensure_ascii=False, indent=1)
    os.replace(tmp, PATH)


def create(kind, text, options=None, project=None):
    if kind not in ("ask", "notify"):
        raise ValueError(_t("ac.kind"))
    text = str(text or "").strip()
    if not 1 <= len(text) <= 800:
        raise ValueError(_t("ac.text"))
    opts = [str(o).strip()[:60] for o in (options or []) if str(o).strip()][:6]
    with _lock:
        items = _load()
        pending = [i for i in items if i["status"] in ACTIVE or i["status"] == "voicemail"]
        if len(pending) >= _max_pending():
            raise ValueError(_t("ac.many"))
        item = {
            "id": "ac" + uuid.uuid4().hex[:8],
            "ts": time.time(),
            "kind": kind,
            "text": text,
            "options": opts,
            "project": (str(project).strip()[:60] if project else None),
            "status": "queued",
            "answer": None,
        }
        items.append(item)
        _save(items)
    return item


def get(item_id):
    with _lock:
        for i in _load():
            if i["id"] == item_id:
                return i
    return None


def update(item_id, **fields):
    with _lock:
        items = _load()
        for i in items:
            if i["id"] == item_id:
                i.update(fields)
                _save(items)
                return i
    return None


def voicemail_items():
    with _lock:
        return [i for i in _load() if i["status"] == "voicemail"]


def voicemail_count():
    return len(voicemail_items())


def recent(limit=30):
    with _lock:
        return list(reversed(_load()[-limit:]))


def expire():
    """Старые необработанные записи помечаются истёкшими. Возвращает число изменённых."""
    n = 0
    now = time.time()
    ttl = _ttl()
    with _lock:
        items = _load()
        for i in items:
            if i["status"] in ACTIVE + ("voicemail",) and now - i["ts"] > ttl:
                i["status"] = "expired"
                n += 1
        if n:
            _save(items)
    return n


def reset_stuck():
    """При старте моста вызовы, застрявшие в процессе, уходят в голосовую почту."""
    n = 0
    with _lock:
        items = _load()
        for i in items:
            if i["status"] in ACTIVE:
                i["status"] = "voicemail"
                n += 1
        if n:
            _save(items)
    return n
