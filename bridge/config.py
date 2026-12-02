import glob
import os
import re
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def to_wsl(path):
    if os.name != "nt":
        return path
    path = os.path.abspath(path)
    m = re.match(r"^([A-Za-z]):[\\/](.*)$", path)
    if not m:
        return path.replace("\\", "/")
    return "/mnt/" + m.group(1).lower() + "/" + m.group(2).replace("\\", "/")


def _find_opencode_cli():
    env = os.environ.get("OPENCODE_CLI")
    if env:
        return env
    for name in ("opencode-cli", "opencode"):
        found = shutil.which(name)
        if found:
            return found
    appdata = os.environ.get("APPDATA", "")
    cands = sorted(glob.glob(os.path.join(appdata, "ai.opencode.desktop", "cli", "*", "opencode-cli.exe")))
    return cands[-1] if cands else "opencode"


def _read_ari_pass():
    if os.environ.get("ARI_PASS"):
        return os.environ["ARI_PASS"]
    path = os.path.join(ROOT, "config", "ari.conf")
    try:
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                if line.startswith("pass" + "word="):
                    return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


OPENCODE_CLI = _find_opencode_cli()
WORK_DIR = ROOT

ARI_URL = "http://127.0.0.1:8088"
ARI_USER = "opencode"
ARI_PASS = _read_ari_pass()
ARI_APP = "opencode"

PHONE_ENDPOINT = "PJSIP/1001"
AUDIO_DIR_WIN = os.environ.get("AUDIO_DIR") or os.path.join(ROOT, "audio")
LOG_FILE = os.environ.get("BRIDGE_LOG") or os.path.join(ROOT, "bridge.log")
AUDIO_DIR_WSL = to_wsl(AUDIO_DIR_WIN)

WHISPER_MODEL = "small"
DATA_DIR = os.environ.get("DATA_DIR") or os.path.join(ROOT, "bridge")
MODELS_DIR = os.environ.get("MODELS_DIR") or os.path.join(ROOT, "bridge", "models")
os.makedirs(DATA_DIR, exist_ok=True)
PIPER_VOICE = os.path.join(MODELS_DIR, "ru_RU-denis-medium.onnx")
PIPER_VOICE_EN = os.path.join(MODELS_DIR, "en_US-ryan-medium.onnx")
XTTS_URL = "http://127.0.0.1:8091/tts"

VOICE_HINT = (
    "Это голосовой запрос с телефона, его распознали автоматически, возможны неточности. "
    "Когда закончишь, ответь по-русски очень коротко, 1-3 предложения простым текстом, "
    "без markdown, кода и списков: результат будет озвучен по телефону.\n\nЗапрос: "
)
MAX_SPEECH_CHARS = 700

# Куда выводить результат: "pc" (динамики ПК), "phone" (обратный звонок), "both"
RESULT_OUTPUT = "phone"

# Как озвучивать названия папок проектов (имя папки -> произношение)
PROJECT_ALIASES = {}
