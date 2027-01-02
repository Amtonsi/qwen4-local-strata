"""Measure actual user-visible content after an explicit unload on a local Strata instance."""
import argparse
import json
import time
import urllib.request

http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
base = "http://127.0.0.1:18080"


def call(path, data=None):
    req = urllib.request.Request(base + path,
        json.dumps(data).encode() if data is not None else None,
        headers={"Content-Type": "application/json"})
    return http.open(req, timeout=270)


def request(path, data=None):
    with call(path, data) as response:
        return json.load(response)


def measure(key, question):
    data = dict(model=key, messages=[dict(role="user", content=question)],
                temperature=0, reasoning_effort="none", max_tokens=24, stream=True)
    start = time.perf_counter()
    first = None
    chunks = []
    with call("/v1/chat/completions", data) as response:
        for line in response:
            if not line.startswith(b"data:"):
                continue
            raw = line[5:].strip()
            if raw == b"[DONE]":
                break
            if not raw:
                continue
            event = json.loads(raw)
            if "error" in event:
                raise RuntimeError("Generation failed")
            for choice in event.get("choices", []):
                text = choice.get("delta", {}).get("content") or ""
                if text.strip() and first is None:
                    first = time.perf_counter() - start
                chunks.append(text)
    if first is None:
        raise RuntimeError("No visible text received")
    return dict(first_s=round(first, 3), total_s=round(time.perf_counter()-start, 3),
                answer="".join(chunks).strip())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unload", action="store_true", required=True,
                        help="Unload the current idle model before and after testing")
    parser.add_argument("--prepare", action="store_true",
                        help="Measure preparation separately before sending a question")
    args = parser.parse_args()
    h = request("/health")
    if h.get("service") != "llama.cpp CUDA" or h.get("busy") or h["status"] not in ("ok", "unloaded"):
        raise RuntimeError("Expected idle Strata")
    key = h["model_id"]
    model = {"model": key}
    if h["loaded"]:
        request("/api/models/unload", model)
    if request("/health")["loaded"]:
        raise RuntimeError("Expected unloaded model")
    try:
        row = {"model": key, "vmware": h.get("memory_policy", {}).get("vmware")}
        start = time.perf_counter()
        if args.prepare:
            result = request("/api/models/prepare", {})
            if not result.get("ok"):
                raise RuntimeError("Preparation declined")
            while not request("/health")["loaded"]:
                if time.perf_counter()-start > 250:
                    raise TimeoutError("Model not ready")
                time.sleep(.1)
            row["prefix_tokens"] = result.get("prefix_tokens", 0)
            row["prepare_s"] = round(time.perf_counter()-start, 3)
        mode = "prepared" if args.prepare else "unloaded"
        row[mode] = measure(key, "Вычисли 37 плюс 5. Ответь только числом.")
        row["elapsed_s"] = round(time.perf_counter()-start, 3)
        ready = request("/health")
        if ready.get("startup"):
            row.update(startup=ready["startup"], compute=ready.get("compute"))
        row["resident"] = measure(key, "Вычисли 31 плюс 8. Ответь только числом.")
        print(json.dumps(row, ensure_ascii=False), flush=True)
        if row[mode]["answer"] != "42" or row["resident"]["answer"] != "39":
            raise RuntimeError("Unexpected answers; check the benchmark manually")
    finally:
        h = request("/health")
        if h["model_id"] == key and not h["busy"] and h["loaded"]:
            request("/api/models/unload", model)


if __name__ == "__main__":
    main()
