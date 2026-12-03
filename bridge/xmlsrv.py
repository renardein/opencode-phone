import re
import time
from xml.sax.saxutils import escape

from aiohttp import BasicAuth, ClientSession, ClientTimeout, web

import bindings
import history
import phonebook as pbook
import settings
from i18n import tv

_cb = {"status": None, "viewed": None}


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


@web.middleware
async def lan_only(request, handler):
    # телефон в другой подсети: его запросы приходят с адреса шлюза (NAT), поэтому шлюз тоже пускаем
    allowed = {settings.get("phone_ip"), settings.get("pc_ip"), settings.get("phone_gateway"), "127.0.0.1", "::1"}
    if request.remote not in allowed:
        raise web.HTTPForbidden()
    return await handler(request)


async def services(request):
    b = base()
    return xml(
        f"<CiscoIPPhoneMenu><Title>opencode</Title><Prompt>{escape(tv('xml.choose_item'))}</Prompt>"
        f"<MenuItem><Name>{escape(tv('xml.status'))}</Name><URL>{b}/xml/status</URL></MenuItem>"
        f"<MenuItem><Name>{escape(tv('xml.answers'))}</Name><URL>{b}/xml/answers</URL></MenuItem>"
        f"<MenuItem><Name>{escape(tv('pb.title'))}</Name><URL>{b}/xml/directory</URL></MenuItem>"
        "</CiscoIPPhoneMenu>"
    )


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


async def answers(request):
    items = history.items(8)
    b = base()
    if not items:
        return text_page(tv("xml.answers"), tv("xml.no_answers"))
    menu = "".join(
        f"<MenuItem><Name>{'* ' if e.get('heard') is False else ''}{escape(clip(e.get('project', '') + ': ' + e.get('prompt', ''), 58))}</Name>"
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
    text = f"{tv('xml.request')}{clip(e.get('prompt'), 200)}\n\n{e.get('answer') or tv('xml.no_text')}"
    return text_page(f"{e.get('project', '')} / {e.get('session', '')}", text)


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
            web.get("/xml/status", status),
            web.get("/xml/answers", answers),
            web.get("/xml/answer", answer),
            web.get("/auth", auth),
        ]
    )
    return app


async def start(status_cb, viewed_cb):
    _cb["status"] = status_cb
    _cb["viewed"] = viewed_cb
    runner = web.AppRunner(make_app())
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", settings.get("xml_port")).start()
    return runner
