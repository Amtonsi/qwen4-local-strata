import sys
from pathlib import Path
if len(sys.argv)!=2:raise SystemExit("Pass the desktop pet installation folder")
sys.argv[1]=str(Path(sys.argv[1]).resolve())
sys.path.insert(0,str(Path(sys.argv[1])/"desk-engine"))
import tempfile,runpy,zipfile,os
from pathlib import Path
from win32com.client import DispatchEx
d=runpy.run_path("src-tauri/src/desktop.py")
w=runpy.run_path("src-tauri/src/workspace.py")
with tempfile.TemporaryDirectory() as tmp:
 root=Path(tmp)
 for kind in ("docx","xlsx"):
    path=root/d["report"](dict(format=kind,title="TEST",body="ALPHA"),root)
    import io,base64
    with zipfile.ZipFile(io.BytesIO(path.read_bytes())) as old,zipfile.ZipFile(path,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for k in old.namelist():
            initial=old.read(k)
            if k=="docProps/core.xml":initial+=b"<!--"+base64.b64encode(os.urandom(3000000))+b"-->"
            z.writestr(k,initial)
    assert path.stat().st_size>3000000
    original=path.read_bytes()
    data=dict(action="preview",format=kind,selected_path=str(path),mode="cell" if kind=="xlsx" else "append",old="D8",new="51,75" if kind=="xlsx" else "Документ проверен",sheet=1,bold=True,numeric=True)
    preview=w["review"](data,root)
    assert preview["count"]==1
    try:w["review"](dict(data,action="replace",count=1,stamp="stale"),root)
    except ValueError:pass
    else:raise AssertionError("stale preview")
    data.update(action="replace",count=1,stamp=preview["stamp"])
    out=root/w["review"](data,root)["file"]
    assert out.stat().st_size>3000000 and path.read_bytes()==original
    app=DispatchEx("Excel.Application" if kind=="xlsx" else "Word.Application")
    app.DisplayAlerts=0
    app.AutomationSecurity=3
    doc=None
    try:
        if kind=="xlsx":
            doc=app.Workbooks.Open(str(out),ReadOnly=True,UpdateLinks=0)
            assert doc.Worksheets(1).Range("D8").Value==51.75
        else:
            doc=app.Documents.Open(str(out),ReadOnly=True,AddToRecentFiles=False)
            assert "Документ проверен" in doc.Content.Text
        print("PASS",kind,out.stat().st_size)
    finally:
        if doc is not None:doc.Close(False)
        app.Quit()
