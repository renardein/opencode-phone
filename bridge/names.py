"""Имя проекта для голоса и интерфейса: только последняя папка пути, без самого пути."""
import re

import settings
from config import PROJECT_ALIASES


def project_name(path):
    """Имя проекта из пути. Понимает оба разделителя (пути opencode приходят виндовыми, а мост может работать в Linux).

    Обычное имя без разделителей возвращается как есть, поэтому функцию безопасно применять повторно.
    """
    text = str(path or "").strip()
    trimmed = text.rstrip("\\/")
    base = re.split(r"[\\/]+", trimmed)[-1] if trimmed else ""
    base = base or text
    aliases = {**PROJECT_ALIASES, **(settings.get("project_aliases") or {})}
    return aliases.get(base, base)
