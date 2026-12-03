"""Расход токенов и стоимость голосовых запросов: разница счётчиков сессии opencode до и после запроса."""
from names import project_name

FIELDS = ("input", "output", "reasoning", "cache_read", "cache_write")


def from_session(d):
    """Счётчики сессии из ответа GET /api/session/{id}."""
    t = d.get("tokens") or {}
    c = t.get("cache") or {}
    m = d.get("model") or {}
    return {
        "cost": float(d.get("cost") or 0),
        "input": float(t.get("input") or 0),
        "output": float(t.get("output") or 0),
        "reasoning": float(t.get("reasoning") or 0),
        "cache_read": float(c.get("read") or 0),
        "cache_write": float(c.get("write") or 0),
        "model": f"{m.get('providerID', '')}/{m.get('id', '')}".strip("/") if m else "",
    }


def delta(before, after):
    """Расход одного запроса. None, если счётчики недоступны."""
    if not before or not after:
        return None
    out = {k: int(max(0, after.get(k, 0) - before.get(k, 0))) for k in FIELDS}
    out["cost"] = round(max(0.0, after.get("cost", 0) - before.get("cost", 0)), 6)
    out["model"] = after.get("model") or before.get("model") or ""
    return out


def tokens(u):
    """Токены без кэша: вход, выход и рассуждения."""
    return int(u.get("input", 0) + u.get("output", 0) + u.get("reasoning", 0))


def summarize(entries, since=0):
    tot = {"requests": 0, "cost": 0.0, **{k: 0 for k in FIELDS}}
    for e in entries:
        u = e.get("usage")
        if not u or e.get("ts", 0) < since:
            continue
        tot["requests"] += 1
        tot["cost"] += u.get("cost", 0)
        for k in FIELDS:
            tot[k] += u.get(k, 0)
    tot["cost"] = round(tot["cost"], 6)
    tot["tokens"] = tokens(tot)
    return tot


def by_project(entries, since=0, limit=5):
    acc = {}
    for e in entries:
        u = e.get("usage")
        if not u or e.get("ts", 0) < since:
            continue
        name = project_name(e.get("project") or e.get("dir") or "") or "?"
        p = acc.setdefault(name, {"project": name, "requests": 0, "cost": 0.0, "tokens": 0})
        p["requests"] += 1
        p["cost"] += u.get("cost", 0)
        p["tokens"] += tokens(u)
    rows = sorted(acc.values(), key=lambda r: (r["cost"], r["tokens"]), reverse=True)[:limit]
    for r in rows:
        r["cost"] = round(r["cost"], 6)
    return rows
