import asyncio
import sysutil

import settings

_last = {"n": None}


def _send(n):
    ep = settings.get("phone_endpoint").split("/", 1)[-1]
    p = sysutil.asterisk_cli(f"pjsip send notify mwi_{n} endpoint {ep}")
    return p.returncode, (p.stdout + p.stderr).strip()


async def update(count, force=False):
    if not settings.get("mwi"):
        return None
    n = max(0, min(9, int(count)))
    if not force and _last["n"] == n:
        return None
    rc, out = await asyncio.to_thread(_send, n)
    if rc == 0:
        _last["n"] = n
    return rc, out
