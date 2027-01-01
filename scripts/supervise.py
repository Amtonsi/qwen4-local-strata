"""Single Windows session supervisor for the local bridge, including sign-in preload."""
import json
import logging
from logging.handlers import RotatingFileHandler
import msvcrt
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT/"qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64"
sys.path.insert(0,str(APP))
from serve.gpu_monitor import sample, policy

HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
URL = "http://127.0.0.1:18080"
CONFIG = ROOT/"config"
STOP = CONFIG/"stop-service.local.flag"

def running():
    try:
        with socket.create_connection(("127.0.0.1",18080),timeout=.5):
            return True
    except OSError:
        return False

def health():
    with HTTP.open(URL+"/health",timeout=3) as r:
        data=json.load(r)
    if data.get("service")!="llama.cpp CUDA":
        raise RuntimeError("Different service on port 18080")
    return data

def warm():
    if (CONFIG/"no-preload.local.flag").exists():
        return
    h=health()
    if h.get("busy") or h.get("status")!="unloaded":
        return
    if h.get("memory_policy", {}).get("vmware"):
        logging.info("Preload deferred until first request (VMware running)")
        return
    if policy(sample())=="cooling":
        logging.info("Preload deferred until first request (GPU busy)")
        return
    with HTTP.open(urllib.request.Request(URL+"/api/models/load",data=b"{}",
                   headers={"Content-Type":"application/json"}),timeout=265) as r:
        json.load(r)
    logging.info("Preloaded %s",h['model_id'])

def main():
    CONFIG.mkdir(exist_ok=True)
    with (CONFIG/"supervisor.lock").open('a+b') as lock:
        try:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            return
        logging.basicConfig(level=logging.INFO,format="%(asctime)s %(message)s",
            handlers=[RotatingFileHandler(CONFIG/"supervisor.log",maxBytes=262144,backupCount=2)])
        if STOP.exists() or running():
            return
        env=dict(os.environ, STRATA_CONFIG_HOME=str(CONFIG),STRATA_BACKEND='shared',
                 HF_HOME=str(ROOT/"cache/huggingface"))
        failures=0
        while not STOP.exists() and not running():
            started=time.monotonic()
            with (CONFIG/"bridge.log").open('wb') as out:
                proc=subprocess.Popen([sys.executable,"-X","utf8","-u","serve/magnitude_bridge.py",
                    "--config",str(CONFIG/"strata-models.json"),"--port","18080"],
                    cwd=APP,env=env,creationflags=subprocess.CREATE_NO_WINDOW,stdin=subprocess.DEVNULL,
                    stdout=out,stderr=subprocess.STDOUT)
            logging.info("Bridge PID %s",proc.pid)
            try:
                connected=False
                for _ in range(120):
                    if proc.poll() is not None or STOP.exists():break
                    if running():
                        connected=True
                        try:
                            warm()
                        except Exception as e:
                            logging.warning("Preload skipped (%s)",type(e).__name__)
                        break
                    time.sleep(.25)
                while connected and proc.poll() is None and not STOP.exists():
                    time.sleep(1)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=15)
            if STOP.exists():break
            failures=1 if time.monotonic()-started>120 else failures+1
            logging.warning("Bridge exited %s, failure %s",proc.returncode,failures)
            if failures>=5:break
            time.sleep(min(15,2**failures))

if __name__=="__main__":
    main()
