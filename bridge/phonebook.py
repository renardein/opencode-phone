"""Телефонная книга: все номера, которые можно набрать. Общий список для панели и для экрана телефона."""
import bindings
import settings

SERVICE = ("200", "210", "220", "230", "240", "0", "500")


def entries(tr):
    """Номера: {code, kind, label, detail}. tr — перевод (t для панели, tv для языка телефона)."""
    items = [
        {"code": c, "kind": "service", "label": tr(f"pb.{c}.name"), "detail": tr(f"pb.{c}.detail")}
        for c in SERVICE
    ]
    for code, b in sorted(bindings.load().items()):
        items.append(
            {
                "code": code,
                "kind": "session",
                "label": b.get("name") or "",
                "detail": (b.get("title") or "") if b.get("session_id") else tr("api.new_session"),
            }
        )
    ep = settings.get("phone_endpoint") or ""
    if ep:
        items.append({"code": ep.split("/")[-1], "kind": "line", "label": tr("pb.line.name"), "detail": ep})
    return items
