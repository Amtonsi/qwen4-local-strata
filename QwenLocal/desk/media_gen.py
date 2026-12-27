"""Local SD-Turbo image and Wan 2.1 video inference via stable-diffusion.cpp."""

import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import uuid


APP = Path(__file__).resolve().parents[1]
MODELS = APP / "media-models"
_lock = threading.Lock()
_log = logging.getLogger(__name__)
_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)


def _check_cancel(cancelled):
    if cancelled and cancelled():
        raise InterruptedError("Генерация отменена.")


def _ffmpeg():
    local = sorted((APP / "packages" / "imageio_ffmpeg" / "binaries").glob("ffmpeg*.exe"))
    path = str(local[-1]) if local else shutil.which("ffmpeg")
    if not path:
        raise FileNotFoundError("Для сохранения MP4 требуется локальный FFmpeg.")
    return path


def _device(exe):
    info = subprocess.run([str(exe), "--list-devices"], cwd=exe.parent,
                          creationflags=_flags, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=45)
    if info.returncode:
        raise RuntimeError("Не удалось получить список устройств stable-diffusion.cpp.")
    for line in info.stdout.decode("utf8", "replace").splitlines():
        match = re.match(r"\s*(Vulkan\d+)\s+.*?(?:NVIDIA|GeForce)", line, re.I)
        if match:
            return match.group(1)
    raise RuntimeError("stable-diffusion.cpp не обнаружил видеокарту NVIDIA Vulkan.")


def _run(args, cwd, log_path, cancelled):
    _check_cancel(cancelled)
    with log_path.open("wb") as out:
        process = subprocess.Popen([str(a) for a in args], cwd=cwd, stdin=subprocess.DEVNULL,
                                   stdout=out, stderr=subprocess.STDOUT, creationflags=_flags)
        try:
            while process.poll() is None:
                _check_cancel(cancelled)
                try:
                    process.wait(timeout=0.3)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    _check_cancel(cancelled)
    if process.returncode:
        with log_path.open("rb") as f:
            f.seek(max(0, log_path.stat().st_size - 8000))
            last = f.read().decode("utf8", "replace")
        errors = [line.strip() for line in last.splitlines()
                  if re.search(r"\b(error|failed|fatal|exception|invalid|unsupported|out of memory)\b", line, re.I)]
        reason = "; ".join(errors[-2:])[:650]
        raise RuntimeError(f"{Path(args[0]).name} завершился с кодом {process.returncode}. {reason}".strip())


def _encode_video(ffmpeg, source, destination, cancelled):
    # The model writes full-range MJPEG. Explicitly remap luma before tagging
    # the H.264 stream, so decoders agree on black/white levels.
    _run([ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", source, "-an",
          "-vf", "scale=in_range=auto:out_range=tv,format=yuv420p", "-color_range", "tv",
          "-map_metadata", "-1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
          "-preset", "veryfast", "-threads", "2", "-movflags", "+faststart", destination],
         destination.parent, destination.parent / "encode.log", cancelled)


def generate(kind: str, prompt: str, output_dir: Path, cancelled=None, init_image=None, strength=.55) -> Path:
    """Return the finished PNG or browser-compatible H.264 MP4. Prompt is English."""
    if kind not in ("image", "video") or not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Нужны тип image или video и непустое описание.")
    if init_image is not None:
        init_image = Path(init_image).resolve(strict=True)
    _check_cancel(cancelled)
    exe = next((APP / "sd-runtime").rglob("sd-cli.exe"), None)
    if exe is None:
        raise FileNotFoundError("Не найден локальный sd-cli.exe.")
    required = ["sd-turbo.gguf"] if kind == "image" else ["wan.gguf", "wan-vae.safetensors", "umt5.gguf"]
    for filename in required:
        if not (MODELS / filename).is_file():
            raise FileNotFoundError(f"Не найдена модель {filename}.")
    ffmpeg = _ffmpeg() if kind == "video" else None
    while not _lock.acquire(timeout=0.3):
        _check_cancel(cancelled)
    try:
        _check_cancel(cancelled)
        device = _device(exe)
        output_dir = Path(output_dir).resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".generation-", dir=output_dir) as temp:
            folder = Path(temp)
            raw = folder / ("render.png" if kind == "image" else "render.avi")
            command = [exe, "-p", prompt.strip(), "-t", "4", "-s", "-1", "--mmap",
                       "--backend", device, "--max-vram", f"{device}=3.0", "-o", raw]
            if kind == "image":
                width=height=512
                steps=4
                if init_image is not None:
                    from PIL import Image
                    with Image.open(init_image) as source:
                        factor=512/max(source.size)
                        width=max(64,round(source.width*factor/64)*64)
                        height=max(64,round(source.height*factor/64)*64)
                    steps=8
                command += ["-M", "img_gen", "-m", MODELS / required[0], "-W", str(width), "-H", str(height),
                            "--cfg-scale", "1", "--steps", str(steps), "--sampling-method", "euler_a"]
                if init_image is not None:
                    command += ["--init-img", str(init_image), "--strength", str(strength)]
            else:
                command += ["-M", "vid_gen", "--diffusion-model", MODELS / required[0], "--vae", MODELS / required[1],
                            "--t5xxl", MODELS / required[2], "-W", "384", "-H", "256", "--video-frames", "17",
                            "--fps", "8", "--cfg-scale", "5", "--steps", "10", "--sampling-method", "euler",
                            "--flow-shift", "3.0", "--vae-tiling", "--diffusion-fa",
                            "-n", "motionless, frozen, blurry, deformed, low detail, subtitles, watermark"]
            _log.info("Local media generation: %s on %s", kind, device)
            _run(command, exe.parent, folder / "inference.log", cancelled)
            if not raw.is_file() or raw.stat().st_size < 128:
                raise RuntimeError("Модель не создала медиафайл.")
            ready = raw
            if kind == "video":
                ready = folder / "render.mp4"
                _encode_video(ffmpeg, raw, ready, cancelled)
            _check_cancel(cancelled)
            result = output_dir / f"{kind}-{uuid.uuid4().hex}{ready.suffix}"
            ready.replace(result)
            return result
    finally:
        _lock.release()
