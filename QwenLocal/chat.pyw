import ctypes
from ctypes import wintypes
import json
import msvcrt
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT=Path(__file__).resolve().parent
URL="http://127.0.0.1:18380"
HTTP=urllib.request.build_opener(urllib.request.ProxyHandler({}))

def ready():
    try:
        with HTTP.open(URL+"/health",timeout=1) as r:
            if json.load(r).get("app")!="qwen-local-desk":
                raise RuntimeError("Порт локального чата 18380 занят другим приложением.")
            return True
    except urllib.error.HTTPError as e:
        raise RuntimeError("Локальный порт 18380 занят другим приложением.") from e
    except (urllib.error.URLError,TimeoutError):
        return False

def run():
    with (ROOT/"launch.lock").open("a+b") as lock:
        lock.seek(0)
        try: msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError: return
        if not ready():
            with (ROOT/"start.log").open("w",encoding="utf-8") as log:
                p=subprocess.Popen([sys.executable,str(ROOT/"desk"/"server.py")],cwd=ROOT,
                                   stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,
                                   creationflags=subprocess.CREATE_NO_WINDOW|subprocess.CREATE_NEW_PROCESS_GROUP)
            for _ in range(40):
                if p.poll() is not None: raise RuntimeError("Не удалось запустить чат. Журнал: "+str(ROOT/"start.log"))
                if ready(): break
                time.sleep(.3)
            else: raise RuntimeError("Истекло время запуска локальной оболочки.")
        user32=ctypes.windll.user32
        user32.FindWindowW.restype=wintypes.HWND
        window=user32.FindWindowW("Chrome_WidgetWin_1","Qwen 4 · Локальный чат")
        if window:
            if user32.IsIconic(wintypes.HWND(window)):
                user32.ShowWindow(wintypes.HWND(window),9)
            user32.SetForegroundWindow(wintypes.HWND(window))
            return
        chrome=Path(os.environ["ProgramFiles"])/"Google/Chrome/Application/chrome.exe"
        if chrome.is_file():
            subprocess.Popen([str(chrome),"--app="+URL+"/desk"],creationflags=subprocess.CREATE_NO_WINDOW)
        else: os.startfile(URL+"/desk")

if __name__=="__main__":
    try: run()
    except Exception as error: ctypes.windll.user32.MessageBoxW(None,str(error),"Qwen 4 — Чат",0x10)
