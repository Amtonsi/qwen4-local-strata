"""Real Edge, fixed HTML fixture and a mock HTTPS reader. No external site is required."""
import argparse
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

parser=argparse.ArgumentParser()
parser.add_argument("launcher",type=Path,help="Folder containing web-engine beside the launcher")
parser.add_argument("--live",action="store_true",help="Also open the public JavaScript demo site")
args=parser.parse_args()
sys.argv=["research.py",str(args.launcher.resolve())]
mod=runpy.run_path("src-tauri/src/research.py")
root="https://example.org/"
calls=[]
def fixture(url,api=False,asset_host=None,document=False):
    calls.append(url)
    if url==root:
        return url,"""<title>Dynamic</title><body><main></main><script>
        fetch("/api").then(r=>r.json()).then(data=>document.querySelector("main").textContent=data.title);
        fetch("/post",{method:"POST",body:"text"}).catch(()=>{});
        fetch("https://other.example.com/test").catch(()=>{});
        fetch("http://127.0.0.1/").catch(()=>{});
        </script>""",""
    if url==root+"api" and asset_host=="example.org":
        return url,"application/json",b'{"title":"Dynamic text from a permitted GET request appears only after the JavaScript data load finishes."}'
    raise AssertionError("Unexpected fetch")
with patch.dict(mod["dynamic"].__globals__,fetch=fixture):
    pages=mod["dynamic"]("Dynamic",[root])
    assert pages[0]["rendered"] and "permitted GET" in pages[0]["text"]
    assert calls==[root,root+"api"],calls
    print("PASS real Edge, dynamic GET and blocked form, cross-origin and local destinations")
if args.live:
    pages=mod["dynamic"]("quotes",["https://quotes.toscrape.com/js/"])
    assert pages and pages[0]["rendered"] and len(pages[0]["text"])>70
    print("Live rendered pages",len(pages))
