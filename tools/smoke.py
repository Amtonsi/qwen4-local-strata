import sys,os,subprocess,urllib.request,tempfile,time,json
from pathlib import Path
import socket
app=Path(__file__).resolve().parents[1]/'qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64'
with socket.socket() as listener:
    listener.bind(('127.0.0.1',0))
    port=listener.getsockname()[1]
http=urllib.request.build_opener(urllib.request.ProxyHandler({}))
with tempfile.TemporaryDirectory() as tmp:
    env=dict(os.environ,PYTHONPATH=str(app),STRATA_CONFIG_HOME=tmp,STRATA_BACKEND='shared')
    code=f"""from pathlib import Path
from serve import library,shared_runtime as rt,magnitude_bridge as bridge
import os
library._shared=library.Library(Path(os.environ['STRATA_CONFIG_HOME'])/'mock.db')
rt.serve_shared(bridge,{port})
"""
    cmd=[sys.executable,'-B','-X','utf8','-c',code]
    with subprocess.Popen(cmd,env=env,creationflags=subprocess.CREATE_NO_WINDOW) as ps:
        try:
            for _ in range(45):
                if ps.poll()!=None:raise RuntimeError('server startup')
                try:
                    with http.open(f'http://127.0.0.1:{port}/health',timeout=2) as r:h=json.load(r)
                    break
                except OSError:time.sleep(.2)
            assert not h['loaded'] and 'gpu' in h
            for path in ['/','/web/chat.js','/api/models','/api/skills','/api/library']:
                with http.open(f'http://127.0.0.1:{port}'+path,timeout=3) as r:
                    body=r.read()
                    print(path,r.status,len(body))
                    if path=='/api/models':assert len(json.loads(body)['models'])==2
                    if path=='/api/library':assert not json.loads(body)['chats']
        finally:ps.terminate()
