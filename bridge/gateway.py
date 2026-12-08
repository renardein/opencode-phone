import re


def normalize(number):
    """Номер для сравнения: только цифры, последние 10 (+7 / 8 / без кода страны дают один и тот же ключ)."""
    digits = re.sub(r"\D", "", str(number or ""))
    return digits[-10:]


def is_allowed(number, allowed):
    key = normalize(number)
    if len(key) < 3:
        return False
    return any(key == normalize(a) for a in (allowed or []) if normalize(a))


def endpoint_for(trunk):
    """Звонок идёт на адрес регистрации шлюза; сам номер передаётся заголовком X-VSA-Dial."""
    return f"PJSIP/{trunk}"
