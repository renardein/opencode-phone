"""Клиент Yandex SpeechKit API v1 (REST): синтез и синхронное распознавание речи."""
import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import wave

import numpy as np

import settings

TTS_URL = "https://tts.api.cloud.yandex.net/speech/v1/tts:synthesize"
STT_URL = "https://stt.api.cloud.yandex.net/speech/v1/stt:recognize"
STT_CHUNK_SEC = 25  # лимит синхронного API: 30 секунд и 1 МБ
TTS_CHUNK_CHARS = 1200  # лимит тела запроса 15 КБ (кириллица в URL-кодировке ~6 байт на символ)


class YandexError(Exception):
    pass


def _cfg(override=None):
    cfg = settings.load()
    for k, v in (override or {}).items():
        if k in cfg and str(v).strip() != "":
            cfg[k] = v
    return cfg


def configured(override=None):
    return bool(_cfg(override).get("yandex_api_key"))


def _request(url, body, content_type, cfg, timeout=60):
    key = cfg.get("yandex_api_key")
    if not key:
        raise YandexError("не задан API-ключ Yandex SpeechKit")
    req = urllib.request.Request(url, data=body, headers={"Authorization": "Api-Key " + key, "Content-Type": content_type})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            raw = e.read().decode("utf-8", "replace")
            try:
                detail = json.loads(raw).get("error_message") or json.loads(raw).get("message") or raw
            except Exception:
                detail = raw
        except Exception:
            pass
        hint = {401: "ключ не принят", 403: "нет прав у сервисного аккаунта (нужна роль ai.speechkit-tts.user / ai.speechkit-stt.user)"}.get(e.code, "")
        raise YandexError(f"HTTP {e.code}{': ' + hint if hint else ''}. {str(detail)[:200]}".strip())
    except urllib.error.URLError as e:
        raise YandexError("нет соединения с Yandex: " + str(e.reason))


def _split(text, limit):
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    out, cur = [], ""
    for p in parts:
        while len(p) > limit:
            cut = p.rfind(" ", 0, limit) or limit
            if cut <= 0:
                cut = limit
            if cur:
                out.append(cur)
                cur = ""
            out.append(p[:cut])
            p = p[cut:].strip()
        if cur and len(cur) + len(p) + 1 > limit:
            out.append(cur)
            cur = p
        else:
            cur = (cur + " " + p).strip()
    if cur:
        out.append(cur)
    return out


def tts_pcm(text, rate=48000, override=None):
    """Возвращает сырой LPCM 16 бит little-endian моно."""
    cfg = _cfg(override)
    pcm = b""
    for chunk in _split(text, TTS_CHUNK_CHARS):
        if not re.search(r"\w", chunk):
            continue
        fields = {
            "text": chunk,
            "lang": "ru-RU",
            "voice": cfg["yandex_voice"],
            "speed": str(cfg["yandex_speed"]),
            "format": "lpcm",
            "sampleRateHertz": str(rate),
        }
        if cfg.get("yandex_emotion"):
            fields["emotion"] = cfg["yandex_emotion"]
        if cfg.get("yandex_folder"):
            fields["folderId"] = cfg["yandex_folder"]
        body = urllib.parse.urlencode(fields).encode("utf-8")
        pcm += _request(TTS_URL, body, "application/x-www-form-urlencoded", cfg)
    if not pcm:
        raise YandexError("пустой текст для синтеза")
    return pcm


def wav_bytes(pcm, rate):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def tts_wav(text, rate=48000, override=None):
    return wav_bytes(tts_pcm(text, rate, override), rate)


def _chunks(audio, rate):
    """Режет сигнал на куски до STT_CHUNK_SEC, по возможности по самой тихой точке."""
    mx = STT_CHUNK_SEC * rate
    win = int(rate * 0.05)
    out, pos = [], 0
    while len(audio) - pos > mx:
        lo, hi = pos + mx - 3 * rate, pos + mx
        seg = np.abs(audio[lo:hi])
        n = len(seg) // win
        cut = hi
        if n:
            energy = seg[: n * win].reshape(n, win).mean(axis=1)
            cut = lo + int(energy.argmin()) * win + win // 2
        out.append(audio[pos:cut])
        pos = cut
    out.append(audio[pos:])
    return out


def stt(audio, rate=16000, override=None):
    """audio: float32 моно в диапазоне [-1, 1]. Возвращает распознанный текст."""
    cfg = _cfg(override)
    if audio.size == 0 or float(np.abs(audio).max()) < 0.003:
        return ""
    params = {"lang": "ru-RU", "topic": "general", "format": "lpcm", "sampleRateHertz": str(rate)}
    if cfg.get("yandex_folder"):
        params["folderId"] = cfg["yandex_folder"]
    url = STT_URL + "?" + urllib.parse.urlencode(params)
    texts = []
    for part in _chunks(audio, rate):
        if len(part) < rate * 0.3:
            continue
        pcm = (np.clip(part, -1, 1) * 32767).astype("<i2").tobytes()
        resp = json.loads(_request(url, pcm, "application/octet-stream", cfg).decode("utf-8"))
        if resp.get("error_code") or resp.get("error_message"):
            raise YandexError(str(resp.get("error_message") or resp.get("error_code")))
        if resp.get("result"):
            texts.append(resp["result"].strip())
    return " ".join(texts).strip()


def selftest(override=None):
    """Синтез короткой фразы и её обратное распознавание: проверяет и ключ, и оба сервиса."""
    phrase = "Проверка связи"
    pcm = tts_pcm(phrase, 16000, override)
    audio = np.frombuffer(pcm, dtype="<i2").astype("float32") / 32768.0
    heard = stt(audio, 16000, override)
    return f"синтез и распознавание работают, услышано: «{heard or '(пусто)'}»"
