import asyncio
import contextvars
import difflib
import hmac
import json
import os
import re
import sys
import time
import uuid

import aiohttp
import aiohttp.web

sys.stdout.reconfigure(encoding="utf-8")

if os.environ.get("LOG_TEE"):
    from config import LOG_FILE as _LOG_FILE

    class _Tee:
        def __init__(self, stream, path):
            self._stream = stream
            self._file = open(path, "a", encoding="utf-8", buffering=1)

        def write(self, s):
            self._stream.write(s)
            self._file.write(s)

        def flush(self):
            self._stream.flush()
            self._file.flush()

        def __getattr__(self, name):
            return getattr(self._stream, name)

    sys.stdout = _Tee(sys.stdout, _LOG_FILE)

import agentcalls
import agentcfg
import bindings
import gateway
import history
import mwi
import oc
import settings
import speech
import usage
import webui
import xmlsrv
from i18n import agent_hint, plural, tv, voice_lang
from config import AUDIO_DIR_WIN, AUDIO_DIR_WSL, DATA_DIR, PROJECT_ALIASES
from names import project_name

STATE = os.path.join(DATA_DIR, "state.json")
STARTED = time.time()
STATUS = {"ari": False}
playbacks = {}
queues = {}
recordings = {}
callctx = {}
perm_ctx = {}
form_ctx = {}
batch_ctx = {}
pending = {}
origin_ch = {}
origin_via = {}
CALL_ORIGIN = contextvars.ContextVar("call_origin", default=None)
screen_perms = {}
screen_forms = {}
screen_done = set()
jobs = {}
tts_lock = asyncio.Lock()
pc_lock = asyncio.Lock()
phone_lock = asyncio.Lock()
delivery_q = asyncio.Queue()
agent_q = asyncio.Queue()

STATIC_NAMES = (
    "ack", "ack_live", "working", "later", "empty", "failed", "noproj", "nocode",
    "listen", "okay", "nomsg", "novm", "unavail", "retry", "giveup",
)


def static_texts():
    return {n: tv("st." + n) for n in STATIC_NAMES}


def static_audio(name):
    """Имя файла статической фразы на языке голоса (английские хранятся с суффиксом _en)."""
    return name + "_en" if name in STATIC_NAMES and voice_lang() == "en" else name


class Hangup(Exception):
    pass


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(s):
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False)




def short(text, n=45):
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0]


class Ari:
    def __init__(self, http):
        self.http = http

    @property
    def auth(self):
        return aiohttp.BasicAuth(settings.get("ari_user"), settings.get("ari_pass"))

    @property
    def base(self):
        return settings.get("ari_url")

    async def post(self, path, _body=None, **params):
        async with self.http.post(f"{self.base}/ari{path}", params=params, json=_body, auth=self.auth) as r:
            data = await r.text()
            if r.status >= 300:
                raise RuntimeError(f"ARI {path} {r.status}: {data[:200]}")
            return json.loads(data) if data else {}

    async def delete(self, path, **params):
        async with self.http.delete(f"{self.base}/ari{path}", params=params, auth=self.auth) as r:
            await r.read()

    async def get_bytes(self, path):
        async with self.http.get(f"{self.base}/ari{path}", auth=self.auth) as r:
            if r.status >= 300:
                raise RuntimeError(f"ARI {path} {r.status}")
            return await r.read()

    async def start_play(self, cid, name):
        try:
            pb = await self.post(f"/channels/{cid}/play", media=f"sound:{AUDIO_DIR_WSL}/{static_audio(name)}")
        except RuntimeError as e:
            if " 404" in str(e):
                raise Hangup()  # абонент уже положил трубку
            raise
        fut = asyncio.get_running_loop().create_future()
        playbacks[pb["id"]] = fut
        return pb["id"], fut

    async def play(self, cid, name):
        pid, fut = await self.start_play(cid, name)
        try:
            await asyncio.wait_for(fut, 180)
        finally:
            playbacks.pop(pid, None)

    async def hangup(self, cid):
        try:
            await self.delete(f"/channels/{cid}")
        except Exception:
            pass


async def play_barge(ari, cid, name):
    """Проигрывает запись; любая нажатая цифра прерывает её. Возвращает нажатую цифру или None."""
    q = queues.get(cid)
    while q is not None and not q.empty():
        q.get_nowait()
    pid, fut = await ari.start_play(cid, name)
    getter = asyncio.ensure_future(q.get()) if q is not None else None
    waiting = {fut} | ({getter} if getter else set())
    try:
        await asyncio.wait(waiting, timeout=180, return_when=asyncio.FIRST_COMPLETED)
        if getter is not None and getter.done():
            digit = getter.result()
            if digit == "HANGUP":
                raise Hangup()
            try:
                await ari.delete(f"/playbacks/{pid}")
            except Exception:
                pass
            return digit
        return None
    finally:
        playbacks.pop(pid, None)
        if getter is not None and not getter.done():
            getter.cancel()


async def play_answer(ari, cid, name):
    """Проигрывает ответ: 1 повторяет, 5 озвучивает статус, любая другая цифра пропускает."""
    for _ in range(5):
        d = await play_barge(ari, cid, name)
        if d == "1":
            continue
        if d == "5":
            await handle_status(ari, cid)
        return d
    return None


async def say(ari, cid, text):
    async with tts_lock:
        name, _ = await speech.synth_cached(text)
    return name


async def ask(ari, cid, text, timeout=7):
    q = queues[cid]
    while not q.empty():
        q.get_nowait()
    name = await say(ari, cid, text)
    pid, fut = await ari.start_play(cid, name)
    getter = asyncio.ensure_future(q.get())
    try:
        await asyncio.wait({getter, fut}, return_when=asyncio.FIRST_COMPLETED)
        if not getter.done():
            try:
                await asyncio.wait_for(asyncio.shield(getter), timeout)
            except asyncio.TimeoutError:
                getter.cancel()
                return None
        else:
            try:
                await ari.delete(f"/playbacks/{pid}")
            except Exception:
                pass
        d = getter.result()
        if d == "HANGUP":
            raise Hangup()
        return d
    finally:
        playbacks.pop(pid, None)
        if not getter.done():
            getter.cancel()


async def choose(ari, cid, text, valid, tries=2):
    for _ in range(tries):
        d = await ask(ari, cid, text)
        if d in valid:
            return d
    return None


async def pick_project(ari, cid):
    projects = await oc.list_projects(9)
    if not projects:
        return None
    parts = [f"{i}. {project_name(p['canonical'])}" for i, p in enumerate(projects, 1)]
    d = await choose(ari, cid, tv("pick_project") + ". ".join(parts), {str(i) for i in range(1, len(projects) + 1)})
    return projects[int(d) - 1] if d else None


async def pick_session(ari, cid, directory):
    sessions = await oc.list_sessions(directory, 9)
    parts = [tv("new_session_opt")] + [f"{i}. {short(s.get('title'))}" for i, s in enumerate(sessions, 1)]
    valid = {str(i) for i in range(0, len(sessions) + 1)}
    d = await choose(ari, cid, tv("pick_session") + ". ".join(parts), valid)
    if d is None:
        return "ERR"
    return None if d == "0" else sessions[int(d) - 1]


async def record(ari, cid, silence=3, max_dur=90):
    name = "rec-" + uuid.uuid4().hex[:10]
    fut = asyncio.get_running_loop().create_future()
    recordings[name] = fut
    await ari.post(
        f"/channels/{cid}/record",
        name=name,
        format="wav",
        maxDurationSeconds=max_dur,
        maxSilenceSeconds=silence,
        ifExists="overwrite",
        beep="true",
        terminateOn="#",
    )
    try:
        await asyncio.wait_for(fut, max_dur + 40)
    finally:
        recordings.pop(name, None)
    data = await ari.get_bytes(f"/recordings/stored/{name}/file")
    try:
        await ari.delete(f"/recordings/stored/{name}")
    except Exception:
        pass
    path = os.path.join(AUDIO_DIR_WIN, name + ".wav")
    with open(path, "wb") as f:
        f.write(data)
    return path


async def static_phrases():
    for name, text in static_texts().items():
        file = static_audio(name)
        if not os.path.exists(os.path.join(AUDIO_DIR_WIN, file + ".wav")):
            await speech.synth(text, file)


async def refresh_voice():
    log("voice or dictionary changed, rebuilding static phrases")
    for name in STATIC_NAMES:
        for suffix in (".wav", ".hifi.wav", "_en.wav", "_en.hifi.wav"):
            try:
                os.remove(os.path.join(AUDIO_DIR_WIN, name + suffix))
            except OSError:
                pass
    try:
        await static_phrases()
        log("static phrases rebuilt")
    except Exception as e:
        log("rebuild failed:", repr(e))


def clean_for_speech(text, limit=None):
    limit = limit or settings.get("max_speech_chars")
    text = re.sub(r"```.*?```", tv("speech.code"), text, flags=re.S)
    text = re.sub(r"[`*_#>|]", "", text)
    text = re.sub(r"https?://\S+", tv("speech.link"), text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0] + "."
    return text


def default_origin(cfg=None):
    """Куда звонить, когда звонок не связан с запросом (звонки агента, проверочный): настройка «Куда звонит мост»."""
    cfg = cfg or settings.load()
    if cfg["call_via"] == "cell" and cfg["cell_number"]:
        return {"via": "cell", "number": cfg["cell_number"]}
    return {"via": "phone"}


def cell_origin(number):
    """Обратный звонок на тот номер, с которого позвонили (в записи из настроек, если это тот же номер)."""
    cn = settings.get("cell_number")
    if cn and gateway.normalize(cn) == gateway.normalize(number):
        return {"via": "cell", "number": cn}
    return {"via": "cell", "number": re.sub(r"[^0-9+]", "", str(number))}


async def originate_and_wait(ari, kind, key, attempts=4, answer_timeout=75, call_timeout=900, origin=None):
    # на телефоне одна линия: исходящие вызовы идут по одному, а не сталкиваются
    origin = origin or default_origin()
    if origin.get("via") == "cell" and not origin.get("number"):
        origin = {"via": "phone"}
    origin_via[key] = origin
    try:
        async with phone_lock:
            return await _originate_and_wait(ari, kind, key, attempts, answer_timeout, call_timeout, origin)
    finally:
        origin_via.pop(key, None)


CALLER_CODE = {"result": "210", "agentq": "500"}
RING_BY_KIND = {"result": 1, "agentq": 2, "perm": 3, "form": 3}


def caller_for(kind):
    """Номер в caller ID зависит от типа звонка: перезвонив из списка пропущенных, попадаешь в нужное меню."""
    base = settings.get("caller_id") or ""
    code = CALLER_CODE.get(kind)
    if not code:
        return base
    m = re.match(r"^(.*?)<[^>]*>\s*$", base)
    name = (m.group(1) if m else base).strip()
    return f"{name} <{code}>" if name else f"<{code}>"


async def _originate_and_wait(ari, kind, key, attempts, answer_timeout, call_timeout, origin):
    for _ in range(attempts):
        ev = {"started": asyncio.Event(), "done": asyncio.Event(), "failed": asyncio.Event()}
        pending[key] = ev
        variables = {}
        cfg = settings.load()
        if origin["via"] == "cell":
            variables["PJSIP_HEADER(add,X-VSA-Dial)"] = origin["number"]
            endpoint = gateway.endpoint_for(cfg["cell_trunk"])
        else:
            endpoint = cfg["phone_endpoint"]
            if cfg["auto_answer"]:
                variables["PJSIP_HEADER(add,Call-Info)"] = f"<sip:{cfg['pc_ip']}>;answer-after=0"
            if cfg["ring_by_type"]:
                variables["PJSIP_HEADER(add,Alert-Info)"] = cfg["ring_alert_template"].replace("{n}", str(RING_BY_KIND.get(kind, 1)))
        try:
            ch = await ari.post(
                "/channels",
                {"variables": variables} if variables else None,
                endpoint=endpoint,
                app=settings.get("ari_app"),
                appArgs=f"{kind},{key}",
                callerId=caller_for(kind),
                timeout=45,
            )
            if isinstance(ch, dict) and ch.get("id"):
                origin_ch[ch["id"]] = key
            log("call originated:", kind, key)
        except Exception as e:
            log("originate failed:", e)
            pending.pop(key, None)
            await asyncio.sleep(30)
            continue
        started = asyncio.ensure_future(ev["started"].wait())
        failed = asyncio.ensure_future(ev["failed"].wait())
        try:
            await asyncio.wait({started, failed}, timeout=answer_timeout, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for f in (started, failed):
                if not f.done():
                    f.cancel()
        if ev["failed"].is_set() and not ev["started"].is_set():
            cause = ev.get("cause") or (None, "")
            if cause[0] in (17, 21):
                log("phone refused the call:", kind, key, "cause", cause[0], cause[1])
                STATUS["phone_refused"] = {"ts": int(time.time()), "cause": cause[0], "text": cause[1]}
            else:
                log("no answer:", kind, key, "(cause", cause[0], str(cause[1]) + ")")
            pending.pop(key, None)
            await asyncio.sleep(30)
            continue
        if not ev["started"].is_set():
            log("no answer:", kind, key)
            pending.pop(key, None)
            await asyncio.sleep(30)
            continue
        try:
            await asyncio.wait_for(ev["done"].wait(), call_timeout)
        except asyncio.TimeoutError:
            pass
        pending.pop(key, None)
        return True
    return False


def _play_file(path):
    import winsound

    winsound.PlaySound(path, winsound.SND_FILENAME)


async def play_pc(name):
    hifi = os.path.join(AUDIO_DIR_WIN, name + ".hifi.wav")
    path = hifi if os.path.exists(hifi) else os.path.join(AUDIO_DIR_WIN, name + ".wav")
    log("playing on PC:", os.path.basename(path))
    async with pc_lock:
        await asyncio.to_thread(_play_file, path)


async def delivery_worker(ari):
    while True:
        item = await delivery_q.get()
        name = item["name"]
        try:
            mode = settings.output()
            if mode in ("pc", "both"):
                await play_pc(name)
                await mark_heard(audio=name)
            if mode in ("phone", "both"):
                e = history.find_audio(name)
                if settings.get("dnd"):
                    log("do not disturb: result stays in history:", name)
                    asyncio.create_task(push_ntfy("Answer ready", ((e or {}).get("answer") or "")[:200]))
                    asyncio.create_task(push_answer(name))
                    continue
                ok = await originate_and_wait(ari, "result", name, origin=item.get("origin"))
                if not ok:
                    log("result not delivered by phone:", name)
                    asyncio.create_task(push_ntfy("Missed answer", ((e or {}).get("answer") or "")[:200]))
                    asyncio.create_task(push_answer(name))
        except Exception as e:
            log("delivery error:", repr(e))


async def push_ntfy(title, text):
    url = settings.get("ntfy_url")
    if not url:
        return
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s:
            await s.post(url, data=text.encode("utf-8"), headers={"Title": title.encode("utf-8").decode("latin-1", "ignore") or "opencode"})
    except Exception as e:
        log("ntfy failed:", repr(e))


async def agent_worker(ari):
    while True:
        iid = await agent_q.get()
        try:
            item = agentcalls.get(iid)
            if not item or item["status"] != "queued":
                continue
            if settings.get("dnd"):
                agentcalls.update(iid, status="voicemail")
                log("do not disturb: agent call saved to voicemail:", iid)
                asyncio.create_task(push_ntfy("Agent", item["text"][:200]))
                asyncio.create_task(push_screen("/xml/inbox"))
                continue
            agentcalls.update(iid, status="calling")
            ok = await originate_and_wait(ari, "agentq", iid, attempts=2, answer_timeout=45)
            cur = agentcalls.get(iid)
            if cur and cur["status"] in agentcalls.ACTIVE:
                agentcalls.update(iid, status="voicemail")
                log("agent call not delivered, saved to voicemail:", iid, ok)
                asyncio.create_task(push_ntfy("Agent", item["text"][:200]))
                asyncio.create_task(push_screen("/xml/inbox"))
        except Exception as e:
            log("agent worker error:", repr(e))
        finally:
            await refresh_mwi(force=True)


def enqueue_agent_call(kind, text, options=None, project=None):
    item = agentcalls.create(kind, text, options, project)
    agent_q.put_nowait(item["id"])
    return item


def permission_text(pname, title, p):
    res = clean_for_speech("; ".join(p.get("resources", [])[:2]), 200)
    return (
        tv("perm.text", project=pname, title=title, action=p.get("action", ""), res=res)
    )


def live_active(live):
    return bool(live) and not live["abandoned"]


async def inline_ask(live, factory):
    """Просит ожидающий на линии звонок задать вопрос в этом же разговоре. False, если вопрос не удалось задать."""
    done = asyncio.get_running_loop().create_future()
    live["reqs"].put_nowait((factory, done))
    return await done


async def tree_items(sid, getter):
    """Разрешения или формы со всей ветки сессии. Каждому элементу добавляются _sid (кто спрашивает) и _sub (имя сабагента)."""
    out = []
    for node in await oc.session_tree(sid):
        try:
            items = await getter(node["id"])
        except Exception as e:
            log("tree poll failed:", node["id"], repr(e))
            continue
        for it in items:
            it["_sid"] = node["id"]
            it["_sub"] = node["title"] if node["child"] else ""
            out.append(it)
    return out


def with_sub(title, sub):
    return f"{title}, {tv('sub.label', name=short(sub, 40))}" if sub else title


async def permission_watcher(ari, sid, pname, title, stop, jid, live=None, skip=frozenset(), origin=None):
    tries = {}
    while not stop.is_set():
        perms = await tree_items(sid, oc.list_permissions)
        sync_screen_perms(sid, perms, pname, skip)
        for p in perms:
            rid = p["id"]
            if rid in skip:
                continue
            if tries.get(rid, 0) >= 3:
                continue
            tries[rid] = tries.get(rid, 0) + 1
            perm_ctx[rid] = {"text": permission_text(pname, with_sub(title, p["_sub"]), p), "sid": p["_sid"], "replied": False}
            jobs[jid]["state"] = tv("state.perm")
            log("permission asked:", p.get("action"), p.get("resources"), ("subagent " + p["_sub"]) if p["_sub"] else "")
            asked = live_active(live) and await inline_ask(live, lambda rid=rid: handle_permission(ari, live["cid"], rid))
            if not asked:
                if not await originate_and_wait(ari, "perm", rid, attempts=1, origin=origin):
                    asyncio.create_task(push_screen("/xml/inbox"))
            perm_ctx.pop(rid, None)
            jobs[jid]["state"] = tv("state.working")
        forms = await tree_items(sid, oc.list_forms)
        sync_screen_forms(sid, forms, skip)
        batch = []
        for f in forms:
            if f["id"] in skip:
                continue
            k = "f:" + f["id"]
            if tries.get(k, 0) >= 3:
                try:
                    await oc.cancel_form(f["_sid"], f["id"])
                    log("form cancelled after 3 unanswered calls:", f.get("title"))
                except Exception as e:
                    log("form cancel failed:", repr(e))
                continue
            tries[k] = tries.get(k, 0) + 1
            batch.append(f)
        if batch:
            key = "fm" + uuid.uuid4().hex[:8]
            for f in batch:
                form_ctx[f["id"]] = {"sid": f["_sid"], "form": f}
            batch_ctx[key] = [f["id"] for f in batch]
            jobs[jid]["state"] = tv("state.forms")
            log("form asked:", len(batch), [f.get("title") for f in batch])
            asked = live_active(live) and await inline_ask(live, lambda key=key: handle_form(ari, live["cid"], key))
            if not asked:
                if not await originate_and_wait(ari, "form", key, attempts=1, origin=origin):
                    asyncio.create_task(push_screen("/xml/inbox"))
            batch_ctx.pop(key, None)
            for f in batch:
                form_ctx.pop(f["id"], None)
            jobs[jid]["state"] = tv("state.working")
        try:
            await asyncio.wait_for(stop.wait(), 3)
        except asyncio.TimeoutError:
            pass


async def leftover_ids(sid):
    """Разрешения и формы, уже висящие в сессии до запуска задачи: они не относятся к этому запросу."""
    perms = await tree_items(sid, oc.list_permissions)
    forms = await tree_items(sid, oc.list_forms)
    return frozenset(x["id"] for x in perms + forms)


async def pending_for_job(sid, skip):
    perms = [p for p in await tree_items(sid, oc.list_permissions) if p["id"] not in skip]
    forms = [f for f in await tree_items(sid, oc.list_forms) if f["id"] not in skip]
    return perms or forms


async def stop_job(job):
    job["cancelled"] = True
    try:
        await oc.interrupt_tree(job["sid"])
        log("job interrupted by caller:", job["project"], job["session"])
        return True
    except Exception as e:
        job.pop("cancelled", None)
        log("interrupt failed:", repr(e))
        return False


async def handle_cancel(ari, cid):
    running = [j for j in jobs.values() if j.get("sid") and not j.get("cancelled")]
    if not running:
        await ari.play(cid, await say(ari, cid, tv("cancel.none")))
        return
    job = running[0]
    if len(running) > 1:
        listing = " ".join(f"{i}. {j['project']}, {j['session']}." for i, j in enumerate(running, 1))
        d = await choose(ari, cid, tv("cancel.pick") + listing, {str(i) for i in range(1, len(running) + 1)})
        if d is None:
            await ari.play(cid, await say(ari, cid, tv("cancel.kept")))
            return
        job = running[int(d) - 1]
    d = await choose(ari, cid, tv("cancel.confirm", project=job["project"], session=job["session"]), {"1", "2"})
    if d != "1":
        await ari.play(cid, await say(ari, cid, tv("cancel.kept")))
        return
    msg = tv("cancel.done") if await stop_job(job) else tv("cancel.fail")
    await ari.play(cid, await say(ari, cid, msg))


async def run_job(ari, project, session, text, cfg=None, live=None):
    jid = uuid.uuid4().hex[:8]
    origin = CALL_ORIGIN.get()
    pname = project_name(project["canonical"])
    title = short(session["title"]) if session else tv("job.voice_title", text=short(text, 35))
    jobs[jid] = {"project": pname, "session": title, "prompt": short(text, 80), "state": tv("state.sending"), "since": time.time()}
    answer, ok, sid, used = "", True, None, None
    stop = asyncio.Event()
    watcher = None
    try:
        sid = session["id"] if session else await oc.create_session(title, project["canonical"])
        jobs[jid]["sid"] = sid
        save_state({"project": project, "session": {"id": sid, "title": title}})
        eff = agentcfg.effective(cfg)
        if any(eff.values()):
            try:
                await oc.apply_settings(sid, eff)
                log("session settings:", eff)
            except Exception as e:
                log("apply settings failed (continuing with session defaults):", repr(e))
        log("prompt ->", pname, sid, repr(text))
        skip = await leftover_ids(sid)
        usage_before = await oc.safe_usage(sid)
        await oc.send_prompt(sid, agent_hint() + text)
        jobs[jid]["state"] = tv("state.working")
        watcher = asyncio.create_task(permission_watcher(ari, sid, pname, title, stop, jid, live, skip, origin))
        done = True
        while True:
            done = await oc.wait_idle(sid)
            if not done or not await pending_for_job(sid, skip):
                break
            await asyncio.sleep(3)
        if jobs[jid].get("cancelled"):
            log("job stopped by caller:", pname, sid)
            return
        used = usage.delta(usage_before, await oc.safe_usage(sid))
        answer = await oc.last_assistant_text(sid) if done else tv("job.timeout")
        log("answer:", repr(answer[:200]))
        jobs[jid]["state"] = tv("state.speaking")
        speech_text = tv("job.speech", project=pname, title=title) + (clean_for_speech(answer) or tv("job.no_text"))
        async with tts_lock:
            name, hit = await speech.synth_cached(speech_text)
        if hit:
            log("tts cache hit:", name)
        callctx[name] = (project, {"id": sid, "title": title}, cfg)
    except Exception as e:
        log("job failed:", repr(e))
        ok, name = False, ("unavail" if isinstance(e, oc.OpencodeUnavailable) else "failed")
    finally:
        stop.set()
        if watcher:
            await asyncio.gather(watcher, return_exceptions=True)
        clear_screen(sid)
        jobs.pop(jid, None)
    history.add(
        {
            "project": pname,
            "dir": project["canonical"],
            "session": title,
            "sid": sid,
            "prompt": text,
            "answer": answer,
            "audio": name,
            "ok": ok,
            "usage": used,
        }
    )
    if live and not live["abandoned"] and not live["fut"].done():
        live["fut"].set_result(name)
    else:
        await delivery_q.put({"name": name, "origin": origin})
    await refresh_mwi()


async def refresh_mwi(force=False):
    try:
        res = await mwi.update(history.unheard_count() + agentcalls.voicemail_count(), force=force)
        if res and res[0] != 0:
            log("MWI update failed:", res[1][:120])
    except Exception as e:
        log("MWI error:", repr(e))


async def mark_heard(audio=None, entry_id=None):
    if history.mark_heard(audio=audio, entry_id=entry_id):
        await refresh_mwi()


async def push_screen(path, priority=1):
    if not settings.get("screen_push"):
        return
    try:
        status, body = await xmlsrv.push(path, priority)
        log("screen push:", status, path)
    except Exception as ex:
        log("screen push failed:", repr(ex))


def sync_screen_perms(sid, perms, pname, skip):
    live = {p["id"] for p in perms if p["id"] not in skip}
    for rid in [r for r, c in screen_perms.items() if c["root"] == sid and r not in live]:
        screen_perms.pop(rid, None)
    for p in perms:
        if p["id"] in skip:
            continue
        res = clean_for_speech("; ".join(p.get("resources", [])[:1]), 40)
        who = f"{pname} ({short(p['_sub'], 20)})" if p.get("_sub") else pname
        screen_perms.setdefault(p["id"], {"sid": p.get("_sid", sid), "root": sid, "title": f"{who}: {p.get('action', '')} {res}".strip()})


def sync_screen_forms(sid, forms, skip):
    live = {f["id"] for f in forms if f["id"] not in skip}
    for fid in [x for x, c in screen_forms.items() if c["root"] == sid and x not in live]:
        screen_forms.pop(fid, None)
    for f in forms:
        if f["id"] not in skip:
            screen_forms.setdefault(f["id"], {"sid": f.get("_sid", sid), "root": sid, "form": f})


def clear_screen(sid):
    for reg in (screen_perms, screen_forms):
        for k in [k for k, c in reg.items() if c["root"] == sid]:
            reg.pop(k, None)


def screen_form_capable(form):
    fields = [x for x in form.get("fields", []) if not x.get("hidden")]
    if not fields:
        return False
    for x in fields:
        if x.get("type") == "boolean" or (x.get("type") == "string" and x.get("options")):
            continue
        return False
    return True


def screen_tasks():
    return [
        {
            "type": "task",
            "id": jid,
            "title": f"{j['project']}: {j['session']}",
            "options": [(tv("scr.stop"), "stop"), (tv("scr.keep"), "keep")],
        }
        for jid, j in jobs.items()
        if j.get("sid") and not j.get("cancelled")
    ]


def screen_inbox():
    """Что ждёт ответа: разрешения, вопросы агента с вариантами и простые формы."""
    items = []
    for rid, c in screen_perms.items():
        if rid in screen_done:
            continue
        items.append(
            {
                "type": "perm",
                "id": rid,
                "title": tv("scr.perm_title", text=c["title"]),
                "options": [(tv("scr.allow_once"), "once"), (tv("scr.reject"), "reject"), (tv("scr.always"), "always")],
            }
        )
    for it in agentcalls.recent(30):
        if it["kind"] == "ask" and it["options"] and it["status"] in ("queued", "calling", "asked", "voicemail"):
            items.append({"type": "ask", "id": it["id"], "title": tv("scr.q_title", text=it["text"]), "options": [(o, o) for o in it["options"]]})
    for fid, c in screen_forms.items():
        if fid not in screen_done and screen_form_capable(c["form"]):
            items.append({"type": "formstep", "id": fid, "title": tv("scr.form_title", text=c["form"].get("title") or "")})
    return items


def screen_find(kind, ident):
    pool = screen_tasks() if kind == "task" else screen_inbox()
    return next((i for i in pool if i["type"] == kind and i["id"] == ident), None)


def screen_form_step(fid, answers, skipped):
    c = screen_forms.get(fid)
    if not c or fid in screen_done:
        return {"gone": True}
    fields = [x for x in c["form"].get("fields", []) if not x.get("hidden")]
    for n, x in enumerate(fields, 1):
        k = x["key"]
        if not _visible(x, answers) or k in answers or k in skipped:
            continue
        if x.get("type") == "boolean":
            opts = [(tv("form.yes").capitalize(), True), (tv("form.no").capitalize(), False)]
        else:
            opts = [(str(o.get("label", o.get("value"))), o["value"]) for o in x.get("options") or []]
        return {"field": {"key": k, "title": x.get("title") or k, "options": opts, "required": bool(x.get("required")) and x.get("default") is None}, "n": n, "total": len(fields)}
    return {"done": True}


async def screen_act(action, ident, value):
    """Ответ с экрана телефона. Возвращает текст для экрана."""
    try:
        if action == "perm":
            c = screen_perms.get(ident)
            if not c or ident in screen_done:
                return tv("scr.gone")
            await oc.reply_permission(c["sid"], ident, value)
            screen_done.add(ident)
            log("permission reply (screen):", value)
            return tv("scr.sent")
        if action == "ask":
            item = agentcalls.get(ident)
            if not item or item["status"] not in ("queued", "calling", "asked", "voicemail"):
                return tv("scr.gone")
            agentcalls.update(ident, status="answered", answer=str(value), answered_ts=time.time())
            await refresh_mwi(force=True)
            log("agent question answered (screen):", ident, repr(value))
            return tv("scr.sent")
        if action == "form":
            c = screen_forms.get(ident)
            if not c or ident in screen_done:
                return tv("scr.gone")
            answers = dict(value)
            for x in c["form"].get("fields", []):
                if x["key"] not in answers and x.get("default") is not None:
                    answers[x["key"]] = x["default"]
            await oc.reply_form(c["sid"], ident, answers)
            screen_done.add(ident)
            log("form reply (screen):", c["form"].get("title"), answers)
            return tv("scr.sent")
        if action == "task":
            if value != "stop":
                return tv("cancel.kept")
            job = jobs.get(ident)
            if not job or not job.get("sid") or job.get("cancelled"):
                return tv("scr.gone")
            return tv("cancel.done") if await stop_job(job) else tv("cancel.fail")
    except Exception as e:
        log("screen action failed:", repr(e))
    return tv("scr.failed")


async def push_answer(name):
    if not settings.get("screen_push"):
        return
    e = history.find_audio(name)
    if not e:
        return
    try:
        status, body = await xmlsrv.push(f"/xml/answer?id={e['id']}")
        log("screen push:", status, re.sub(r"\s+", " ", body)[:100])
    except Exception as ex:
        log("screen push failed:", repr(ex))


async def handle_replay(ari, cid):
    had_mail = await handle_voicemail(ari, cid)
    items = history.unheard(5)
    if not items and not had_mail:
        last = history.latest()
        items = [last] if last else []
    if not items:
        if not had_mail:
            await ari.play(cid, "nomsg")
        return
    played = None
    for e in items:
        name = e.get("audio")
        if not name or not os.path.exists(os.path.join(AUDIO_DIR_WIN, name + ".wav")):
            await mark_heard(entry_id=e["id"])
            continue
        await play_answer(ari, cid, name)
        await mark_heard(entry_id=e["id"])
        played = e
    if played and played.get("sid"):
        key = played["audio"]
        callctx[key] = ({"canonical": played["dir"]}, {"id": played["sid"], "title": played["session"]}, None)
        await follow_up(ari, cid, key)


async def stay_on_line(ari, cid, project, session, text, cfg=None):
    """Запускает задачу и ждёт результат на этой же линии; если долго, кладёт трубку и перезванивает."""
    limit = settings.get("stay_on_line_sec")
    if limit <= 0 or settings.output() != "phone":
        await ari.play(cid, "ack")
        asyncio.create_task(run_job(ari, project, session, text, cfg))
        return
    loop = asyncio.get_running_loop()
    live = {"cid": cid, "fut": loop.create_future(), "abandoned": False, "reqs": asyncio.Queue()}
    asyncio.create_task(run_job(ari, project, session, text, cfg, live))
    await ari.play(cid, "ack_live")
    q = queues[cid]
    deadline = loop.time() + limit
    interval = settings.get("working_interval")
    next_tick = loop.time() + max(3, interval - 2)
    played = False
    try:
        while True:
            now = loop.time()
            if live["fut"].done():
                break
            if now >= deadline:
                break
            if now >= next_tick:
                await ari.play(cid, "working")
                next_tick = loop.time() + interval
                continue
            gq = asyncio.ensure_future(q.get())
            gr = asyncio.ensure_future(live["reqs"].get())
            try:
                await asyncio.wait({live["fut"], gq, gr}, timeout=min(1.0, deadline - now, next_tick - now), return_when=asyncio.FIRST_COMPLETED)
            finally:
                for g in (gq, gr):
                    if not g.done():
                        g.cancel()
            if gq.done() and not gq.cancelled():
                d = gq.result()
                if d == "HANGUP":
                    raise Hangup()
                if d == "#":
                    deadline = 0
            if gr.done() and not gr.cancelled():
                factory, done = gr.result()
                t0 = loop.time()
                try:
                    await factory()
                    done.set_result(True)
                except Hangup:
                    done.set_result(False)
                    raise
                except Exception as e:
                    log("inline question failed:", repr(e))
                    done.set_result(False)
                shift = loop.time() - t0
                deadline += shift
                next_tick = loop.time() + interval
        if live["fut"].done():
            name = live["fut"].result()
            played = True
            asyncio.create_task(push_answer(name))
            await play_answer(ari, cid, name)
            await mark_heard(audio=name)
            await follow_up(ari, cid, name)
            return
        log("job is long, hanging up and calling back later")
        await ari.play(cid, "later")
    finally:
        live["abandoned"] = True
        while not live["reqs"].empty():
            _, done = live["reqs"].get_nowait()
            if not done.done():
                done.set_result(False)
        if not played and live["fut"].done() and not live["fut"].cancelled():
            await delivery_q.put({"name": live["fut"].result(), "origin": CALL_ORIGIN.get()})


async def talk(ari, cid, project, session, cfg=None):
    title = short(session["title"]) if session else tv("new_session")
    d = await ask(
        ari, cid,
        tv("talk.intro", project=project_name(project["canonical"]), title=title),
        timeout=1.2,
    )
    long = d == "*"
    tries = settings.get("hear_tries")
    fails = redo = 0
    while True:
        base = 10 if long else 3
        wav = await record(ari, cid, silence=base + (2 if fails else 0), max_dur=300 if long else 90)
        text = await speech.transcribe(wav)
        log("heard:", repr(text), f"(not heard: {fails}/{tries})")
        if len(text.strip()) < 2:
            fails += 1
            if fails >= tries:
                log("giving up after", fails, "failed attempts")
                await ari.play(cid, "giveup")
                return
            await ari.play(cid, "retry")
            continue
        if not long:
            break
        c = await choose(ari, cid, tv("talk.confirm", text=short(text, 400)), {"1", "2"})
        if c == "1":
            break
        if c is None:
            await ari.play(cid, "empty")
            return
        redo += 1
        if redo >= 3:
            return
    await stay_on_line(ari, cid, project, session, text, cfg)


async def talk_bound(ari, cid, code):
    b = bindings.load().get(code)
    if not b:
        return False
    project = {"canonical": b["dir"]}
    session = {"id": b["session_id"], "title": b["title"]} if b.get("session_id") else None
    log("bound code", code, "->", b["name"], b["title"])
    await talk(ari, cid, project, session, {k: b.get(k, "") for k in agentcfg.KEYS})
    return True


async def collect_code(ari, cid):
    d = await ask(ari, cid, tv("ask_code"), timeout=2)
    if d is None or not d.isdigit():
        return None
    code = d
    q = queues[cid]
    while len(code) < 3:
        try:
            nxt = await asyncio.wait_for(q.get(), 2)
        except asyncio.TimeoutError:
            break
        if nxt == "HANGUP":
            raise Hangup()
        if nxt.isdigit():
            code += nxt
    return code


async def handle_call(ari, cid):
    if bindings.load():
        code = await collect_code(ari, cid)
        if code:
            if await talk_bound(ari, cid, code):
                return
            await ari.play(cid, "nocode")
    last = load_state()
    project = session = None
    if last.get("project") and last.get("session"):
        lp, ls = last["project"], last["session"]
        d = await choose(
            ari, cid,
            tv("continue_prompt", project=project_name(lp["canonical"]), title=ls["title"]),
            {"1", "2", "3"},
        )
        if d == "1":
            project, session = lp, ls
        elif d == "3":
            project, session = lp, None
        elif d is None:
            await ari.play(cid, "empty")
            return
    if project is None:
        project = await pick_project(ari, cid)
        if project is None:
            await ari.play(cid, "empty")
            return
        session = await pick_session(ari, cid, project["canonical"])
        if session == "ERR":
            await ari.play(cid, "empty")
            return
    await talk(ari, cid, project, session)


def dismissed(plain):
    return plain in tv("dismiss").split("|")


async def follow_up(ari, cid, name):
    ctx = callctx.pop(name, None)
    if not ctx:
        return
    project, session, cfg = ctx
    await ari.play(cid, "listen")
    wav = await record(ari, cid, silence=4)
    text = await speech.transcribe(wav)
    log("follow-up heard:", repr(text))
    plain = re.sub(r"[^\w\s]", "", text.lower()).strip()
    if not plain or dismissed(plain):
        return
    await stay_on_line(ari, cid, project, session, text, cfg)


async def handle_permission(ari, cid, rid):
    ctx = perm_ctx.get(rid)
    if not ctx or rid in screen_done:
        return
    d = await choose(ari, cid, ctx["text"], {"1", "2", "3"})
    if d is None or rid in screen_done:
        return
    decision = {"1": "once", "2": "reject", "3": "always"}[d]
    await oc.reply_permission(ctx["sid"], rid, decision)
    ctx["replied"] = True
    log("permission reply:", decision)
    await ari.play(cid, "okay")


def _visible(field, answers):
    for c in field.get("when") or []:
        cur = answers.get(c.get("key"))
        if c.get("op", "eq") == "eq":
            if cur != c.get("value"):
                return False
        elif cur == c.get("value"):
            return False
    return True


async def _collect_multi(cid, first, opts):
    digits = "" if first == "#" else first
    q = queues[cid]
    while first != "#":
        try:
            nxt = await asyncio.wait_for(q.get(), 6)
        except asyncio.TimeoutError:
            break
        if nxt == "HANGUP":
            raise Hangup()
        if nxt == "#":
            break
        digits += nxt
    chosen = []
    for ch in digits:
        if ch.isdigit() and 1 <= int(ch) <= len(opts):
            v = opts[int(ch) - 1]["value"]
            if v not in chosen:
                chosen.append(v)
    return chosen or None


def _norm(text):
    return re.sub(r"[^\w\s]", " ", (text or "").lower().replace("ё", "е")).strip()


def _match_voice(text, opts, multi):
    """Сопоставляет распознанную речь с вариантами: целое слово либо общий корень из 5 букв."""
    words = _norm(text).split()
    chosen = []
    for o in opts:
        label = _norm(str(o.get("label", o.get("value"))))
        parts = label.split()
        hit = label and (label in " ".join(words) or any(w[:5] == p[:5] for w in words for p in parts if len(p) >= 3))
        if hit and o["value"] not in chosen:
            chosen.append(o["value"])
            if not multi:
                break
    return chosen or None


async def _ask_field(ari, cid, field, qn, total):
    title = field.get("title") or field.get("key") or tv("form.question")
    prefix = tv("form.qn", n=qn, total=total) if total > 1 else ""
    kind = field.get("type")
    opts = field.get("options") or []
    if kind == "boolean":
        opts = [{"value": True, "label": tv("form.yes")}, {"value": False, "label": tv("form.no")}]
    if opts:
        multi = kind == "multiselect"
        listing = " ".join(f"{i}. {o.get('label', o.get('value'))}." for i, o in enumerate(opts, 1))
        hint = tv("form.hint_multi") if multi else tv("form.hint_single")
        base = f"{prefix}{title}. {listing}{hint}"
        text = base
        for _ in range(2):
            d = await ask(ari, cid, text, timeout=8)
            if d is not None:
                if multi:
                    return await _collect_multi(cid, d, opts)
                if d.isdigit() and 1 <= int(d) <= len(opts):
                    return opts[int(d) - 1]["value"]
                text = tv("form.bad_number") + base
                continue
            await ari.play(cid, await say(ari, cid, tv("form.say_option")))
            wav = await record(ari, cid, silence=2, max_dur=15)
            heard = await speech.transcribe(wav)
            log("form option heard:", repr(heard))
            value = _match_voice(heard, opts, multi)
            if value:
                return value if multi else value[0]
            if field.get("custom") and (heard or "").strip():
                own = heard.strip()
                log("form custom answer:", repr(own))
                return [own] if multi else own
            text = tv("form.not_understood") + base
        return None
    if kind in ("number", "integer"):
        for _ in range(2):
            await ari.play(cid, await say(ari, cid, tv("form.say_number", prefix=prefix, title=title)))
            wav = await record(ari, cid, silence=3, max_dur=30)
            text = await speech.transcribe(wav)
            log("form number heard:", repr(text))
            m = re.search(r"-?\d+(?:[.,]\d+)?", text or "")
            if m:
                value = float(m.group().replace(",", "."))
                return int(value) if kind == "integer" else value
            await ari.play(cid, await say(ari, cid, tv("form.no_number")))
        return None
    await ari.play(cid, await say(ari, cid, tv("form.speak", prefix=prefix, title=title)))
    wav = await record(ari, cid, silence=3, max_dur=60)
    text = (await speech.transcribe(wav) or "").strip()
    log("form text heard:", repr(text))
    return text or None


async def handle_form(ari, cid, key):
    fids = batch_ctx.get(key, [])
    forms = [form_ctx[f]["form"] for f in fids if f in form_ctx and f not in screen_done]
    if not forms:
        return
    n = len(forms)
    intro = tv("form.intro_many", n=n) if n > 1 else tv("form.intro_one")
    await ari.play(cid, await say(ari, cid, intro))
    for idx, form in enumerate(forms, 1):
        ctx = form_ctx[form["id"]]
        answers = {}
        fields = [f for f in form.get("fields", []) if not f.get("hidden")]
        skipped = False
        for qn, field in enumerate(fields, 1):
            if not _visible(field, answers):
                continue
            value = await _ask_field(ari, cid, field, qn, len(fields))
            if value is None:
                if field.get("default") is not None:
                    value = field["default"]
                elif field.get("required"):
                    skipped = True
                    break
                else:
                    continue
            answers[field["key"]] = value
        if form["id"] in screen_done:
            continue
        if skipped:
            try:
                await oc.cancel_form(ctx["sid"], form["id"])
            except Exception as e:
                log("form cancel failed:", repr(e))
            await ari.play(cid, await say(ari, cid, tv("form.skipped")))
            continue
        try:
            await oc.reply_form(ctx["sid"], form["id"], answers)
            log("form reply:", form.get("title"), answers)
        except Exception as e:
            log("form reply failed:", repr(e))
            await ari.play(cid, await say(ari, cid, tv("form.fail")))
            continue
        last = idx == n
        await ari.play(cid, await say(ari, cid, tv("form.sent") if last else tv("form.noted")))


async def _ask_agent_question(ari, cid, item):
    """Задаёт вопрос агента: варианты цифрой или голосом, либо свободный ответ голосом. Возвращает текст ответа или None."""
    label = tv("agent.label_project", project=project_name(item["project"])) if item.get("project") else tv("agent.label")
    text = clean_for_speech(item["text"], 600) or tv("agent.no_text")
    if item["options"]:
        field = {
            "key": "answer",
            "title": label + text,
            "type": "string",
            "custom": True,
            "options": [{"value": o, "label": o} for o in item["options"]],
        }
        value = await _ask_field(ari, cid, field, 1, 1)
    else:
        await ari.play(cid, await say(ari, cid, label + text + tv("agent.answer_voice")))
        value = None
        for _ in range(2):
            wav = await record(ari, cid, silence=3, max_dur=60)
            heard = (await speech.transcribe(wav) or "").strip()
            log("agent answer heard:", repr(heard))
            if len(heard) >= 2:
                value = heard
                break
            await ari.play(cid, "retry")
    if isinstance(value, list):
        value = ", ".join(str(v) for v in value)
    return None if value is None else str(value)


async def handle_agent_call(ari, cid, iid):
    item = agentcalls.get(iid)
    if not item:
        return
    if item["kind"] == "notify":
        name = await say(ari, cid, tv("agent.notify") + (clean_for_speech(item["text"], 600) or ""))
        await play_barge(ari, cid, name)
        agentcalls.update(iid, status="delivered")
        return
    if item["status"] == "answered":
        return
    agentcalls.update(iid, status="asked")
    try:
        answer = await _ask_agent_question(ari, cid, item)
    except Hangup:
        agentcalls.update(iid, status="voicemail")
        raise
    if answer is None:
        agentcalls.update(iid, status="voicemail")
        await ari.play(cid, await say(ari, cid, tv("agent.no_answer")))
        return
    cur = agentcalls.get(iid)
    if cur and cur["status"] == "answered":
        return
    agentcalls.update(iid, status="answered", answer=answer, answered_ts=time.time())
    log("agent question answered:", iid, repr(answer))
    await ari.play(cid, await say(ari, cid, tv("agent.answer_sent")))


async def handle_voicemail(ari, cid):
    """Озвучивает накопившиеся вопросы и объявления агента. Возвращает True, если они были."""
    items = agentcalls.voicemail_items()
    if not items:
        return False
    await ari.play(cid, await say(ari, cid, tv("vm.count", n=len(items))))
    for it in items:
        try:
            if it["kind"] == "notify":
                name = await say(ari, cid, clean_for_speech(it["text"], 600) or "")
                await play_barge(ari, cid, name)
                agentcalls.update(it["id"], status="delivered")
            else:
                agentcalls.update(it["id"], status="asked")
                try:
                    answer = await _ask_agent_question(ari, cid, it)
                except Hangup:
                    agentcalls.update(it["id"], status="voicemail")
                    raise
                if answer is None:
                    agentcalls.update(it["id"], status="voicemail")
                else:
                    agentcalls.update(it["id"], status="answered", answer=answer, answered_ts=time.time())
                    await ari.play(cid, await say(ari, cid, tv("form.noted")))
        finally:
            await refresh_mwi(force=True)
    return True


_TR = dict(zip("абвгдезийклмнопрстуфыэ", "abvgdezijklmnoprstufye"))
_TR.update({"ё": "e", "ж": "zh", "х": "h", "ц": "c", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "", "ь": "", "ю": "u", "я": "ya"})


def _translit(text):
    return re.sub(r"\s+", "", "".join(_TR.get(c, c) for c in text.lower()))


def _match_name(heard, names):
    """Находит название, наиболее похожее на сказанное: по вхождению слов, затем по близости строк."""
    h = _norm(heard)
    if not h:
        return None
    normed = {n: _norm(n) for n in names}
    for n, nn in normed.items():
        if nn and (nn in h or h in nn):
            return n
    best = difflib.get_close_matches(h, list(normed.values()), n=1, cutoff=0.6)
    if best:
        return next(n for n, nn in normed.items() if nn == best[0])
    lat = {n: _translit(nn) for n, nn in normed.items()}
    best = difflib.get_close_matches(_translit(h), list(lat.values()), n=1, cutoff=0.6)
    if best:
        return next(n for n, t in lat.items() if t == best[0])
    words = set(h.split())
    scored = sorted(((len(words & set(nn.split())), n) for n, nn in normed.items()), reverse=True)
    return scored[0][1] if scored and scored[0][0] > 0 else None


async def handle_unknown(ari, cid, digits):
    """Набран номер, которого нет в диалплане: говорим об этом и вешаем трубку."""
    n = re.sub(r"\D", "", str(digits or ""))[:6]
    if not n:
        return
    log("unknown number dialed:", n)
    await ari.play(cid, await say(ari, cid, tv("unk.number", n=" ".join(n))))


async def handle_status(ari, cid):
    running = len(jobs)
    unheard = history.unheard_count()
    mail = agentcalls.voicemail_count()
    parts = [
        tv("status.running", n=running, word=plural(running, ("задача", "задачи", "задач"), ("task", "tasks"))) if running else tv("status.none"),
        tv("status.unheard", n=unheard) if unheard else tv("status.no_unheard"),
        tv("status.mail", n=mail) if mail else "",
        tv("status.dnd") if settings.get("dnd") else "",
    ]
    await ari.play(cid, await say(ari, cid, " ".join(p for p in parts if p)))


async def handle_dnd(ari, cid):
    new = not settings.get("dnd")
    settings.save({"dnd": new})
    await ari.play(cid, await say(ari, cid, tv("dnd.on") if new else tv("dnd.off")))


async def handle_operator(ari, cid):
    """Оператор на номере 0: проект и сессию можно назвать голосом."""
    projects = await oc.list_projects(12)
    if not projects:
        await ari.play(cid, "noproj")
        return
    by_name = {project_name(p["canonical"]): p for p in projects}
    project = None
    for _ in range(2):
        await ari.play(cid, await say(ari, cid, tv("op.project")))
        heard = await speech.transcribe(await record(ari, cid, silence=2, max_dur=15))
        log("operator project heard:", repr(heard))
        found = _match_name(heard, list(by_name))
        if found:
            project = by_name[found]
            break
        await ari.play(cid, "retry")
    if project is None:
        await ari.play(cid, "giveup")
        return
    await ari.play(cid, await say(ari, cid, tv("op.project_is", project=project_name(project["canonical"]))))
    sessions = await oc.list_sessions(project["canonical"], 9)
    session = None
    if sessions:
        titles = {short(s.get("title") or s["id"]): s for s in sessions}
        await ari.play(cid, await say(ari, cid, tv("op.session")))
        heard = await speech.transcribe(await record(ari, cid, silence=2, max_dur=15))
        log("operator session heard:", repr(heard))
        if not re.search(tv("op.new_re"), _norm(heard)):
            found = _match_name(heard, list(titles))
            if found:
                session = titles[found]
            else:
                picked = await pick_session(ari, cid, project["canonical"])
                if picked == "ERR":
                    await ari.play(cid, "empty")
                    return
                session = picked
    await talk(ari, cid, project, session)


GW_FAILS = []


async def handle_dialcheck(ari, cid, number):
    """Звонок с SIP-телефона наружу через шлюз (набор «9» + номер). True: канал возвращён в диалплан."""
    cfg = settings.load()
    digits = str(number or "")
    phrase = None
    if not cfg["dial_out"]:
        phrase = "dial.off"
    elif not re.match(r"^\d{3,20}$", digits):
        phrase = "dial.bad"
    if phrase:
        log("dial out refused:", phrase)
        await ari.post(f"/channels/{cid}/answer")
        await ari.play(cid, await say(ari, cid, tv(phrase)))
        return False
    log("dial out: ***" + digits[-4:])
    await ari.post(f"/channels/{cid}/variable", variable="DIALOK", value="1")
    await ari.post(f"/channels/{cid}/continue")
    return True


async def read_pin(ari, cid, pin):
    """Три попытки ввести PIN (цифры до решётки). Верный PIN сравнивается за постоянное время."""
    q = queues[cid]
    for _ in range(3):
        d = await ask(ari, cid, tv("gw.pin_prompt"), timeout=8)
        digits = ""
        while d is not None:
            if d == "#":
                break
            if d.isdigit():
                digits += d
                if len(digits) >= 8:
                    break
            try:
                d = await asyncio.wait_for(q.get(), 5)
            except asyncio.TimeoutError:
                break
            if d == "HANGUP":
                raise Hangup()
        if digits and hmac.compare_digest(digits.encode(), pin.encode()):
            return True
    return False


async def gateway_gate(ari, cid, number):
    """Звонок с сотового через шлюз: белый список, затем ответ и PIN. True — пускать в меню."""
    cfg = settings.load()
    now = time.time()
    GW_FAILS[:] = [x for x in GW_FAILS if now - x < 600]
    if len(GW_FAILS) >= 5 or not gateway.is_allowed(number, cfg["cell_allowed"]):
        log("gateway: call refused")
        await ari.delete(f"/channels/{cid}", reason="busy")
        return False
    await ari.post(f"/channels/{cid}/answer")
    if cfg["cell_pin"] and not await read_pin(ari, cid, cfg["cell_pin"]):
        GW_FAILS.append(now)
        log("gateway: wrong PIN")
        await ari.play(cid, await say(ari, cid, tv("gw.pin_bad")))
        return False
    await asyncio.sleep(0.3)
    return True


async def on_start(ari, ev):
    ch = ev["channel"]
    args = ev.get("args", [])
    cid = ch["id"]
    log("StasisStart", ch.get("name"), args)
    queues[cid] = asyncio.Queue()
    key = args[1] if len(args) > 1 and args[0] in ("result", "perm", "form", "agentq") else None
    if key and key in pending:
        pending[key]["started"].set()
    via_gateway = False
    continued = False
    CALL_ORIGIN.set((origin_via.get(key) if key else None) or {"via": "phone"})
    try:
        if args and args[0] == "gateway":
            caller = args[1] if len(args) > 1 else ""
            if not await gateway_gate(ari, cid, caller):
                return
            via_gateway = True
            CALL_ORIGIN.set(cell_origin(caller))
            args = ["call"]
        if not via_gateway and args and args[0] in ("call", "bound", "voicemail", "operator"):
            delay = settings.get("pickup_delay")
            if delay:
                log("waiting", delay, "s after pickup")
                await asyncio.sleep(delay)
        if args and args[0] in ("call", "bound") and not await oc.available():
            log("opencode unavailable, telling the caller")
            await ari.play(cid, "unavail")
            return
        if args and args[0] == "call":
            await handle_call(ari, cid)
        elif args and args[0] == "bound":
            if not await talk_bound(ari, cid, args[1]):
                await ari.play(cid, "nocode")
        elif args and args[0] == "result":
            asyncio.create_task(push_answer(args[1]))
            await play_answer(ari, cid, args[1])
            await mark_heard(audio=args[1])
            await follow_up(ari, cid, args[1])
        elif args and args[0] == "replay":
            await handle_replay(ari, cid)
        elif args and args[0] == "perm":
            await handle_permission(ari, cid, args[1])
        elif args and args[0] == "form":
            await handle_form(ari, cid, args[1])
        elif args and args[0] == "agentq":
            await handle_agent_call(ari, cid, args[1])
        elif args and args[0] == "voicemail":
            if not await handle_voicemail(ari, cid):
                await ari.play(cid, "novm")
        elif args and args[0] == "operator":
            await handle_operator(ari, cid)
        elif args and args[0] == "unknown":
            await handle_unknown(ari, cid, args[1] if len(args) > 1 else "")
        elif args and args[0] == "cancel":
            await handle_cancel(ari, cid)
        elif args and args[0] == "status":
            await handle_status(ari, cid)
        elif args and args[0] == "dnd":
            await handle_dnd(ari, cid)
        elif args and args[0] == "dialcheck":
            continued = await handle_dialcheck(ari, cid, args[1] if len(args) > 1 else "")
    except Hangup:
        log("caller hung up")
    except Exception as e:
        log("handler error:", repr(e))
    finally:
        queues.pop(cid, None)
        if not continued:
            await ari.hangup(cid)
        if key and key in pending:
            pending[key]["done"].set()


WS = {"ref": None}


async def ari_reconnect():
    ws = WS.get("ref")
    if ws is not None and not ws.closed:
        log("ARI settings changed, reconnecting")
        await ws.close()


async def test_call():
    async with tts_lock:
        name, _ = await speech.synth_cached(tv("test_call"))
    await delivery_q.put({"name": name})


def bridge_status():
    return {
        "uptime": int(time.time() - STARTED),
        "ari": STATUS["ari"],
        "calls": len(queues),
        "output": settings.output(),
        "queue": delivery_q.qsize(),
        "unheard": history.unheard_count(),
        "voicemail": agentcalls.voicemail_count(),
        "phone_refused": STATUS.get("phone_refused"),
        "jobs": list(jobs.values()),
    }


async def update_hint():
    try:
        projects = await oc.list_projects(12)
    except Exception:
        return
    names = [project_name(p["canonical"]) for p in projects]
    speech.set_hint(tv("hint.projects") + ", ".join(names) + "." if names else "")


async def housekeeping():
    legacy = re.compile(r"^(tts|out)-.*\.wav$")
    for f in os.listdir(AUDIO_DIR_WIN):
        if legacy.match(f):
            try:
                os.remove(os.path.join(AUDIO_DIR_WIN, f))
            except OSError:
                pass
    await refresh_mwi(force=True)
    while True:
        try:
            if agentcalls.expire():
                await refresh_mwi(force=True)
            await update_hint()
        except Exception as e:
            log("housekeeping error:", repr(e))
        try:
            n = await asyncio.to_thread(speech.prune_cache)
            if n:
                log("cache pruned:", n, "files")
        except Exception as e:
            log("prune failed:", repr(e))
        await asyncio.sleep(600)
        await refresh_mwi(force=True)


async def main():
    os.makedirs(AUDIO_DIR_WIN, exist_ok=True)
    log("warming up models...")
    await asyncio.to_thread(speech._get_whisper)
    if os.path.exists(speech.PIPER_VOICE + ".json"):
        await asyncio.to_thread(speech._get_voice)
    else:
        log("Piper fallback voice not installed: only the Silero/Yandex voices will be available")
    runner = aiohttp.web.AppRunner(webui.make_app(on_voice_change=refresh_voice, status_cb=bridge_status, test_call=test_call, ari_reconnect=ari_reconnect, agent_enqueue=enqueue_agent_call))
    await runner.setup()
    host = settings.get("web_host")
    if host not in ("127.0.0.1", "localhost") and not settings.get("web_password"):
        log("web UI: web_host =", host, "requires a password (web_password); listening on 127.0.0.1 only")
        host = "127.0.0.1"
    await aiohttp.web.TCPSite(runner, host, 8090).start()
    log("web UI: http://%s:8090%s" % (host, " (password protected)" if settings.get("web_password") else ""))
    try:
        await xmlsrv.start(
            bridge_status,
            lambda eid: mark_heard(entry_id=eid),
            {"inbox": screen_inbox, "tasks": screen_tasks, "find": screen_find, "act": screen_act, "form_step": screen_form_step},
        )
        log("phone XML server on port", settings.get("xml_port"))
    except Exception as e:
        log("phone XML server failed:", repr(e))
    async with aiohttp.ClientSession() as http:
        ari = Ari(http)
        await static_phrases()
        asyncio.create_task(delivery_worker(ari))
        asyncio.create_task(agent_worker(ari))
        agentcalls.reset_stuck()
        asyncio.create_task(housekeeping())
        while True:
            try:
                url = settings.get("ari_url").replace("http", "ws", 1) + "/ari/events"
                api_key = f"{settings.get('ari_user')}:{settings.get('ari_pass')}"
                async with http.ws_connect(url, params={"app": settings.get("ari_app"), "api_key": api_key}) as ws:
                    log("connected to ARI", settings.get("ari_url"))
                    STATUS["ari"] = True
                    WS["ref"] = ws
                    async for msg in ws:
                        if msg.type != aiohttp.WSMsgType.TEXT:
                            continue
                        ev = json.loads(msg.data)
                        t = ev.get("type")
                        if t == "StasisStart":
                            asyncio.create_task(on_start(ari, ev))
                        elif t == "StasisEnd":
                            q = queues.get(ev["channel"]["id"])
                            if q:
                                q.put_nowait("HANGUP")
                        elif t == "ChannelDtmfReceived":
                            q = queues.get(ev["channel"]["id"])
                            if q:
                                q.put_nowait(ev["digit"])
                        elif t == "ChannelDestroyed":
                            key = origin_ch.pop(ev["channel"]["id"], None)
                            p = pending.get(key) if key else None
                            if p and not p["started"].is_set():
                                p["cause"] = (ev.get("cause"), ev.get("cause_txt"))
                                p["failed"].set()
                        elif t == "PlaybackFinished":
                            fut = playbacks.get(ev["playback"]["id"])
                            if fut and not fut.done():
                                fut.set_result(True)
                        elif t in ("RecordingFinished", "RecordingFailed"):
                            fut = recordings.get(ev["recording"]["name"])
                            if fut and not fut.done():
                                fut.set_result(True)
            except Exception as e:
                log("ARI connection error:", e)
            STATUS["ari"] = False
            await asyncio.sleep(3)


asyncio.run(main())
