import asyncio
import re
import time
import uuid
from xml.sax.saxutils import escape

from aiohttp import BasicAuth, ClientSession, ClientTimeout, web

import bindings
import history
import names
import phonebook as pbook
import settings
from i18n import tv

# хуки заполняет мост: inbox() -> список ждущих ответа, tasks() -> задачи, find(kind, id), act(...), form_step(...)
_cb = {"status": None, "viewed": None, "inbox": None, "tasks": None, "find": None, "act": None, "form_step": None}
_tokens = {}
TOKEN_TTL = 3600


def base():
    return f"http://{settings.get('pc_ip')}:{settings.get('xml_port')}"


def clip(s, n):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def xml(body):
    return web.Response(text='<?xml version="1.0" encoding="UTF-8"?>\n' + body, content_type="text/xml", charset="utf-8")


def text_page(title, text, prompt=""):
    return xml(
        "<CiscoIPPhoneText>"
        f"<Title>{escape(clip(title, 30))}</Title>"
        f"<Prompt>{escape(clip(prompt, 30))}</Prompt>"
        f"<Text>{escape(text[:1500])}</Text>"
        f'<SoftKeyItem><Name>{escape(tv("xml.exit"))}</Name><URL>SoftKey:Exit</URL><Position>3</Position></SoftKeyItem>'
        "</CiscoIPPhoneText>"
    )


def menu_item(name, url):
    return f"<MenuItem><Name>{escape(clip(name, 60))}</Name><URL>{escape(url)}</URL></MenuItem>"


def menu_page(title, prompt, items):
    return xml(
        f"<CiscoIPPhoneMenu><Title>{escape(clip(title, 30))}</Title>"
        f"<Prompt>{escape(clip(prompt, 30))}</Prompt>{items}</CiscoIPPhoneMenu>"
    )


def mint(**data):
    """Ссылка-токен для пункта меню: случайная и с ограниченным сроком."""
    now = time.time()
    for k in [k for k, v in _tokens.items() if v["exp"] < now]:
        _tokens.pop(k, None)
    t = uuid.uuid4().hex[:16]
    _tokens[t] = {"exp": now + TOKEN_TTL, **data}
    return t


def take(request):
    t = request.query.get("t", "")
    data = _tokens.get(t)
    if not data or data["exp"] < time.time():
        _tokens.pop(t, None)
        return None
    return data


async def _once(d, make):
    """Выполняет действие один раз. Телефон иногда запрашивает страницу дважды: повтор получает тот же результат."""
    if "fut" not in d:
        d["fut"] = asyncio.ensure_future(make())
    return await asyncio.shield(d["fut"])


@web.middleware
async def lan_only(request, handler):
    # телефон в другой подсети: его запросы приходят с адреса шлюза (NAT), поэтому шлюз тоже пускаем
    allowed = {settings.get("phone_ip"), settings.get("pc_ip"), settings.get("phone_gateway"), "127.0.0.1", "::1"}
    if request.remote not in allowed:
        raise web.HTTPForbidden()
    return await handler(request)


def _inbox():
    return _cb["inbox"]() if _cb["inbox"] else []


def _tasks():
    return _cb["tasks"]() if _cb["tasks"] else []


async def services(request):
    b = base()
    items = (
        menu_item(tv("xml.status"), f"{b}/xml/status")
        + menu_item(tv("scr.inbox_n", n=len(_inbox())), f"{b}/xml/inbox")
        + menu_item(tv("scr.tasks"), f"{b}/xml/tasks")
        + menu_item(tv("xml.answers"), f"{b}/xml/answers")
        + menu_item(tv("scr.quick"), f"{b}/xml/quick")
        + menu_item(tv("pb.title"), f"{b}/xml/directory")
    )
    return menu_page("opencode", tv("xml.choose_item"), items)


async def quick(request):
    """Быстрый набор: пункты нажимают набор номера на самом телефоне (схема Dial:)."""
    labels = {e["code"]: e["label"] for e in pbook.entries(tv)}
    codes = [c for c in settings.get("quick_dial").split(",") if c]
    items = "".join(menu_item(f"{c} {labels.get(c, '')}".strip(), f"Dial:{c}") for c in codes)
    return menu_page(tv("scr.quick"), tv("xml.choose_item"), items)


def _phone_name(e):
    name = f"{e['code']} {e['label']}"
    return f"{name}: {e['detail']}" if e["kind"] == "session" else name


async def directory(request):
    body = "".join(
        f"<DirectoryEntry><Name>{escape(clip(_phone_name(e), 60))}</Name><Telephone>{escape(e['code'])}</Telephone></DirectoryEntry>"
        for e in pbook.entries(tv)
        if e["kind"] != "line"
    )
    return xml(
        f"<CiscoIPPhoneDirectory><Title>{escape(clip(tv('pb.title'), 30))}</Title>"
        f"<Prompt>{escape(tv('xml.choose_call'))}</Prompt>{body}</CiscoIPPhoneDirectory>"
    )


async def status(request):
    cb = _cb["status"]
    s = cb() if cb else {}
    lines = [tv("xml.jobs", n=len(s.get("jobs", [])))]
    for j in s.get("jobs", [])[:4]:
        lines.append(f"- {clip(j['project'], 14)}: {j['state']}")
    lines.append(tv("xml.queue", n=s.get("queue", 0)))
    lines.append(tv("xml.unheard", n=history.unheard_count()))
    lines.append(tv("xml.bridge") + (tv("xml.bridge_ok") if s.get("ari") else tv("xml.bridge_bad")))
    return text_page(tv("xml.status"), "\n".join(lines), time.strftime("%H:%M:%S"))


async def idle(request):
    """Короткая сводка для экрана простоя телефона (idleURL)."""
    cb = _cb["status"]
    s = cb() if cb else {}
    lines = [
        tv("xml.jobs", n=len(s.get("jobs", []))),
        tv("xml.unheard", n=s.get("unheard", 0)),
        tv("idle.mail", n=s.get("voicemail", 0)),
        tv("scr.inbox_n", n=len(_inbox())),
    ]
    if settings.get("dnd"):
        lines.append(tv("idle.dnd"))
    return text_page("opencode", "\n".join(lines), time.strftime("%H:%M"))


async def answers(request):
    items = history.items(8)
    b = base()
    if not items:
        return text_page(tv("xml.answers"), tv("xml.no_answers"))
    menu = "".join(
        f"<MenuItem><Name>{'* ' if e.get('heard') is False else ''}{escape(clip(names.project_name(e.get('project', '')) + ': ' + e.get('prompt', ''), 58))}</Name>"
        f"<URL>{b}/xml/answer?id={e.get('id', '')}</URL></MenuItem>"
        for e in items
    )
    return xml(f"<CiscoIPPhoneMenu><Title>{escape(tv('xml.agent_answers'))}</Title><Prompt>{escape(tv('xml.unheard_mark'))}</Prompt>{menu}</CiscoIPPhoneMenu>")


async def answer(request):
    e = history.get(request.query.get("id", ""))
    if not e:
        return text_page(tv("xml.answer"), tv("xml.not_found"))
    cb = _cb["viewed"]
    if cb and e.get("heard") is False:
        await cb(e["id"])
    text = f"{e.get('answer') or tv('xml.no_text')}\n\n{tv('xml.request')}{clip(e.get('prompt'), 200)}"
    return text_page(f"{names.project_name(e.get('project', ''))} / {e.get('session', '')}", text)


async def inbox(request):
    items = _inbox()
    if not items:
        return text_page(tv("scr.inbox"), tv("scr.nothing"))
    b = base()
    menu = ""
    for it in items[:30]:
        if it["type"] == "formstep":
            t = mint(type="formstep", id=it["id"], answers={}, skipped=[])
            menu += menu_item(it["title"], f"{b}/xml/form?t={t}")
        else:
            t = mint(type=it["type"], id=it["id"])
            menu += menu_item(it["title"], f"{b}/xml/pick?t={t}")
    return menu_page(tv("scr.inbox"), tv("scr.phone_only"), menu)


async def tasks(request):
    items = _tasks()
    if not items:
        return text_page(tv("scr.tasks"), tv("scr.no_tasks"))
    b = base()
    menu = "".join(menu_item(it["title"], f"{b}/xml/pick?t={mint(type='task', id=it['id'])}") for it in items[:30])
    return menu_page(tv("scr.tasks"), tv("scr.pick_stop"), menu)


async def pick(request):
    d = take(request)
    it = _cb["find"](d["type"], d["id"]) if d and _cb["find"] else None
    if not it:
        return text_page(tv("scr.inbox"), tv("scr.gone"))
    b = base()
    menu = ""
    for label, value in it["options"]:
        t = mint(action=d["type"], id=d["id"], value=value)
        menu += menu_item(label, f"{b}/xml/do?t={t}")
    return menu_page(it["title"], tv("scr.pick_option"), menu)


async def form_step(request):
    d = take(request)
    step = _cb["form_step"](d["id"], d["answers"], d["skipped"]) if d and _cb["form_step"] else {"gone": True}
    if step.get("gone"):
        return text_page(tv("scr.inbox"), tv("scr.gone"))
    if step.get("done"):
        msg = await _once(d, lambda: _cb["act"]("form", d["id"], d["answers"]))
        return text_page(tv("scr.inbox"), msg)
    f = step["field"]
    b = base()
    menu = ""
    for label, value in f["options"]:
        t = mint(type="formstep", id=d["id"], answers={**d["answers"], f["key"]: value}, skipped=d["skipped"])
        menu += menu_item(label, f"{b}/xml/form?t={t}")
    if not f["required"]:
        t = mint(type="formstep", id=d["id"], answers=d["answers"], skipped=d["skipped"] + [f["key"]])
        menu += menu_item(tv("scr.skip"), f"{b}/xml/form?t={t}")
    return menu_page(f["title"], tv("scr.step", n=step["n"], total=step["total"]), menu)


async def do(request):
    d = take(request)
    if not d or not _cb["act"]:
        return text_page(tv("scr.inbox"), tv("scr.gone"))
    return text_page(tv("scr.inbox"), await _once(d, lambda: _cb["act"](d["action"], d["id"], d["value"])))


async def auth(request):
    user, pwd = settings.xml_credentials()
    ok = request.query.get("UserID") == user and request.query.get("Password") == pwd
    return web.Response(text="AUTHORIZED" if ok else "UNAUTHORIZED", content_type="text/plain")


async def push(path, priority=0):
    ip = settings.get("phone_ip")
    user, pwd = settings.xml_credentials()
    body = f'<CiscoIPPhoneExecute><ExecuteItem Priority="{priority}" URL="{escape(base() + path)}"/></CiscoIPPhoneExecute>'
    async with ClientSession(auth=BasicAuth(user, pwd), timeout=ClientTimeout(total=8)) as s:
        async with s.post(f"http://{ip}/CGI/Execute", data={"XML": body}) as r:
            return r.status, (await r.text())[:300]


def make_app():
    app = web.Application(middlewares=[lan_only])
    app.add_routes(
        [
            web.get("/xml/services", services),
            web.get("/xml/directory", directory),
            web.get("/xml/quick", quick),
            web.get("/xml/status", status),
            web.get("/xml/idle", idle),
            web.get("/xml/answers", answers),
            web.get("/xml/answer", answer),
            web.get("/xml/inbox", inbox),
            web.get("/xml/tasks", tasks),
            web.get("/xml/pick", pick),
            web.get("/xml/form", form_step),
            web.get("/xml/do", do),
            web.get("/auth", auth),
        ]
    )
    return app


async def start(status_cb, viewed_cb, hooks=None):
    _cb["status"] = status_cb
    _cb["viewed"] = viewed_cb
    _cb.update(hooks or {})
    runner = web.AppRunner(make_app())
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", settings.get("xml_port")).start()
    return runner
