import argparse
import json
from pathlib import Path
import subprocess
import time
import urllib.error

from verify_runtime import (
    BELOW_NORMAL_PRIORITY_CLASS,
    CREATE_NO_WINDOW,
    MODEL,
    MODEL_DIR,
    RUNTIME,
    available_ram,
    call,
    completion,
    stop,
    vram_free,
)

WORK = Path(__file__).resolve().parent
DFLASH2 = MODEL_DIR / "Qwen4-35B-A3B-Dflash2-Q8_0.gguf"
MTP = MODEL_DIR / "mtp-Qwen4-35B-A3B-Uncensored-Q4_K_M.gguf"
PROMPT = "Объясни подробно, как локальная языковая модель обрабатывает запрос. Приведи 8 этапов с пояснениями и практическими примерами."


def run(options):
    runtime = RUNTIME if options.backend == "vulkan" else WORK / "staging" / "cuda-runtime"
    device = "Vulkan1" if options.backend == "vulkan" else "CUDA0"
    report = {
        "name": options.name,
        "backend": options.backend,
        "draft": options.draft,
        "cache_mib": options.cache,
        "threads": options.threads,
        "draft_n_max": options.nmax,
        "cpu_moe_count": options.cpu_moe_count,
        "cleanup": "pending",
        "ram_before_gb": available_ram(),
        "vram_before": vram_free(),
        "runs": [],
    }
    args = [
        str(runtime / "llama-server.exe"), "-m", str(MODEL),
        "--alias", "Qwen4-35B-A3B-Uncensored", "--host", "127.0.0.1", "--port", "18382",
        "--device", device, "--fit", "off", "--n-gpu-layers", "all",
        "--ctx-size", "2048", "--threads", str(options.threads),
        "--threads-batch", str(options.threads), "--parallel", "1",
        "--poll", "0", "--poll-batch", "0", "--batch-size", "256", "--ubatch-size", "128",
        "--reasoning", "off", "--cache-ram", "128", "--cache-type-k", "q8_0", "--cache-type-v", "q8_0",
        "--load-mode", "mmap", "--lazy-mode", "on", "--no-warmup",
        "--offline", "--no-ui", "--cors-origins", "localhost", "-fa", "on",
        "-ot", "per_layer_token_embd=CPU",
    ]
    if options.cpu_moe_count == "all":
        args += ["--cpu-moe"]
    else:
        args += ["--n-cpu-moe", options.cpu_moe_count]
    if options.cache:
        args += ["--moe-cache-mib", str(options.cache), "--moe-cache-cpu-share", "0.99"]
    if options.draft == "dflash2":
        args += [
            "-md", str(DFLASH2), "--spec-type", "draft-dflash2",
            "--spec-draft-n-max", str(options.nmax), "--spec-draft-device", device,
            "--spec-draft-ngl", "all", "--spec-draft-n-ubatch", "128",
        ]
    elif options.draft == "mtp":
        args += [
            "-md", str(MTP), "--spec-type", "draft-mtp",
            "--spec-draft-n-max", str(options.nmax), "--spec-draft-device", device,
            "--spec-draft-ngl", "all", "--spec-draft-n-ubatch", "128",
        ]
    log_path = WORK / f"speed-{options.name}.log"
    process = None
    try:
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                args, cwd=runtime, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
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
        for index in range(2):
            text, metrics = completion([{"role": "user", "content": PROMPT}], max_tokens=options.tokens)
            run_report = {
                "pass": "cold" if index == 0 else "warm",
                "text_ok": bool(text.strip()),
                "response": text,
                **metrics,
                "ram_after_gb": available_ram(),
                "vram_after": vram_free(),
            }
            if not run_report["text_ok"]:
                raise RuntimeError("Empty model response")
            report["runs"].append(run_report)
    except Exception as error:
        report["error"] = str(error)
    finally:
        stop(process)
        report["cleanup"] = "stopped"
        report["ram_cleanup_gb"] = available_ram()

    (WORK / f"speed-{options.name}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    combined_path = WORK / "speed-report.json"
    combined = json.loads(combined_path.read_text(encoding="utf-8")) if combined_path.exists() else {}
    combined[options.name] = report
    combined_path.write_text(json.dumps(combined, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if "error" in report:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    parser.add_argument("--backend", choices=["vulkan", "cuda"], default="vulkan")
    parser.add_argument("--draft", choices=["dflash2", "mtp", "none"], default="dflash2")
    parser.add_argument("--cache", type=int, default=512)
    parser.add_argument("--cpu-moe-count", choices=["all", "39", "38", "37", "36"], default="all")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--nmax", type=int, default=3)
    parser.add_argument("--tokens", type=int, default=128)
    options = parser.parse_args()
    run(options)
