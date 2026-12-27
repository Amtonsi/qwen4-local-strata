"""Discover the installed Freefall MCP tools over a private, local stdio session."""
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import time

HOME = Path('F:/LocalAI')
PYTHON = HOME/'Freefall/brain/python/python.exe'
_LOCK = threading.Lock()
_CLIENT = None


class FreefallTools:
    def __init__(self):
        self.events = queue.Queue()
        self.number = 0
        self.process = subprocess.Popen(
            [str(PYTHON), '-I','-B','-X','utf8','-m','freefall.cli','mcp'],
            cwd=HOME/'config', stdin=subprocess.PIPE,stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True,encoding='utf8',creationflags=subprocess.CREATE_NO_WINDOW,
            env={**os.environ,'FREEFALL_PROVIDER':'ollama:freefall','FREEFALL_DECIDER':'local'})
        threading.Thread(target=self.read,daemon=True).start()
        try:
            self.rpc('initialize',{'protocolVersion':'2025-03-26','capabilities':{},
                                   'clientInfo':{'name':'Strata','version':'1.0'}})
            self.rpc('notifications/initialized',{},notify=True)
        except Exception:
            self.close()
            raise

    def read(self):
        try:
            for line in self.process.stdout:
                self.events.put(json.loads(line))
        finally:
            self.events.put(None)

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=5)

    def rpc(self,method,params,notify=False):
        self.number+=1
        body={'jsonrpc':'2.0','method':method,'params':params}
        if not notify:
            body['id']=self.number
        self.process.stdin.write(json.dumps(body)+'\n')
        self.process.stdin.flush()
        if notify:return
        end=time.monotonic()+15
        while time.monotonic()<end:
            try: reply=self.events.get(timeout=max(.1,end-time.monotonic()))
            except queue.Empty: break
            if reply is None:raise ConnectionError('Freefall MCP завершился')
            if reply.get('id')==self.number:
                if reply.get('error'):raise RuntimeError('Ошибка протокола Freefall MCP')
                return reply['result']
        raise TimeoutError('Freefall MCP не ответил за 15 с')


def list_tools():
    global _CLIENT
    with _LOCK:
        try:
            if _CLIENT is None or _CLIENT.process.poll() is not None:
                _CLIENT=FreefallTools()
            return _CLIENT.rpc('tools/list',{})['tools']
        except Exception:
            if _CLIENT:_CLIENT.close()
            _CLIENT=None
            raise
