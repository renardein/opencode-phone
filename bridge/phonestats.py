"""Статистика RTP последнего звонка с веб-страницы телефона Cisco (нужен включённый webAccess)."""
import re
import urllib.request

import settings

# ключи в английском виде одинаковы при любом языке интерфейса телефона
KEYS = (
    "Remote Address",
    "Start Time",
    "Sender Codec",
    "Rcvr Codec",
    "Sender Packets",
    "Rcvr Packets",
    "Rcvr Lost Packets",
    "Rcvr Discarded",
    "Avg Jitter",
    "Max Jitter",
    "MOS LQK",
)


def _extract(html, key):
    m = re.search(
        r"<B>\s*" + re.escape(key) + r"\s*</B>\s*</TD>\s*<TD[^>]*>\s*</TD>\s*<TD[^>]*>\s*<B>(.*?)</B>",
        html,
        re.S | re.I,
    )
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else None


def parse(html):
    return {k: v for k in KEYS if (v := _extract(html, k)) is not None}


def _num(v):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return 0.0


def fetch(streams=(0, 1)):
    ip = settings.get("phone_ip")
    best = None
    for n in streams:
        url = f"http://{ip}/CGI/Java/Serviceability?adapter=device.statistics.streaming.{n}"
        try:
            with urllib.request.urlopen(url, timeout=6) as r:
                html = r.read().decode("utf-8", "replace")
        except Exception as e:
            raise RuntimeError(str(getattr(e, "reason", e)))
        data = parse(html)
        if not data:
            continue
        data["Stream"] = str(n + 1)
        if best is None:
            best = data
        if _num(data.get("Sender Packets")) > 0 or _num(data.get("Rcvr Packets")) > 0:
            return data
    if best is None:
        raise RuntimeError("no statistics on the phone page")
    return best
