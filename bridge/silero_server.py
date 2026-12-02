import asyncio
import io
import json
import os
import re
import uuid
import wave

import numpy as np
import soundfile as sf
import torch
from aiohttp import web

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("DATA_DIR") or HERE
MODELS = os.environ.get("MODELS_DIR") or os.path.join(HERE, "models")
MODEL = os.path.join(MODELS, "v5_ru.pt")
SPEAKER = os.environ.get("SILERO_SPEAKER", "aidar")
MODEL_EN = os.path.join(MODELS, "v3_en.pt")
MODEL_EN_URL = "https://models.silero.ai/models/tts/en/v3_en.pt"
SPEAKER_EN = os.environ.get("SILERO_SPEAKER_EN", "en_0")
RATE = int(os.environ.get("SILERO_RATE", "24000"))
PORT = int(os.environ.get("XTTS_PORT", "8091"))

USE_RVC = os.environ.get("USE_RVC", "1") == "1"
RVC_PTH = os.path.join(MODELS, "rvc", "valakas-ru.pth")
RVC_IDX = os.path.join(MODELS, "rvc", "valakas-ru.index")
RVC_PITCH = int(os.environ.get("RVC_PITCH", "-2"))
RVC_INDEX_RATE = float(os.environ.get("RVC_INDEX_RATE", "0.5"))
RVC_WORK = os.path.join(HERE, "rvc_work")
TMP = os.path.join(RVC_WORK, "tmp")
os.makedirs(TMP, exist_ok=True)

HAS_GPU = torch.cuda.is_available()
device = "cuda" if HAS_GPU else "cpu"
print("loading Silero v5_ru on", device, flush=True)
imp = torch.package.PackageImporter(MODEL)
model = imp.load_pickle("tts_models", "model")
try:
    model.to(torch.device(device))
except Exception as e:
    print("GPU unusable for Silero, falling back to CPU:", repr(e), flush=True)
    HAS_GPU, device = False, "cpu"
    model.to(torch.device("cpu"))
SPEAKERS = list(getattr(model, "speakers", []))

RVC_ON_CPU = os.environ.get("RVC_ON_CPU", "0") == "1"
rvc = None
rvc_note = ""
if USE_RVC and not HAS_GPU and not RVC_ON_CPU:
    rvc_note = "RVC disabled: no GPU (too slow on CPU; RVC_ON_CPU=1 forces it)"
    print(rvc_note, flush=True)
elif USE_RVC:
    try:
        os.chdir(RVC_WORK)
        from rvc import Config, RVClass

        print("loading RVC voice model on", device, flush=True)
        rvc = RVClass(config=Config(embedder_model="contentvec_base", f0_method="rmvpe"), pth_path=RVC_PTH)
    except Exception as e:
        rvc = None
        rvc_note = "RVC failed to load: " + str(e)[:150]
        print(rvc_note, flush=True)

lock = asyncio.Lock()
model_en = None
en_error = ""


def get_model_en():
    """Английская модель Silero: скачивается при первой необходимости и держится в памяти."""
    global model_en, en_error
    if model_en is None:
        if not os.path.exists(MODEL_EN):
            import urllib.request

            print("downloading Silero English model", flush=True)
            tmp = MODEL_EN + ".part"
            urllib.request.urlretrieve(MODEL_EN_URL, tmp)
            os.replace(tmp, MODEL_EN)
        m = torch.package.PackageImporter(MODEL_EN).load_pickle("tts_models", "model")
        m.to(torch.device(device))
        model_en = m
        print("Silero English model loaded", flush=True)
    return model_en


VOICE_JSON = os.path.join(DATA, "voice.json")


def voice_defaults():
    try:
        with open(VOICE_JSON, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def chunks(text, limit=280):
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    cur, out = "", []
    for p in parts:
        if cur and len(cur) + len(p) + 1 > limit:
            out.append(cur)
            cur = p
        else:
            cur = (cur + " " + p).strip()
    if cur:
        out.append(cur)
    return out


def convert(audio, sr, index_rate=None, pitch=None):
    uid = uuid.uuid4().hex[:8]
    tin = os.path.join(TMP, uid + "_in.wav")
    tout = os.path.join(TMP, uid + "_out.wav")
    try:
        sf.write(tin, audio, sr)
        rvc.run(
            input_path=tin,
            output_path=tout,
            pitch=RVC_PITCH if pitch is None else int(pitch),
            index_path=RVC_IDX,
            index_rate=RVC_INDEX_RATE if index_rate is None else index_rate,
            protect=0.4,
        )
        out, out_sr = sf.read(tout, dtype="float32")
        if out.ndim > 1:
            out = out.mean(axis=1)
        return out, out_sr
    finally:
        for p in (tin, tout):
            if os.path.exists(p):
                os.remove(p)


def synth_en(text, speaker=None):
    m = get_model_en()
    gap = np.zeros(int(RATE * 0.18), dtype=np.float32)
    pieces = []
    for c in chunks(text):
        a = m.apply_tts(text=c, speaker=speaker or SPEAKER_EN, sample_rate=RATE)
        pieces += [a.cpu().numpy().astype(np.float32), gap]
    pcm = (np.clip(np.concatenate(pieces), -1, 1) * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


def synth(text, speaker=None, use_rvc=True, index_rate=None, pitch=None):
    gap = np.zeros(int(RATE * 0.18), dtype=np.float32)
    pieces = []
    for c in chunks(text):
        a = model.apply_tts(text=c, speaker=speaker or SPEAKER, sample_rate=RATE, put_accent=True, put_yo=True)
        pieces += [a.cpu().numpy().astype(np.float32), gap]
    audio = np.concatenate(pieces)
    sr = RATE
    if rvc is not None and use_rvc:
        try:
            audio, sr = convert(audio, sr, index_rate, pitch)
        except Exception as e:
            print("RVC failed, using plain Silero voice:", repr(e), flush=True)
    pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


async def handle(request):
    body = await request.json()
    text = body.get("text", "").strip()
    if not text:
        return web.json_response({"error": "empty"}, status=400)
    v = voice_defaults()
    if body.get("lang") == "en":
        speaker = body.get("speaker") or v.get("speaker_en")
        async with lock:
            try:
                data = await asyncio.to_thread(synth_en, text, speaker)
            except Exception as e:
                return web.json_response({"error": "english voice: " + str(e)[:200]}, status=500)
        return web.Response(body=data, content_type="audio/wav")
    speaker = body.get("speaker") or v.get("speaker")
    use_rvc = body.get("rvc", v.get("rvc", True))
    index_rate = body.get("index_rate", v.get("index_rate"))
    pitch = body.get("pitch", v.get("pitch"))
    async with lock:
        data = await asyncio.to_thread(synth, text, speaker, use_rvc, index_rate, pitch)
    return web.Response(body=data, content_type="audio/wav")


async def health(request):
    return web.json_response(
        {
            "ok": True,
            "engine": "silero" + ("+rvc" if rvc else ""),
            "device": device,
            "gpu": HAS_GPU,
            "rvc": rvc is not None,
            "rvc_note": rvc_note,
            "speaker": SPEAKER,
            "pitch": RVC_PITCH,
        }
    )


async def speakers(request):
    if request.query.get("lang") == "en":
        try:
            m = await asyncio.to_thread(get_model_en)
            return web.json_response(list(getattr(m, "speakers", [])))
        except Exception:
            return web.json_response([])
    return web.json_response(SPEAKERS)


app = web.Application()
app.add_routes([web.post("/tts", handle), web.get("/health", health), web.get("/speakers", speakers)])
print("ready on", PORT, flush=True)
web.run_app(app, host="127.0.0.1", port=PORT, print=None)
