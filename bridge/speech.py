import asyncio
import os
import settings
import sysutil
from i18n import voice_lang
import re
import time
import wave

from config import (
    AUDIO_DIR_WIN,
    AUDIO_DIR_WSL,
    MODELS_DIR,
    PIPER_VOICE,
    PIPER_VOICE_EN,
    XTTS_URL,
    WHISPER_MODEL,
)

_whisper = None
_voice = None
_voice_en = None


def _get_whisper():
    global _whisper
    if _whisper is None:
        from faster_whisper import WhisperModel

        _whisper = WhisperModel(settings.get("whisper_model") or WHISPER_MODEL, device="cpu", compute_type="int8", download_root=MODELS_DIR)
    return _whisper


def _get_voice():
    global _voice
    if _voice is None:
        from piper import PiperVoice

        _voice = PiperVoice.load(PIPER_VOICE)
    return _voice


def _load_16k(path):
    import numpy as np
    import soundfile as sf

    data, sr = sf.read(path, dtype="float32", always_2d=True)
    data = data.mean(axis=1)
    if sr != 16000:
        n = int(len(data) * 16000 / sr)
        data = np.interp(np.linspace(0, len(data) - 1, n), np.arange(len(data)), data).astype("float32")
    return data


def _get_voice_en():
    global _voice_en
    if _voice_en is None:
        from piper import PiperVoice

        _voice_en = PiperVoice.load(PIPER_VOICE_EN)
    return _voice_en


_hint = ""


def set_hint(text):
    """Подсказка локальному Whisper: названия проектов и сессий, чтобы реже ошибаться в именах."""
    global _hint
    _hint = (text or "")[:300]


def _transcribe(path):
    audio = _load_16k(path)
    lang = voice_lang()
    if settings.get("stt_provider") == "yandex" and lang == "ru":
        try:
            import yandex

            return yandex.stt(audio, 16000)
        except Exception as e:
            print("Yandex STT failed, falling back to Whisper:", repr(e), flush=True)
    hint = _hint or None
    segments, _ = _get_whisper().transcribe(
        audio, language=lang, vad_filter=True, beam_size=5, initial_prompt=hint
    )
    text = " ".join(s.text.strip() for s in segments).strip()
    if hint and text and re.sub(r"\W+", " ", text.lower()).strip() in re.sub(r"\W+", " ", hint.lower()):
        return ""  # Whisper иногда «повторяет» подсказку на тишине и шуме
    return text


async def transcribe(path):
    return await asyncio.to_thread(_transcribe, path)


_LATIN = re.compile(r"[A-Za-z][A-Za-z0-9_.\-']*(?:[ ]+[A-Za-z][A-Za-z0-9_.\-']*)*")


def _split_runs(text):
    runs, pos = [], 0
    for m in _LATIN.finditer(text):
        if m.start() > pos:
            runs.append(("ru", text[pos:m.start()]))
        word = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", m.group())
        runs.append(("en", re.sub(r"[_\-]+", " ", word)))
        pos = m.end()
    if pos < len(text):
        runs.append(("ru", text[pos:]))
    return [(lang, t) for lang, t in runs if re.search(r"\w", t)]


def _voice_audio(voice, text, rate):
    import numpy as np

    parts = []
    for chunk in voice.synthesize(text):
        a = chunk.audio_int16_array
        if chunk.sample_rate != rate:
            n = int(len(a) * rate / chunk.sample_rate)
            a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype("int16")
        parts.append(a)
    return np.concatenate(parts) if parts else np.zeros(0, dtype="int16")


def _synth_mixed(text, raw):
    import numpy as np

    if voice_lang() == "en" and os.path.exists(PIPER_VOICE_EN):
        ru = _get_voice_en()
    else:
        ru = _get_voice()
    rate = ru.config.sample_rate
    gap = np.zeros(int(rate * 0.08), dtype="int16")
    pieces = []
    for lang, t in _split_runs(text):
        voice = _get_voice_en() if (lang == "en" or voice_lang() == "en") and os.path.exists(PIPER_VOICE_EN) else ru
        pieces += [_voice_audio(voice, t, rate), gap]
    audio = np.concatenate(pieces) if pieces else np.zeros(rate // 4, dtype="int16")
    with wave.open(raw, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(audio.tobytes())


def _synth_yandex(text, raw):
    import pron
    import translit
    import yandex

    spoken = translit.normalize(pron.apply(text), numbers=False)
    with open(raw, "wb") as f:
        f.write(yandex.tts_wav(spoken, 48000))


def _synth_xtts(text, raw):
    import json
    import urllib.request

    import pron
    import translit

    lang = voice_lang()
    if lang == "ru":
        text = translit.normalize(pron.apply(text))
    req = urllib.request.Request(
        XTTS_URL,
        data=json.dumps({"text": text, "lang": lang}, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=300) as r:
        data = r.read()
    with open(raw, "wb") as f:
        f.write(data)


def _synth(text, name):
    raw = os.path.join(AUDIO_DIR_WIN, name + ".raw.wav")
    final = os.path.join(AUDIO_DIR_WIN, name + ".wav")
    done = False
    if settings.get("tts_provider") == "yandex" and voice_lang() == "ru":
        try:
            _synth_yandex(text, raw)
            done = True
        except Exception as e:
            print("Yandex TTS failed, falling back to local voice:", repr(e), flush=True)
    if not done:
        try:
            _synth_xtts(text, raw)
        except Exception as e:
            print("Local TTS server unavailable, fallback to Piper:", repr(e), flush=True)
            _synth_mixed(text, raw)
    src = f"{AUDIO_DIR_WSL}/{name}.raw.wav"
    dst = f"{AUDIO_DIR_WSL}/{name}.wav"
    sysutil.ffmpeg_to_8k(src, dst)
    os.replace(raw, os.path.join(AUDIO_DIR_WIN, name + ".hifi.wav"))
    return final


async def synth(text, name):
    return await asyncio.to_thread(_synth, text, name)


def cache_name(text):
    import hashlib
    import json

    import pron
    import voice

    ya = {k: settings.get(k) for k in settings.YANDEX_TTS_KEYS}
    key = json.dumps(["numbers-v1", voice_lang(), voice.load(), ya, pron.load(), text], ensure_ascii=False, sort_keys=True)
    return "c-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def _synth_cached(text):
    name = cache_name(text)
    final = os.path.join(AUDIO_DIR_WIN, name + ".wav")
    if os.path.exists(final):
        os.utime(final, None)
        return name, True
    _synth(text, name)
    return name, False


async def synth_cached(text):
    return await asyncio.to_thread(_synth_cached, text)


def prune_cache(max_gb=2.0, max_age_days=60):
    now = time.time()
    files = []
    for f in os.listdir(AUDIO_DIR_WIN):
        if f.startswith("c-"):
            p = os.path.join(AUDIO_DIR_WIN, f)
            try:
                files.append((os.path.getmtime(p), os.path.getsize(p), p))
            except OSError:
                pass
    files.sort()
    total = sum(s for _, s, _ in files)
    removed = 0
    for mtime, size, p in files:
        if total <= max_gb * 1024**3 and now - mtime < max_age_days * 86400:
            break
        try:
            os.remove(p)
            total -= size
            removed += 1
        except OSError:
            pass
    return removed
