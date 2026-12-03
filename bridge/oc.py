import asyncio
import base64
import json
import subprocess
import urllib.error
import urllib.parse
import urllib.request

import settings
from i18n import t as _t


class OpencodeUnavailable(RuntimeError):
    """opencode не отвечает (ПК выключен, служба остановлена, нет сети)."""


def _http(method, path, body, url, password, timeout=120):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    headers = {"Authorization": "Basic " + base64.b64encode(f"opencode:{password}".encode()).decode()}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url + path, data=data, method=method.upper(), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise RuntimeError(_t("oc.denied", code=e.code))
        if e.code in (502, 503, 504):
            raise OpencodeUnavailable(_t("oc.temp", code=e.code))
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:200]
        except Exception:
            pass
        raise RuntimeError(f"{method} {path} failed: HTTP {e.code} {detail}")
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
        raise OpencodeUnavailable(_t("oc.no_conn", reason=getattr(e, 'reason', e)))
    return json.loads(raw) if raw.strip() else {}


def _cli(method, path, body, timeout=120):
    cmd = [settings.get("opencode_cli"), "api", method, path]
    if body is not None:
        cmd += ["--data", json.dumps(body, ensure_ascii=False)]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    except FileNotFoundError:
        raise OpencodeUnavailable(_t("oc.no_cli"))
    except subprocess.TimeoutExpired:
        raise OpencodeUnavailable(_t("oc.timeout"))
    out = (p.stdout or "").strip()
    if p.returncode != 0:
        raise RuntimeError(f"{method} {path} failed: {(p.stderr or out)[:300]}")
    return json.loads(out) if out else {}


def _api(method, path, body=None, timeout=120):
    url = settings.get("opencode_url")
    if url:
        return _http(method, path, body, url, settings.get("opencode_password"), timeout)
    return _cli(method, path, body, timeout)


def probe(url=None, password=None, cli=None):
    """Проверка доступности для кнопки в панели. Возвращает словарь /api/info."""
    if url:
        return _http("get", "/api/info", None, url.rstrip("/"), password or "", 8)
    cmd = [cli or settings.get("opencode_cli"), "api", "get", "/api/info"]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=25)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout or _t("oc.launch"))[:200])
    return json.loads(p.stdout)


async def available():
    try:
        await asyncio.wait_for(api("get", "/api/info", None, 6), 8)
        return True
    except Exception:
        return False

async def api(method, path, body=None, timeout=120):
    return await asyncio.to_thread(_api, method, path, body, timeout)


async def create_session(title="Voice", directory=None):
    r = await api("post", "/api/session", {"title": title, "location": {"directory": directory or settings.get("work_dir")}})
    return r["data"]["id"]


async def list_projects(limit=9):
    r = await api("get", "/api/project")
    items = r if isinstance(r, list) else r.get("data", [])
    items = [p for p in items if p.get("canonical")]
    items.sort(key=lambda p: p.get("time", {}).get("active") or 0, reverse=True)
    seen, unique = set(), []
    for p in items:
        key = p["canonical"].rstrip("\\/").lower()
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique[:limit]


async def list_sessions(directory, limit=9):
    q = urllib.parse.quote(directory)
    # parentID=null: только корневые сессии, без дочерних сессий сабагентов
    r = await api("get", f"/api/session?limit={limit}&order=desc&parentID=null&directory={q}")
    return r.get("data", [])


async def list_children(session_id):
    r = await api("get", f"/api/session?parentID={session_id}&limit=50&order=desc")
    return r.get("data", [])


async def session_tree(session_id, depth=2, cap=20):
    """Сессия и её сабагенты: [{"id", "title", "child"}]. Ошибка при чтении детей не мешает работать с корнем."""
    tree = [{"id": session_id, "title": "", "child": False}]
    level = [session_id]
    for _ in range(depth):
        nxt = []
        for sid in level:
            try:
                kids = await list_children(sid)
            except Exception:
                kids = []
            for k in kids:
                if len(tree) >= cap:
                    return tree
                tree.append({"id": k["id"], "title": k.get("title") or "", "child": True})
                nxt.append(k["id"])
        level = nxt
        if not level:
            break
    return tree


async def send_prompt(session_id, text):
    return await api("post", f"/api/session/{session_id}/prompt", {"text": text})


async def interrupt(session_id):
    return await api("post", f"/api/session/{session_id}/interrupt")


async def interrupt_tree(session_id):
    """Прерывает сессию и её сабагентов. Ошибку корня пробрасывает, ошибки детей пропускает."""
    tree = await session_tree(session_id)
    await interrupt(session_id)
    for node in tree[1:]:
        try:
            await interrupt(node["id"])
        except Exception:
            pass


async def session_usage(session_id):
    import usage

    r = await api("get", f"/api/session/{session_id}")
    return usage.from_session(r.get("data", {}))


async def safe_usage(session_id):
    """Счётчики сессии вместе с сабагентами: стоимость родителя их не включает."""
    import usage

    try:
        total = None
        for node in await session_tree(session_id):
            u = await session_usage(node["id"])
            if total is None:
                total = u
            else:
                for k in ("cost",) + usage.FIELDS:
                    total[k] = total.get(k, 0) + u.get(k, 0)
        return total
    except Exception:
        return None


async def global_stats(days=30):
    """Сводка opencode за период (экспериментальный endpoint): сессии, токены, стоимость, модели."""
    import time

    to = int(time.time() * 1000)
    frm = to - days * 86400 * 1000
    r = await api("get", f"/api/experimental/session/stats?from={frm}&to={to}&tools=none")
    d = r.get("data", {})
    t = d.get("tokens") or {}
    models = {}
    for m in d.get("models") or []:
        ref = m.get("model") or {}
        key = f"{ref.get('providerID', '')}/{ref.get('id', '')}".strip("/")
        row = models.setdefault(key, {"model": key, "steps": 0, "cost": 0.0, "tokens": 0})
        mt = m.get("tokens") or {}
        row["steps"] += m.get("steps") or 0
        row["cost"] += m.get("cost") or 0
        row["tokens"] += (mt.get("input") or 0) + (mt.get("output") or 0) + (mt.get("reasoning") or 0)
    rows = sorted(models.values(), key=lambda r: r["cost"], reverse=True)[:6]
    for row in rows:
        row["cost"] = round(row["cost"], 4)
    return {
        "days": days,
        "sessions": d.get("sessions") or 0,
        "prompts": d.get("prompts") or 0,
        "cost": round(d.get("cost") or 0, 4),
        "tokens": int((t.get("input") or 0) + (t.get("output") or 0) + (t.get("reasoning") or 0)),
        "models": rows,
    }


async def list_agents():
    r = await api("get", "/api/agent")
    skip = {"compaction", "title", "summary"}
    return [
        {"id": a["id"], "name": a.get("name") or a["id"]}
        for a in r.get("data", [])
        if a.get("mode") == "primary" and a["id"] not in skip
    ]


async def list_models():
    r = await api("get", "/api/model")
    out = []
    for m in r.get("data", []):
        if m.get("type") not in (None, "chat") or m.get("enabled") is False:
            continue
        out.append(
            {
                "key": f"{m['providerID']}/{m['modelID']}",
                "name": m.get("name") or m["modelID"],
                "variants": [v["id"] for v in (m.get("variants") or []) if isinstance(v, dict) and v.get("id")],
            }
        )
    return out


async def apply_settings(session_id, cfg):
    agent, model, variant = cfg.get("agent"), cfg.get("model"), cfg.get("variant")
    if agent:
        await api("post", f"/api/session/{session_id}/agent", {"agent": agent})
    if model or variant:
        if model:
            provider, mid = model.split("/", 1)
        else:
            cur = (await api("get", f"/api/session/{session_id}")).get("data", {}).get("model") or {}
            provider, mid = cur.get("providerID"), cur.get("id")
        if provider and mid:
            m = {"id": mid, "providerID": provider}
            if variant:
                m["variant"] = variant
            await api("post", f"/api/session/{session_id}/model", {"model": m})


async def list_permissions(session_id):
    r = await api("get", f"/api/session/{session_id}/permission")
    return r.get("data", [])


async def list_forms(session_id):
    r = await api("get", f"/api/session/{session_id}/form")
    return r.get("data", [])


async def reply_form(session_id, form_id, answer):
    return await api("post", f"/api/session/{session_id}/form/{form_id}/reply", {"answer": answer})


async def cancel_form(session_id, form_id):
    return await api("delete", f"/api/session/{session_id}/form/{form_id}")


async def reply_permission(session_id, request_id, decision):
    return await api("post", f"/api/session/{session_id}/permission/{request_id}/reply", {"decision": decision})


async def is_active(session_id):
    r = await api("get", "/api/session/active")
    data = r.get("data", r)
    return session_id in json.dumps(data)


async def last_assistant_text(session_id):
    r = await api("get", f"/api/session/{session_id}/message?order=desc&type=assistant&limit=1")
    msgs = r.get("data", [])
    if not msgs:
        return ""
    parts = [c.get("text", "") for c in msgs[0].get("content", []) if c.get("type") == "text"]
    return "\n".join(p.strip() for p in parts if p.strip())


async def _active_retry(session_id, state):
    """is_active с переживанием коротких обрывов связи (до 5 минут подряд)."""
    try:
        r = await is_active(session_id)
        state["down_since"] = None
        return r
    except OpencodeUnavailable:
        import time

        now = time.time()
        if state.get("down_since") is None:
            state["down_since"] = now
        if now - state["down_since"] > 300:
            raise
        return True


async def wait_idle(session_id, timeout=None, poll=3):
    timeout = timeout or settings.get("job_timeout")
    state = {}
    for _ in range(5):
        if await _active_retry(session_id, state):
            break
        await asyncio.sleep(1)
    waited = 0
    while waited < timeout:
        if not await _active_retry(session_id, state):
            return True
        await asyncio.sleep(poll)
        waited += poll
    return False