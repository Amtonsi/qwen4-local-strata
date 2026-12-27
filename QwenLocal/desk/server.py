import json
import logging
import mimetypes
import os
from pathlib import Path
import queue
import re
import shutil
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

APP=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(APP/"packages"))
import chat_service as svc
import inference
import memory_store as mem

PORT=int(os.environ.get("QWEN_DESK_PORT","18380"))
WEB=Path(__file__).resolve().parent/"web"
HOST=f"127.0.0.1:{PORT}"
WEB_READERS=threading.BoundedSemaphore(2)
logging.basicConfig(filename=str(APP/"desk.log"),format="%(asctime)s %(levelname)s %(message)s",level=logging.INFO)

class Desk(BaseHTTPRequestHandler):
    protocol_version="HTTP/1.0"
    def log_message(self,*args): pass

    def send_bytes(self,data,ctype,status=200):
        self.send_response(status)
        self.send_header("Content-Type",ctype)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; connect-src 'self'")
        self.end_headers()
        self.wfile.write(data)

    def js(self,obj,status=200):
        self.send_bytes(json.dumps(obj,ensure_ascii=False).encode(),"application/json; charset=utf-8",status)

    def path_info(self):
        url=urllib.parse.urlsplit(self.path)
        if self.headers.get("Host")!=HOST:
            raise ValueError("Требуется локальный адрес приложения.")
        return url.path,{k:v[-1] for k,v in urllib.parse.parse_qs(url.query).items()}

    def do_GET(self):
        try:
            path,q=self.path_info()
            if path=="/api/status": return self.js(svc.status()|{"app":"qwen-local-desk","web_reader":True,"agent":True})
            if path=="/api/chats": return self.js(svc.all_chats())
            if path=="/api/projects": return self.js({"projects":svc.projects.list_projects()})
            if path=="/api/chat": return self.js(svc.get_chat(q.get("id","")))
            if path=="/api/search": return self.js(svc.search_archive(q.get("q","")))
            if path=="/health": return self.js({"app":"qwen-local-desk","status":"ok"})
            if path=="/sw.js":
                script="self.addEventListener('install',e=>self.skipWaiting());self.addEventListener('activate',e=>e.waitUntil(self.registration.unregister()));"
                return self.send_bytes(script.encode(),"text/javascript")
            if path.startswith("/media/"):
                name=path[7:]
                if not re.fullmatch(r"(?:image|video|diagram)-[a-f0-9-]+\.(?:png|jpg|mp4|svg)",name):
                    return self.js({"error":"Файл не найден."},404)
                f=svc.MEDIA/name
            elif path in {"/","/index.html","/desk","/desk/"}: f=WEB/"index.html"
            elif path in {"/app.js","/style.css","/qwen.png","/favicon.ico"}:
                f=WEB/path[1:] if path!="/favicon.ico" else APP/"qwen.ico"
            else: return self.js({"error":"Страница не найдена."},404)
            if not f.is_file(): return self.js({"error":"Файл не найден."},404)
            self.send_bytes(f.read_bytes(),mimetypes.guess_type(f)[0] or "application/octet-stream")
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError): pass
        except Exception as error: self.js({"error":str(error)},400)

    def body(self,limit):
        n=int(self.headers.get("Content-Length",-1))
        if not 0<=n<=limit: raise ValueError(f"Максимальный размер загрузки — {limit//1048576} МиБ.")
        data=self.rfile.read(n)
        if len(data)!=n: raise ValueError("Файл передан не полностью.")
        return data

    def do_POST(self):
        try:
            path,q=self.path_info()
            if self.headers.get("X-Qwen-Local")!="1" or self.headers.get("Origin",f"http://{HOST}")!=f"http://{HOST}":
                return self.js({"error":"Запросы принимаются только из локального чата."},403)
            if path=="/api/attachment":
                return self.js(svc.put_file(q.get("name",""),self.body(180*1024**2)))
            if path=="/api/web-source":
                body=json.loads(self.body(8192))
                if not isinstance(body,dict):
                    raise ValueError("Укажите адрес веб-страницы.")
                if not WEB_READERS.acquire(False):
                    return self.js({"error":"Дождитесь окончания чтения другой ссылки."},429)
                try:
                    return self.js(svc.put_web_source(body.get("url")))
                finally:
                    WEB_READERS.release()
            if path=="/api/import-chatgpt":
                from cloud_import import import_export
                result=import_export(q.get("name",""),self.body(512*1024**2),svc.DATA/"imports/chatgpt")
                mem.sync_chatgpt()
                return self.js(result)
            if path in {"/api/agent/workspace","/api/agent/run","/api/agent/decision","/api/agent/cancel"}:
                import agent_runtime
                body=json.loads(self.body(1024**2) or b"{}")
                if not isinstance(body,dict):
                    raise ValueError("Ожидается запрос агента.")
                if path=="/api/agent/workspace": return self.js(agent_runtime.select_workspace(body))
                if path=="/api/agent/decision": return self.js(agent_runtime.decide(body))
                if path=="/api/agent/cancel": return self.js(agent_runtime.cancel(body))
                return self.stream(body,agent_runtime)
            body=json.loads(self.body(32*1024**2) or b"{}")
            if path=="/api/video-range": return self.js(svc.video_range(body["id"],body["start"]))
            if path=="/api/new": return self.js({"id":svc.new_chat(body.get("title"),body.get("from_chat"),body.get("project"))})
            if path=="/api/project":
                return self.js({"project":svc.projects.set_project(body["chat_id"],body["project"])})
            if path=="/api/native-import": return self.js({"id":mem.import_native(body["id"],body.get("title"),body["messages"])})
            if path=="/api/model":
                if not svc.BUSY.acquire(False): return self.js({"error":"Сначала остановите генерацию."},409)
                try:
                    return self.js(inference.select_model(body["model"]))
                finally:
                    svc.BUSY.release()
            if path=="/api/unload":
                if not svc.BUSY.acquire(False): return self.js({"error":"Сначала остановите генерацию."},409)
                try:
                    inference.unload()
                    svc.semantic.release_memory()
                finally: svc.BUSY.release()
                return self.js({"status":"unloaded"})
            if path=="/api/export":
                import documents_io
                fmt=body["format"].lower()
                data=documents_io.export(fmt,body["text"])
                return self.send_bytes(data,mimetypes.guess_type("answer."+fmt)[0] or "application/octet-stream")
            if path=="/api/send": return self.stream(body)
            return self.js({"error":"Неизвестный запрос."},404)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError): pass
        except (ValueError,KeyError,FileNotFoundError,RuntimeError) as error: self.js({"error":str(error)},400)
        except Exception as error:
            logging.exception("Local request failed")
            self.js({"error":str(error)},500)

    def stream(self,body,agent=None):
        if not svc.BUSY.acquire(False): return self.js({"error":"Уже идёт другая генерация."},409)
        stop=threading.Event()
        events=queue.Queue()
        try:
            task=agent.register(body,stop) if agent else None
        except Exception:
            svc.BUSY.release()
            raise
        def run():
            try:
                if task: agent.execute(task,body,events.put)
                else: svc.generate_turn(body,events.put,stop)
            except InterruptedError: pass
            except Exception as error:
                logging.exception("Generation failed")
                events.put({"type":"error","message":str(error)})
            finally:
                if task: agent.forget(task)
                svc.BUSY.release()
                events.put({"type":"done"})
        threading.Thread(target=run,daemon=True).start()
        try:
            self.send_response(200)
            self.send_header("Content-Type","application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.end_headers()
            while True:
                try: event=events.get(timeout=1)
                except queue.Empty: event={"type":"heartbeat"}
                self.wfile.write(json.dumps(event,ensure_ascii=False).encode()+b"\n")
                self.wfile.flush()
                if event["type"]=="done": break
        finally:
            stop.set()

if __name__=="__main__":
    svc.init()
    http=ThreadingHTTPServer(("127.0.0.1",PORT),Desk)
    threading.Thread(target=svc.maintenance,daemon=True).start()
    http.serve_forever()
