import asyncio
import base64
import hashlib
import hmac
import json
import os
import re
import socket
import time
import urllib.error
import urllib.request

from aiohttp import ClientSession, ClientTimeout, web

import agentcfg
import bindings
import history
import oc
import names
import phonebook as pbook
import pron
import settings
import sysutil
import translit
import usage
import voice
from i18n import CTX, agent_hint, lang as ui_lang, t, tv, voice_lang
from config import AUDIO_DIR_WIN, LOG_FILE, ROOT

INDEX = os.path.join(ROOT, "bridge", "static", "index.html")
CODE_RE = re.compile(r"^3\d\d$")


async def index(request):
    return web.FileResponse(INDEX)


async def i18n_js(request):
    return web.FileResponse(os.path.join(os.path.dirname(INDEX), "i18n-en.js"))


async def projects(request):
    items = await oc.list_projects(30)
    return web.json_response(
        [{"dir": p["canonical"], "name": names.project_name(p["canonical"])} for p in items]
    )


async def sessions(request):
    directory = request.query.get("dir", "")
    items = await oc.list_sessions(directory, 50) if directory else []
    return web.json_response([{"id": s["id"], "title": s.get("title") or s["id"]} for s in items])


async def phonebook(request):
    return web.json_response({"items": pbook.entries(t)})


async def phone_stats(request):
    import phonestats

    try:
        data = await asyncio.to_thread(phonestats.fetch)
    except Exception as e:
        return web.json_response({"ok": False, "error": t("api.stats_off", err=str(e)[:120])})
    return web.json_response({"ok": True, "stats": data})


async def get_usage(request):
    now = time.time()
    entries = history.all_entries()
    periods = {"day": now - 86400, "week": now - 7 * 86400, "month": now - 30 * 86400, "all": 0}
    out = {
        "voice": {k: usage.summarize(entries, since) for k, since in periods.items()},
        "projects": usage.by_project(entries, now - 30 * 86400),
        "opencode": None,
    }
    try:
        out["opencode"] = await oc.global_stats(30)
    except Exception:
        pass
    return web.json_response(out)


async def get_bindings(request):
    return web.json_response(bindings.load())


async def put_binding(request):
    body = await request.json()
    code = str(body.get("code", "")).strip()
    directory = body.get("dir", "")
    if not CODE_RE.match(code):
        return web.json_response({"error": t("api.code3")}, status=400)
    if not directory:
        return web.json_response({"error": t("api.choose_project")}, status=400)
    data = bindings.load()
    data[code] = {
        "dir": directory,
        "name": bindings.project_name(directory),
        "session_id": body.get("session_id") or None,
        "title": body.get("title") or tv("api.new_session"),
        **agentcfg.clean(body),
    }
    bindings.save(data)
    return web.json_response(data)


async def delete_binding(request):
    code = request.match_info["code"]
    data = bindings.load()
    data.pop(code, None)
    bindings.save(data)
    return web.json_response(data)


TTS = "http://127.0.0.1:8091"


async def get_voice(request):
    speakers = []
    try:
        async with ClientSession() as s:
            async with s.get(TTS + "/speakers", params={"lang": voice_lang()}, timeout=ClientTimeout(total=5)) as r:
                speakers = await r.json()
    except Exception:
        pass
    health = await asyncio.to_thread(_check_tts)
    return web.json_response(
        {
            "settings": {**voice.load(), "speaker": voice.load()["speaker_en" if voice_lang() == "en" else "speaker"]},
            "lang": voice_lang(),
            "speakers": speakers,
            "tts": health.get("info") or {},
            "provider": settings.get("tts_provider"),
        }
    )


async def put_voice(request):
    body = await request.json()
    try:
        saved = voice.save(body, voice_lang())
    except Exception as e:
        return web.json_response({"error": str(e)}, status=400)
    cb = request.app.get("on_voice_change")
    if cb:
        asyncio.create_task(cb())
    return web.json_response(saved)


async def preview(request):
    body = await request.json()
    sample = tv("sample")
    if settings.get("tts_provider") == "yandex" and voice_lang() == "ru":
        import yandex

        try:
            spoken = translit.normalize(pron.apply(sample), numbers=False)
            data = await asyncio.to_thread(yandex.tts_wav, spoken, 48000)
        except Exception as e:
            return web.json_response({"error": "Yandex: " + str(e)[:200]}, status=502)
        return web.Response(body=data, content_type="audio/wav")
    payload = {
        "text": translit.normalize(sample) if voice_lang() == "ru" else sample,
        "lang": voice_lang(),
        "speaker": body.get("speaker"),
        "rvc": bool(body.get("rvc", True)),
        "pitch": int(body.get("pitch", 0)),
        "index_rate": float(body.get("index_rate", 0.5)),
    }
    try:
        async with ClientSession() as s:
            async with s.post(TTS + "/tts", json=payload, timeout=ClientTimeout(total=120)) as r:
                data = await r.read()
                if r.status >= 300:
                    return web.json_response({"error": "TTS " + str(r.status)}, status=502)
    except Exception as e:
        return web.json_response({"error": t("api.tts_down") + str(e)}, status=502)
    return web.Response(body=data, content_type="audio/wav")


_status_cache = {"t": 0, "data": None}


def _check_tts():
    try:
        with urllib.request.urlopen(TTS + "/health", timeout=3) as r:
            return {"ok": True, "info": json.loads(r.read().decode("utf-8"))}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _check_opencode():
    try:
        info = oc._api("get", "/api/info", None, 6)
        return {"ok": True, "info": {"version": info.get("version"), "host": info.get("hostname")}}
    except Exception as e:
        return {"ok": False, "error": str(e)[:200]}


def _check_asterisk():
    try:
        p = sysutil.asterisk_cli("pjsip show contacts")
        if p.returncode != 0:
            return {"ok": False, "error": (p.stderr or p.stdout)[:200], "phones": []}
        phones = []
        for line in p.stdout.splitlines():
            m = re.search(r"Contact:\s+(\d+)/\S+.*?\s(Avail|Unavail|NonQual|Created|Removed)\s+(\S+)", line)
            if m:
                phones.append({"ext": m.group(1), "state": m.group(2), "rtt": m.group(3)})
        return {"ok": True, "phones": phones}
    except Exception as e:
        return {"ok": False, "error": str(e)[:200], "phones": []}


def _check_tftp():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(2)
        s.sendto(b"\x00\x01dialplan.xml\x00octet\x00", ("127.0.0.1", 69))
        data, _ = s.recvfrom(600)
        s.close()
        return {"ok": data[:2] == b"\x00\x03"}
    except Exception as e:
        return {"ok": False, "error": str(e)[:100]}


def _external():
    return {
        "tts": _check_tts(),
        "opencode": _check_opencode(),
        "asterisk": _check_asterisk(),
        "tftp": _check_tftp(),
    }


def _tail(path, n=14):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return [l.rstrip() for l in f.readlines()[-n:]]
    except OSError:
        return []


async def get_status(request):
    now = time.time()
    if now - _status_cache["t"] > 8 or _status_cache["data"] is None:
        _status_cache["data"] = await asyncio.to_thread(_external)
        _status_cache["t"] = time.time()
    cb = request.app.get("status_cb")
    data = dict(_status_cache["data"])
    data["bridge"] = cb() if cb else {}
    try:
        lines = max(1, min(int(request.query.get("lines", 14)), 500))
    except ValueError:
        lines = 14
    data["log"] = _tail(LOG_FILE, lines)
    return web.json_response(data)


async def get_history(request):
    items = history.items(50)
    for it in items:
        it["project"] = names.project_name(it.get("project") or it.get("dir") or "")
        base = it.get("audio", "")
        it["hifi"] = os.path.exists(os.path.join(AUDIO_DIR_WIN, base + ".hifi.wav"))
        it["phone"] = os.path.exists(os.path.join(AUDIO_DIR_WIN, base + ".wav"))
    return web.json_response(items)


async def get_audio(request):
    name = request.match_info["name"]
    if not re.match(r"^[\w.\-]+\.wav$", name):
        raise web.HTTPNotFound()
    path = os.path.join(AUDIO_DIR_WIN, name)
    if not os.path.isfile(path):
        raise web.HTTPNotFound()
    return web.FileResponse(path)


async def agent_options(request):
    try:
        agents, models = await asyncio.gather(oc.list_agents(), oc.list_models())
    except Exception as e:
        return web.json_response({"error": "opencode: " + str(e)[:200]}, status=502)
    return web.json_response({"agents": agents, "models": models, "settings": agentcfg.load()})


async def put_agent_settings(request):
    return web.json_response(agentcfg.save(await request.json()))


async def get_pron(request):
    return web.json_response(pron.load())


async def put_pron(request):
    items = await request.json()
    saved = pron.save(items if isinstance(items, list) else [])
    cb = request.app.get("on_voice_change")
    if cb:
        asyncio.create_task(cb())
    return web.json_response(saved)


async def get_settings(request):
    s = settings.load()
    for k in settings.SECRET_KEYS:
        s.pop(k, None)
    s["cell_pin_set"] = bool(settings.get("cell_pin"))
    return web.json_response(s)


async def post_restart(request):
    """Останавливает процесс моста; в Docker (restart: unless-stopped) он сразу запускается заново."""
    cb = request.app.get("status_cb")
    if cb and (cb() or {}).get("calls"):
        return web.json_response({"error": t("api.restart_busy")}, status=409)
    asyncio.get_running_loop().call_later(1.0, os._exit, 0)
    return web.json_response({"ok": True})


async def put_settings(request):
    old = settings.load()
    body = await request.json()
    if body.pop("clear_cell_pin", False):
        settings.clear_secret("cell_pin")
    try:
        saved = settings.save(body)
    except ValueError as e:
        return web.json_response({"error": str(e)}, status=400)
    for k in settings.SECRET_KEYS:
        saved.pop(k, None)
    saved["cell_pin_set"] = bool(settings.get("cell_pin"))
    vcb = request.app.get("on_voice_change")
    if vcb and saved.get("lang") != old.get("lang"):
        asyncio.create_task(vcb())
    return web.json_response(saved)


OC_KEYS = ("opencode_cli", "opencode_url", "work_dir", "voice_hint", "max_speech_chars", "job_timeout")
YA_KEYS = ("tts_provider", "stt_provider", "yandex_folder", "yandex_voice", "yandex_emotion", "yandex_speed")
PANEL_KEYS = ("web_host",)
PBX_KEYS = ("ari_url", "ari_user", "ari_app", "phone_endpoint", "caller_id", "wsl_distro", "pickup_delay", "hear_tries")


async def get_integration(request):
    s = settings.load()
    return web.json_response(
        {
            "opencode": {**{k: s[k] for k in OC_KEYS}, "voice_hint": agent_hint(), "has_pass": bool(s["opencode_password"])},
            "pbx": {**{k: s[k] for k in PBX_KEYS}, "has_pass": bool(s["ari_pass"])},
            "yandex": {**{k: s[k] for k in YA_KEYS}, "has_key": bool(s["yandex_api_key"])},
            "panel": {"web_host": s["web_host"], "has_password": bool(s["web_password"])},
        }
    )


async def put_integration(request):
    body = await request.json()
    ya = body.get("yandex") or {}
    if ya.pop("clear_key", False):
        settings.clear_secret("yandex_api_key")
    patch = {**(body.get("opencode") or {}), **(body.get("pbx") or {}), **ya, **(body.get("panel") or {})}
    wd = str(patch.get("work_dir", "")).strip()
    remote = str(patch.get("opencode_url", settings.get("opencode_url"))).strip()
    if wd and not remote and not os.path.isdir(wd):
        return web.json_response({"error": t("api.no_dir") + wd}, status=400)
    old = settings.load()
    try:
        new = settings.save(patch)
    except ValueError as e:
        return web.json_response({"error": str(e)}, status=400)
    cb = request.app.get("ari_reconnect")
    if cb and any(old[k] != new[k] for k in settings.ARI_KEYS):
        asyncio.create_task(cb())
    vcb = request.app.get("on_voice_change")
    if vcb and any(old[k] != new[k] for k in settings.YANDEX_TTS_KEYS + ("lang",)):
        asyncio.create_task(vcb())
    return web.json_response({"ok": True})


def _ari_get(vals, path):
    import base64

    token = base64.b64encode(f"{vals['ari_user']}:{vals['ari_pass']}".encode()).decode()
    req = urllib.request.Request(vals["ari_url"] + "/ari" + path, headers={"Authorization": "Basic " + token})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise RuntimeError(t("api.bad_ari_auth"))
        if e.code == 404:
            raise RuntimeError(t("api.not_found404"))
        raise RuntimeError(f"HTTP {e.code}")
    except urllib.error.URLError as e:
        raise RuntimeError(t("api.no_conn") + str(e.reason))


def _test_integration(target, vals):
    if target == "opencode":
        info = oc.probe(vals.get("opencode_url") or None, vals.get("opencode_password"), vals.get("opencode_cli"))
        where = t("api.over_net") + vals["opencode_url"] if vals.get("opencode_url") else t("api.local")
        return t("api.oc_info", where=where, version=info.get("version", "?"), host=info.get("hostname", "?"))
    if target == "ari":
        info = _ari_get(vals, "/asterisk/info")
        return "Asterisk " + str((info.get("system") or {}).get("version", "?"))
    if target == "phone":
        tech, _, res = vals["phone_endpoint"].partition("/")
        ep = _ari_get(vals, f"/endpoints/{tech}/{res}")
        state = ep.get("state", "?")
        if state != "online":
            raise RuntimeError(t("api.phone_off", ep=vals["phone_endpoint"], state=state))
        return t("api.phone_on", ep=vals["phone_endpoint"])
    if target == "yandex":
        import yandex

        return yandex.selftest(vals)
    raise RuntimeError(t("api.unknown_check"))


async def test_integration(request):
    body = await request.json()
    vals = settings.load()
    for k, v in (body.get("values") or {}).items():
        if k in vals and str(v).strip():
            vals[k] = str(v).strip()
    try:
        detail = await asyncio.to_thread(_test_integration, body.get("target"), vals)
        return web.json_response({"ok": True, "detail": detail})
    except Exception as e:
        return web.json_response({"ok": False, "detail": str(e)[:300]})


async def post_test_call(request):
    cb = request.app.get("test_call")
    if not cb:
        return web.json_response({"error": t("api.unavailable")}, status=400)
    asyncio.create_task(cb())
    return web.json_response({"ok": True})


SESSION_COOKIE = "ocv_session"
SESSION_TTL = 12 * 3600
PUBLIC_PATHS = ("/login", "/logout")
LOGIN_PAGE = """<!doctype html>
<html lang="__LANG__"><head><meta charset="utf-8"><title>__TITLE__</title>
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="color-scheme" content="light dark">
<style>
:root{--ground:oklch(0.972 0.007 85);--surface:oklch(0.996 0.003 85);--ink:oklch(0.25 0.02 230);--muted:oklch(0.47 0.022 230);--line:oklch(0.78 0.015 85);--accent:oklch(0.48 0.1 205);--accent-ink:oklch(0.99 0.005 205);--bad:oklch(0.52 0.19 27);--lamp:oklch(0.82 0.165 78);--rail:oklch(0.265 0.04 215)}
@media (prefers-color-scheme:dark){:root{--ground:oklch(0.2 0.015 230);--surface:oklch(0.245 0.018 230);--ink:oklch(0.93 0.01 230);--muted:oklch(0.73 0.02 230);--line:oklch(0.45 0.025 230);--accent:oklch(0.74 0.11 200);--accent-ink:oklch(0.2 0.03 220);--bad:oklch(0.72 0.17 25);--rail:oklch(0.165 0.03 220)}}
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;padding:20px;background:var(--ground);color:var(--ink);font:15px/1.5 ui-sans-serif,"Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,Roboto,Arial,sans-serif;caret-color:var(--accent)}
form{width:min(100%,340px);background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:26px 24px 24px;box-shadow:0 1px 2px oklch(0.25 0.02 230/.06),0 8px 24px oklch(0.25 0.02 230/.08)}
.brand{display:flex;align-items:center;gap:10px;margin-bottom:20px}.mark{width:34px;height:34px;border-radius:9px;background:var(--rail);display:grid;place-items:center;color:var(--lamp)}
h1{margin:0;font-size:1.1rem;font-weight:650;letter-spacing:-.01em}
input{width:100%;min-height:42px;padding:8px 12px;font:inherit;color:var(--ink);background:var(--surface);border:1px solid var(--line);border-radius:8px}
input:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in oklch,var(--accent) 25%,transparent)}
button{margin-top:14px;width:100%;min-height:42px;font:inherit;font-weight:600;border:0;border-radius:8px;background:var(--accent);color:var(--accent-ink);cursor:pointer}
button:hover{background:color-mix(in oklch,var(--accent) 88%,black)}button:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.err{color:var(--bad);font-size:14px;margin-top:12px}::selection{background:var(--accent);color:var(--accent-ink)}
</style></head>
<body><form method="post" action="/login"><div class="brand"><span class="mark"><svg width="22" height="22" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M7 13.5a13 13 0 0 1 18 0"/><path d="M11 18a7.5 7.5 0 0 1 10 0"/><circle cx="16" cy="23.5" r="2.3" fill="currentColor" stroke="none"/></svg></span><h1>opencode voice</h1></div>
<input type="password" name="password" placeholder="__PLACEHOLDER__" aria-label="__PLACEHOLDER__" autocomplete="current-password" autofocus required>
<button type="submit">__SUBMIT__</button>__ERROR__</form></body></html>"""


def _session_sig(secret, exp):
    return hmac.new(secret.encode("utf-8"), str(exp).encode("ascii"), hashlib.sha256).hexdigest()


def _make_session(secret):
    exp = int(time.time()) + SESSION_TTL
    return f"{exp}.{_session_sig(secret, exp)}"


def _session_ok(value, secret):
    try:
        exp_s, sig = value.split(".", 1)
        exp = int(exp_s)
    except ValueError:
        return False
    return exp > time.time() and hmac.compare_digest(sig, _session_sig(secret, exp))


def _basic_ok(header, secret):
    if not header.startswith("Basic "):
        return False
    try:
        _, _, given = base64.b64decode(header[6:]).decode("utf-8").partition(":")
    except Exception:
        return False
    return hmac.compare_digest(given.encode("utf-8"), secret.encode("utf-8"))


def _login_html(error, status=200):
    html = (
        LOGIN_PAGE.replace("__ERROR__", f'<div class="err">{error}</div>' if error else "")
        .replace("__LANG__", ui_lang())
        .replace("__TITLE__", t("login.title"))
        .replace("__PLACEHOLDER__", t("login.password"))
        .replace("__SUBMIT__", t("login.submit"))
    )
    return web.Response(text=html, content_type="text/html", charset="utf-8", status=status)


@web.middleware
async def lang_mw(request, handler):
    ui = request.headers.get("X-UI-Lang", "")
    if ui not in ("ru", "en"):
        ui = "ru" if request.headers.get("Accept-Language", "").lower().startswith("ru") else None
    token = CTX.set(ui)
    try:
        return await handler(request)
    finally:
        CTX.reset(token)


@web.middleware
async def panel_auth(request, handler):
    secret = settings.get("web_password")
    if not secret or request.path in PUBLIC_PATHS:
        return await handler(request)
    if _basic_ok(request.headers.get("Authorization", ""), secret):
        return await handler(request)
    cookie = request.cookies.get(SESSION_COOKIE, "")
    if cookie and _session_ok(cookie, secret):
        return await handler(request)
    if request.method == "GET" and "text/html" in request.headers.get("Accept", ""):
        raise web.HTTPFound("/login")
    return web.json_response({"error": t("api.login_required")}, status=401)


async def login_page(request):
    if not settings.get("web_password"):
        raise web.HTTPFound("/")
    return _login_html("")


async def login_post(request):
    secret = settings.get("web_password")
    form = await request.post()
    given = str(form.get("password", ""))
    if not secret or not hmac.compare_digest(given.encode("utf-8"), secret.encode("utf-8")):
        return _login_html(t("api.bad_password"), status=401)
    resp = web.HTTPFound("/")
    resp.set_cookie(SESSION_COOKIE, _make_session(secret), max_age=SESSION_TTL, httponly=True, samesite="Strict", path="/")
    raise resp


async def logout(request):
    resp = web.HTTPFound("/login")
    resp.del_cookie(SESSION_COOKIE, path="/")
    raise resp


async def agent_create(request):
    import agentcalls

    try:
        body = await request.json()
        item = request.app["agent_enqueue"](body.get("kind", "ask"), body.get("text"), body.get("options"), body.get("project"))
    except ValueError as e:
        return web.json_response({"error": str(e)}, status=400)
    except Exception:
        return web.json_response({"error": t("api.bad_request")}, status=400)
    loop = asyncio.get_running_loop()
    try:
        wait = min(max(float(body.get("wait", 0) or 0), 0), 600)
    except (TypeError, ValueError):
        wait = 0
    end = loop.time() + wait
    while item["kind"] == "ask" and loop.time() < end:
        await asyncio.sleep(1)
        item = agentcalls.get(item["id"]) or item
        if item["status"] in ("answered", "expired"):
            break
    return web.json_response(agentcalls.get(item["id"]) or item)


async def agent_get(request):
    import agentcalls

    item = agentcalls.get(request.match_info["id"])
    if not item:
        return web.json_response({"error": t("api.not_found")}, status=404)
    return web.json_response(item)


async def agent_list(request):
    import agentcalls

    items = agentcalls.recent(30)
    for it in items:
        if it.get("project"):
            it["project"] = names.project_name(it["project"])
    return web.json_response({"items": items, "voicemail": agentcalls.voicemail_count()})


def make_app(on_voice_change=None, status_cb=None, test_call=None, ari_reconnect=None, agent_enqueue=None):
    app = web.Application(middlewares=[lang_mw, panel_auth])
    app["agent_enqueue"] = agent_enqueue
    if ari_reconnect:
        app["ari_reconnect"] = ari_reconnect
    if test_call:
        app["test_call"] = test_call
    if on_voice_change:
        app["on_voice_change"] = on_voice_change
    if status_cb:
        app["status_cb"] = status_cb
    app.add_routes(
        [
            web.get("/api/integration", get_integration),
            web.put("/api/integration", put_integration),
            web.post("/api/integration/test", test_integration),
            web.get("/api/settings", get_settings),
            web.put("/api/settings", put_settings),
            web.post("/api/test-call", post_test_call),
            web.post("/api/restart", post_restart),
            web.get("/api/agent-options", agent_options),
            web.put("/api/agent-settings", put_agent_settings),
            web.get("/login", login_page),
            web.post("/login", login_post),
            web.get("/logout", logout),
            web.get("/api/status", get_status),
            web.get("/api/history", get_history),
            web.get("/audio/{name}", get_audio),
            web.get("/api/pron", get_pron),
            web.put("/api/pron", put_pron),
            web.get("/api/voice", get_voice),
            web.put("/api/voice", put_voice),
            web.post("/api/preview", preview),
            web.get("/", index),
            web.get("/i18n-en.js", i18n_js),
            web.get("/api/projects", projects),
            web.get("/api/sessions", sessions),
            web.get("/api/bindings", get_bindings),
            web.get("/api/phonebook", phonebook),
            web.get("/api/phone-stats", phone_stats),
            web.get("/api/usage", get_usage),
            web.post("/api/agent/call", agent_create),
            web.get("/api/agent/call/{id}", agent_get),
            web.get("/api/agent/calls", agent_list),
            web.put("/api/bindings", put_binding),
            web.delete("/api/bindings/{code}", delete_binding),
        ]
    )
    return app
