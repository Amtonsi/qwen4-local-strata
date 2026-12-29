"""Offline checks from the patched launcher checkout. No real Google account or microphone."""
import base64
import datetime
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import wave

file = Path("src-tauri/src/voice.py")
spec = importlib.util.spec_from_file_location("sputnik",file)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def get(url, query):
    if "calendar" in url:
        assert query["singleEvents"]=="true"
        return {"items":[{"id":"a","summary":"Встреча","start":{"dateTime":"2030-02-04T10:00:00+03:00"}}]}
    if url.endswith("/messages"):
        assert query["labelIds"]==["INBOX","UNREAD"]
        return {"messages":[{"id":"b"}]}
    assert query["format"]=="metadata" and query["metadataHeaders"]==["From","Subject"]
    return {"payload":{"headers":[{"name":"Subject","value":"Тест"}]}}


rows=module.agenda(get,datetime.datetime.now(datetime.timezone.utc))
assert len(rows)==2 and "Тест" in rows[0]["title"]
assert rows[1]["at"]==int(datetime.datetime.fromisoformat("2030-02-04T07:00:00+00:00").timestamp()*1000)
print("Google metadata + event offsets OK")
if sys.platform=="win32":
    with tempfile.TemporaryDirectory() as td:
        root=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(td)
        def run(action,value):
            result=subprocess.run([sys.executable,"-E","-P","-X","utf8","-c","import os;os.environ['APPDATA']=os.environ['TEST_APPDATA']\n"+file.read_text("utf8"),str(root)],
                input=json.dumps(dict(action=action,value=value)).encode(),stdout=subprocess.PIPE,
                env=dict(os.environ,TEST_APPDATA=td),timeout=45,check=True)
            return json.loads(result.stdout)
        assert "error" in run("google","")
        assert "error" in run("setup","{}")
        assert "value" in run("setup",json.dumps({"installed":{"client_id":"fixture.apps.googleusercontent.com","client_secret":"fixture"}}))
        assert "value" in run("disconnect","")
        assert "error" in run("unknown","")
        print("Configuration checks and disconnect OK")
        if len(sys.argv)>1:
            audio=Path(td)/"phrase.wav"
            module.speak("Напомни через десять минут сделать перерыв",audio)
            with wave.open(str(audio)) as f:
                assert f.getframerate()==16000 and f.getnchannels()==1
                text=run("dictate",base64.b64encode(f.readframes(f.getnframes())).decode())["value"]
                print(text)
                assert "десять минут" in text
            print("Windows voice and Vosk OK")
