#!/usr/bin/env python3
"""The agent calls the user on the phone: a question with an answer, or a short announcement.

  phone_call.py ask "Deploy to prod?" --options "Yes" "No" --wait 300
  phone_call.py notify "The build is finished"

Panel address and password: PHONE_PANEL_URL (default http://127.0.0.1:8090) and PHONE_PANEL_PASSWORD,
or the file ~/.config/opencode-voip/phone.json like {"url": "http://server:8090", "password": "..."}.
If there is no answer within --wait seconds, the question stays in voicemail (number 500); get the
result later with: phone_call.py get <id>.
Ask in the voice language configured on the bridge (setting `lang`, English by default).
"""
import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.request


def _file_conf():
    path = os.path.join(os.path.expanduser("~"), ".config", "opencode-voip", "phone.json")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


_CONF = _file_conf()
URL = (os.environ.get("PHONE_PANEL_URL") or _CONF.get("url") or "http://127.0.0.1:8090").rstrip("/")
PASSWORD = os.environ.get("PHONE_PANEL_PASSWORD") or _CONF.get("password") or ""


def call(method, path, data=None, timeout=30):
    headers = {"Content-Type": "application/json"}
    if PASSWORD:
        headers["Authorization"] = "Basic " + base64.b64encode(f"agent:{PASSWORD}".encode()).decode()
    req = urllib.request.Request(
        URL + path, method=method, headers=headers, data=json.dumps(data).encode() if data is not None else None
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return json.load(e)
        except Exception:
            return {"error": f"HTTP {e.code}"}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("ask")
    a.add_argument("text")
    a.add_argument("--options", nargs="*", default=[])
    a.add_argument("--project")
    a.add_argument("--wait", type=int, default=0)
    n = sub.add_parser("notify")
    n.add_argument("text")
    n.add_argument("--project")
    g = sub.add_parser("get")
    g.add_argument("id")
    args = ap.parse_args()
    if args.cmd == "get":
        res = call("GET", f"/api/agent/call/{args.id}")
    else:
        body = {"kind": args.cmd, "text": args.text, "project": args.project}
        if args.cmd == "ask":
            body.update(options=args.options, wait=args.wait)
        res = call("POST", "/api/agent/call", body, timeout=args.wait + 30 if args.cmd == "ask" else 30)
    print(json.dumps(res, ensure_ascii=False))
    sys.exit(1 if res.get("error") else 0)


if __name__ == "__main__":
    main()
