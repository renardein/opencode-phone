"""Запуск системных команд: через WSL на Windows, напрямую на Linux."""
import os
import subprocess

import settings

IS_WINDOWS = os.name == "nt"


def _prefix():
    if IS_WINDOWS:
        return ["wsl", "-d", settings.get("wsl_distro"), "-u", "root"]
    return []


def run(args, timeout=30):
    return subprocess.run(
        _prefix() + list(args),
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
    )


def asterisk_cli(command, timeout=20):
    return run(["asterisk", "-rx", command], timeout=timeout)


def ffmpeg_to_8k(src, dst):
    """Перекодирует src в WAV 8 кГц моно 16 бит для телефонии. Пути в формате ОС, где запущен Asterisk."""
    p = run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-ar", "8000", "-ac", "1", "-c:a", "pcm_s16le", dst],
        timeout=120,
    )
    if p.returncode != 0:
        raise RuntimeError("ffmpeg: " + (p.stderr or p.stdout)[:200])
