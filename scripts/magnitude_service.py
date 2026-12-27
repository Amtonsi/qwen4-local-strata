"""Preload the selected Strata model via the existing Windows Startup shortcut."""
import json
from pathlib import Path
import time
import urllib.request
http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
url = "http://127.0.0.1:18080"

def main():
    for _ in range(120):
        try:
            with http.open(url+"/health",timeout=2) as response:
                state=json.load(response)
        except (OSError,ValueError):
            time.sleep(1)
            continue
        if state.get("service")!="llama.cpp CUDA" or state["status"]!="unloaded":
            return
        request=urllib.request.Request(url+"/api/models/load",data=b"{}",headers={"Content-Type":"application/json"})
        with http.open(request,timeout=260) as response:
            return json.load(response)
    raise TimeoutError("Strata не запустилась")

if __name__=="__main__":
    try:
        main()
    except Exception as error:
        Path("F:/LocalAI/qwen4-upgrade/preload-error.log").write_text(str(error),encoding="utf8")
        raise
