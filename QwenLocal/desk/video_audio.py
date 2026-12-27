"""Offline CPU speech recognition for a video attachment or selected time interval."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import threading
import wave

from vision_io import _VIDEO_FORMATS, _label_time, video_source, video_window


_RUNTIME = Path(__file__).resolve().parents[1] / "speech-runtime"
_ASR_LOCK = threading.Lock()


def _intervals(duration, start):
    if start is not None:
        return [video_window(duration, start)], "Выбранный интервал"
    if duration is None:
        return [(0, 180)], "Длительность неизвестна. Проверены первые 3 минуты"
    if duration <= 180:
        return [(0, duration)], "Проверена вся звуковая дорожка"
    # Cap CPU work at three minutes regardless of the source video length.
    windows = []
    for i in range(4):
        left = (duration - 45) * i / 3
        windows.append((left, left + 45))
    return windows, "Выборочная проверка речи: четыре интервала по 45 секунд"


def _has_signal(path):
    with wave.open(str(path), "rb") as wav:
        while samples := wav.readframes(16000):
            if any(samples):
                return True
    return False


def _recognize(wav, folder, left, right, flags, language):
    exe, model, vad = (_RUNTIME / filename for filename in
                       ("whisper-cli.exe", "ggml-base.bin", "ggml-silero-v6.2.0.bin"))
    if not all(file.is_file() for file in (exe, model, vad)):
        raise RuntimeError("Не установлен локальный модуль распознавания речи Whisper.")
    output = folder / "speech"
    result_file = output.with_suffix(".json")
    result_file.unlink(missing_ok=True)
    proc = subprocess.run([
        str(exe), "-m", str(model), "-f", str(wav), "-ng", "-t", "3", "-l", language,
        "-bs", "1", "-bo", "1", "-nf", "-sns", "--vad", "-vm", str(vad),
        "-oj", "-of", str(output),
    ], stdin=subprocess.DEVNULL, capture_output=True, timeout=max(60, (right-left)*2+40),
       cwd=_RUNTIME, creationflags=flags)
    if proc.returncode or not result_file.exists():
        raise RuntimeError("Локальный Whisper не смог распознать выбранный фрагмент.")
    result = json.loads(result_file.read_text(encoding="utf-8-sig"))
    segments = []
    detected = result.get("result", {}).get("language", "")
    for segment in result.get("transcription", []):
        text = " ".join(segment["text"].split())
        if not text or text == "[BLANK_AUDIO]":
            continue
        begin = min(right, max(left, left + segment["offsets"]["from"] / 1000))
        end = min(right, max(begin, left + segment["offsets"]["to"] / 1000))
        label = f"Речь {_label_time(begin)}–{_label_time(end)}"
        if detected:
            label += f" ({detected})"
        segments.append({"label": label, "text": text})
    return segments


def transcribe_video(name: str, data: bytes, start_seconds: float | None = None,
                     language: str = "auto") -> tuple[list[dict[str, str]], str]:
    """Return timestamped speech and the precise coverage of this local transcription."""
    suffix = Path(name).suffix.lower()
    if suffix not in _VIDEO_FORMATS:
        raise ValueError("Для распознавания речи выберите поддерживаемое видео.")
    if language not in ("auto", "ru", "en"):
        raise ValueError("Для речи доступны автоопределение, русский и английский языки.")
    with video_source(data, suffix) as (base, path, duration, _, _, has_audio, flags):
        windows, coverage = _intervals(duration, start_seconds)
        if not has_audio:
            return [], "Звуковой дорожки нет."
        ranges = ", ".join(f"{_label_time(a)}–{_label_time(b)}" for a, b in windows)
        wav = path.parent / "audio.wav"
        segments = []
        with _ASR_LOCK:
            for left, right in windows:
                # FFmpeg rebases timestamps around the seek target. Preserve delayed audio
                # and gaps so Whisper timestamps stay aligned with the original video.
                proc = subprocess.run([
                    *base, "-ss", f"{left:.6f}", "-i", str(path), "-map", "0:a:0", "-vn", "-sn", "-dn",
                    "-t", f"{right-left:.6f}", "-ac", "1", "-af", "aresample=16000:async=1:first_pts=0",
                    "-c:a", "pcm_s16le", "-threads", "1", "-y", str(wav),
                ], stdin=subprocess.DEVNULL, capture_output=True, timeout=70, creationflags=flags)
                if proc.returncode:
                    raise ValueError("FFmpeg не смог декодировать первую звуковую дорожку.")
                if _has_signal(wav):
                    segments.extend(_recognize(wav, path.parent, left, right, flags, language))
        status = "Речь распознана локально." if segments else "В проверенных интервалах речь не распознана."
        return segments, f"{coverage} ({ranges}). {status}"


def analyze_video_audio(name: str, data: bytes, start_seconds: float | None = None) -> list[dict[str, str]]:
    return transcribe_video(name, data, start_seconds)[0]
