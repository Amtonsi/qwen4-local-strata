import argparse
import base64
import ctypes
import json
from pathlib import Path
import subprocess
import time
import urllib.error
import urllib.request

from PIL import Image

WORK = Path(__file__).resolve().parent
APP = WORK.parent / "QwenLocal"
MODEL_DIR = APP / "models" / "Qwen4-OpenUncensored"
RUNTIME = WORK / "staging" / "runtime"
MODEL = MODEL_DIR / "Qwen4-35B-A3B-Uncensored-Q4_K_M.gguf"
PROJECTOR = MODEL_DIR / "mmproj-Qwen4-35B-A3B-Uncensored-BF16.gguf"
MTP = MODEL_DIR / "mtp-Qwen4-35B-A3B-Uncensored-Q4_K_M.gguf"
BASE = "http://127.0.0.1:18382"
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
CREATE_NO_WINDOW = 0x08000000
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000


def available_ram():
    class Status(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_uint32),
            ("dwMemoryLoad", ctypes.c_uint32),
            ("total", ctypes.c_uint64),
            ("available", ctypes.c_uint64),
            ("page", ctypes.c_uint64),
            ("freepage", ctypes.c_uint64),
            ("virtual", ctypes.c_uint64),
            ("freevirtual", ctypes.c_uint64),
            ("extended", ctypes.c_uint64),
        ]

    status = Status()
    status.dwLength = ctypes.sizeof(status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return round(status.available / 1024**3, 2)


def vram_free():
    result = subprocess.run(
        ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=15,
        check=False,
    )
    if result.returncode:
        return "unavailable"
    return result.stdout.strip() + " MiB"


def request(path, body=None, timeout=30):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, headers={"Content-Type": "application/json"}
    )
    return HTTP.open(req, timeout=timeout)


def call(path, body=None, timeout=30):
    with request(path, body, timeout) as response:
        return json.load(response)


def completion(messages, max_tokens=48):
    started = time.monotonic()
    result = call(
        "/v1/chat/completions",
        {
            "model": "Qwen4-35B-A3B-Uncensored",
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0.2,
            "stream": False,
            "chat_template_kwargs": {"enable_thinking": False},
        },
        timeout=600,
    )
    elapsed = time.monotonic() - started
    content = result["choices"][0]["message"].get("content") or ""
    timings = result.get("timings", {})
    prompt_tps = None
    eval_tps = None
    if timings.get("prompt_ms"):
        prompt_tps = timings.get("prompt_n", 0) * 1000 / timings["prompt_ms"]
    if timings.get("predicted_ms"):
        eval_tps = timings.get("predicted_n", 0) * 1000 / timings["predicted_ms"]
    return content, {
        "elapsed_seconds": round(elapsed, 3),
        "timings": timings,
        "prompt_tps": round(prompt_tps, 3) if prompt_tps is not None else None,
        "eval_tps": round(eval_tps, 3) if eval_tps is not None else None,
    }


def test_image():
    path = WORK / "vision-fixture.png"
    image = Image.new("RGB", (256, 256), "red")
    image.paste((0, 0, 255), (128, 0, 256, 256))
    image.save(path)
    return base64.b64encode(path.read_bytes()).decode("ascii")


def stop(process):
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(20)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(20)


def run(mode, context, kv_q8=False, fit_target=768):
    report = {
        "mode": mode,
        "context": context,
        "kv_q8": kv_q8,
        "fit_target": fit_target,
        "cleanup": "pending",
        "text_ok": False,
        "vision_ok": False,
        "ram_before_gb": available_ram(),
        "vram_before": vram_free(),
    }
    args = [
        str(RUNTIME / "llama-server.exe"),
        "-m",
        str(MODEL),
        "--alias",
        "Qwen4-35B-A3B-Uncensored",
        "--host",
        "127.0.0.1",
        "--port",
        "18382",
        "--device",
        "Vulkan1",
        "--fit",
        "on",
        "--fit-target",
        str(fit_target),
        "--ctx-size",
        str(context),
        "--threads",
        "4",
        "--threads-batch",
        "5",
        "--parallel",
        "1",
        "--poll",
        "0",
        "--poll-batch",
        "0",
        "--batch-size",
        "256",
        "--ubatch-size",
        "128",
        "--reasoning",
        "off",
        "--cache-ram",
        "128",
        "--load-mode",
        "mmap",
        "--lazy-mode",
        "on",
        "--cpu-moe",
        "--no-warmup",
        "--offline",
        "--no-ui",
        "--cors-origins",
        "localhost",
        "--mmproj",
        str(PROJECTOR),
        "--no-mmproj-offload",
        "--image-max-tokens",
        "512",
    ]
    if mode == "mtp":
        args += ["-md", str(MTP), "--spec-type", "draft-mtp", "--spec-draft-n-max", "3"]
    if kv_q8:
        args += ["--cache-type-k", "q8_0", "--cache-type-v", "q8_0"]
    log_path = WORK / f"runtime-{mode}.log"
    process = None
    try:
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                args,
                cwd=RUNTIME,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                creationflags=CREATE_NO_WINDOW | BELOW_NORMAL_PRIORITY_CLASS,
            )
            deadline = time.monotonic() + 600
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    tail = log_path.read_text(encoding="utf-8", errors="replace")[-12000:]
                    raise RuntimeError(f"llama-server exited with {process.returncode}:\n{tail}")
                try:
                    if call("/health", timeout=2).get("status") == "ok":
                        break
                except (OSError, urllib.error.URLError):
                    pass
                time.sleep(1)
            else:
                raise TimeoutError("Qwen4 load exceeded 600 seconds")

        report["ram_loaded_gb"] = available_ram()
        report["vram_loaded"] = vram_free()
        text, text_metrics = completion(
            [
                {
                    "role": "user",
                    "content": "Ответь одним коротким предложением: что такое локальная языковая модель?",
                }
            ]
        )
        report["text_response"] = text
        report["text_ok"] = bool(text.strip()) and any(
            "а" <= char.lower() <= "я" or char.lower() == "ё" for char in text
        )
        report.update(text_metrics)
        encoded = test_image()
        vision, vision_metrics = completion(
            [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Какие два цвета видны слева и справа? Ответь кратко."},
                        {
                            "type": "image_url",
                            "image_url": {"url": "data:image/png;base64," + encoded},
                        },
                    ],
                }
            ],
            max_tokens=32,
        )
        report["vision_response"] = vision
        folded = vision.casefold()
        report["vision_ok"] = "крас" in folded and "син" in folded
        report["vision_metrics"] = vision_metrics
        report["ram_after_gb"] = available_ram()
        report["vram_after"] = vram_free()
        if not report["text_ok"]:
            raise RuntimeError("Russian text response check failed")
        if not report["vision_ok"]:
            raise RuntimeError("Vision color check failed")
    except Exception as error:
        report["error"] = str(error)
    finally:
        stop(process)
        report["cleanup"] = "stopped"
        report["ram_cleanup_gb"] = available_ram()

    (WORK / f"runtime-{mode}-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    combined_path = WORK / "runtime-report.json"
    combined = {}
    if combined_path.exists():
        combined = json.loads(combined_path.read_text(encoding="utf-8"))
    combined[mode] = report
    if "base" in combined and "mtp" in combined:
        base = combined["base"]
        mtp = combined["mtp"]
        combined["selected_mtp"] = bool(
            mtp.get("text_ok")
            and mtp.get("vision_ok")
            and mtp.get("eval_tps") is not None
            and base.get("eval_tps") is not None
            and mtp["eval_tps"] >= base["eval_tps"]
        )
    else:
        combined["selected_mtp"] = None
    combined_path.write_text(
        json.dumps(combined, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if "error" in report:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["base", "mtp", "optimized"], required=True)
    parser.add_argument("--context", type=int, default=4096)
    parser.add_argument("--kv-q8", action="store_true")
    parser.add_argument("--fit-target", type=int, default=768)
    options = parser.parse_args()
    run(options.mode, options.context, options.kv_q8, options.fit_target)
