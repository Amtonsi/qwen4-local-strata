"""Run from the patched launcher root with a path to the installation directory."""
import argparse
import base64
from pathlib import Path
import runpy
import sys
import tempfile
import zipfile
import io

parser=argparse.ArgumentParser()
parser.add_argument("launcher",type=Path)
parser.add_argument("--office",action="store_true")
args=parser.parse_args()
sys.path.insert(0,str(args.launcher.resolve()/"desk-engine"))
work=runpy.run_path("src-tauri/src/workspace.py")
desktop=runpy.run_path("src-tauri/src/desktop.py")

def change(folder,raw,ext,after):
    data=dict(action="preview",file=base64.b64encode(raw).decode(),format=ext,old="ALPHA",new=after)
    preview=work["review"](data,folder)
    assert preview["count"]==1 and "file" not in preview
    try:work["review"](dict(data,action="replace",count=2),folder)
    except ValueError:pass
    else:raise AssertionError("invalid preview")
    result=work["review"](dict(data,action="replace",count=1),folder)
    path=folder/result["file"]
    with zipfile.ZipFile(path) as z:
        assert not z.testzip()
        body=b"".join(z.read(k) for k in z.namelist() if k.endswith("xml"))
        assert after.encode() in body
    return path

with tempfile.TemporaryDirectory() as tmp:
    folder=Path(tmp)
    f=io.BytesIO()
    with zipfile.ZipFile(f,"w") as z:
        z.writestr("[Content_Types].xml","<Types/>")
        z.writestr("word/document.xml",'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:p><w:r><w:t>Prefix ALP</w:t></w:r><w:r><w:t>HA suffix</w:t></w:r></w:p></w:document>')
    modified=change(folder,f.getvalue(),"docx","BETA")
    with zipfile.ZipFile(modified) as z:
        xml=z.read("word/document.xml")
        assert b"Prefix BETA" in xml and b" suffix" in xml
    f=io.BytesIO()
    with zipfile.ZipFile(f,"w") as z:
        z.writestr("[Content_Types].xml","<Types/>")
        z.writestr("xl/workbook.xml","<workbook/>")
        z.writestr("xl/worksheets/sheet1.xml",'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><c r="A1" t="inlineStr"><is><t>ALPHA</t></is></c><c r="B1"><f>1+2</f><v>3</v></c></worksheet>')
    modified=change(folder,f.getvalue(),"xlsx","=SUM(1,2)")
    with zipfile.ZipFile(modified) as z:
        xml=z.read("xl/worksheets/sheet1.xml")
        assert b"<f>1+2</f>" in xml and xml.count(b"<f>")==1
    print("PASS cross-run text, formula preservation, literal input and preview guard")
    if args.office:
        from win32com.client import DispatchEx
        for ext in ("docx","xlsx"):
            original=folder/desktop["report"](dict(title="Sample",body="ALPHA",format=ext),folder)
            before=original.read_bytes()
            path=change(folder,before,ext,"BETA")
            assert original.read_bytes()==before
            app=DispatchEx("Word.Application" if ext=="docx" else "Excel.Application")
            doc=None
            try:
                app.DisplayAlerts=0
                app.AutomationSecurity=3
                if ext=="docx":
                    doc=app.Documents.Open(str(path),ReadOnly=True,AddToRecentFiles=False)
                    assert "BETA" in doc.Content.Text and "ALPHA" not in doc.Content.Text
                else:
                    doc=app.Workbooks.Open(str(path),ReadOnly=True,UpdateLinks=0)
                    assert doc.Worksheets(1).Range("C3").Value=="BETA"
                print("PASS native readback",ext)
            finally:
                if doc is not None:doc.Close(False)
                app.Quit()
