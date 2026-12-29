"""Run at the root of a patched Desktop Pet Launcher checkout."""
import argparse
import runpy
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

parser=argparse.ArgumentParser()
parser.add_argument("--live",action="store_true",help="Read public Python docs and search the web")
parser.add_argument("--office",action="store_true",help="Test desktop Word, Excel and Calculator")
args=parser.parse_args()
m=runpy.run_path("src-tauri/src/desktop.py")
web=runpy.run_path("src-tauri/src/research.py")

def reject(function,*values):
    try:function(*values)
    except ValueError:return
    raise AssertionError("Expected rejection")

for url in ["https://localhost","http://example.org/","https://example.local/","https://127.0.0.1/",
            "https://example.org:8080","file:///a","https://user@example.org/","https://example.org/?token=test"]:
    reject(web["safe_url"],url)
with patch("socket.getaddrinfo",return_value=[(None,None,None,None,("192.168.0.10",443))]):
    reject(web["resolve"],"example.org")
reject(m["main"],{"action":"open","name":"../file.txt"})
reject(m["main"],{"action":"unknown"})
with tempfile.TemporaryDirectory() as temp:
    root=Path(temp)
    data={"title":"Проверка","body":"Текст","format":"txt"}
    f=root/m["report"](data,root)
    assert f.read_text("utf-8-sig").strip().endswith("Текст")
    assert f.name!=m["report"](data,root)
    reject(m["report"],dict(data,format="exe"),root)

url="https://example.org/start"
def fixture(page):
    return page, f"""<title>Python</title><script>ignore this</script>
    <p>{page} Learn asyncio tasks with a sample event loop. This paragraph provides enough content.</p>
    <a href='/tasks'>asyncio tasks</a><a href='/logout'>exit</a>
    <a href='https://external.example/test'>external</a>"""
with patch.dict(web["page"].__globals__,fetch=fixture):
    result=web["gather"]("asyncio",[url])
    assert [p["url"] for p in result]==[url,"https://example.org/tasks"]
    assert "ignore this" not in str(result)
print("PASS offline research, destinations, reports")
if args.live:
    result=web["gather"]("asyncio",["https://docs.python.org/3/library/asyncio.html"])
    assert len(result)>1 and "asyncio" in result[0]["text"].lower()
    print("Python pages",len(result))
    results=web["gather"]("озеро Байкал глубина",[])
    assert results and any("байкал" in (r["title"]+r["text"]).lower() for r in results)
    print("Search pages",len(results))
if args.office:
    with tempfile.TemporaryDirectory() as temp:
     for ext in ["docx","xlsx","txt"]:
        info={"title":"Сводка","body":"Площадь | 240\n=SUM(1,2)\nПроверено","format":ext,"sources":[{"title":"Python","url":"https://www.python.org/"}]}
        file=Path(temp)/m["report"](info,Path(temp))
        if ext=="txt":assert "Проверено" in file.read_text("utf-8-sig")
        else:
            with zipfile.ZipFile(file) as z:
                xml=b"".join(z.read(k) for k in z.namelist() if k.endswith(".xml"))
                assert "Проверено".encode() in xml and b"https://www.python.org/" in xml
                assert b"<f>" not in xml
        print(ext,file.stat().st_size,"OK",flush=True)
    assert m["calculate"]("127 * 34")=="127*34 = 4318"
    print("PASS Calculator")
