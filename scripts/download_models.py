"""Скачивает голосовые модели в bridge/models и bridge/rvc_work/assets/models.

Запуск из основного окружения:  bridge\\.venv\\Scripts\\python scripts\\download_models.py [--rvc]
Whisper скачивается сам при первом запуске моста.
"""
import argparse
import os
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELS = os.environ.get("MODELS_DIR") or os.path.join(ROOT, "bridge", "models")
RVC_ASSETS = os.path.join(ROOT, "bridge", "rvc_work", "assets", "models")

SILERO = ("https://models.silero.ai/models/tts/ru/v5_ru.pt", os.path.join(MODELS, "v5_ru.pt"))
SILERO_EN = ("https://models.silero.ai/models/tts/en/v3_en.pt", os.path.join(MODELS, "v3_en.pt"))
RVC_BASE = [
    ("https://huggingface.co/lj1995/VoiceConversionWebUI/resolve/main/rmvpe.pt", os.path.join(RVC_ASSETS, "rmvpe.pt")),
    ("https://huggingface.co/lj1995/VoiceConversionWebUI/resolve/main/hubert_base.pt", os.path.join(RVC_ASSETS, "contentvec_base.pt")),
]
RVC_VOICE_BASE = "https://huggingface.co/RVC-RU/glad-valakas-ru/resolve/main/"
RVC_VOICE = [
    (RVC_VOICE_BASE + "valakas-ru.pth", os.path.join(MODELS, "rvc", "valakas-ru.pth")),
    (RVC_VOICE_BASE + "added_IVF663_Flat_nprobe_1_valakas-ru_v2.index", os.path.join(MODELS, "rvc", "valakas-ru.index")),
]


def fetch(url, dst):
    if os.path.exists(dst) and os.path.getsize(dst) > 1024:
        print("уже есть:", os.path.relpath(dst, ROOT))
        return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    print("скачиваю:", url)
    tmp = dst + ".part"
    urllib.request.urlretrieve(url, tmp)
    os.replace(tmp, dst)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rvc", action="store_true", help="также скачать RVC (преобразование голоса; нужна видеокарта)")
    a = ap.parse_args()
    fetch(*SILERO)
    fetch(*SILERO_EN)
    if a.rvc:
        for u, d in RVC_BASE + RVC_VOICE:
            fetch(u, d)
        print("Голосовая модель RVC скачана с Hugging Face (RVC-RU/glad-valakas-ru): проверьте её лицензию и права на голос.")
    print("Готово. Русский голос Piper для запасного режима: python -m piper.download_voices ru_RU-denis-medium --data-dir bridge/models")


if __name__ == "__main__":
    main()
