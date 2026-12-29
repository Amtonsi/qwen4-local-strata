"""Interactive Windows UI test, run with the installation directory argument."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1]).resolve()/"desk-engine"))
import ctypes as c,os,threading,uuid,time,runpy,win32gui as gui,win32con as con,win32api
title="SputnikTest-"+uuid.uuid4().hex[:8]
ready=threading.Event()
def show_fixture():
 global hwnd,ctrl
 c.windll.comctl32.InitCommonControls()
 instance=win32api.GetModuleHandle(None)
 hwnd=gui.CreateWindow("Static",title,con.WS_OVERLAPPEDWINDOW | con.WS_VISIBLE,30,30,340,140,0,0,instance,None)
 ctrl=gui.CreateWindow("SysTabControl32","",con.WS_CHILD | con.WS_VISIBLE,5,5,305,80,hwnd,1,instance,None)
 class Item(c.Structure):
    _fields_=[("mask",c.c_uint),("dwState",c.c_uint),("dwStateMask",c.c_uint),("pszText",c.c_wchar_p),("cchTextMax",c.c_int),("iImage",c.c_int),("lParam",c.c_void_p)]
 for i,label in enumerate(("Сводка","Данные")):
    it=Item(1,0,0,label,0,0,None)
    c.windll.user32.SendMessageW(c.c_void_p(ctrl),0x133e,i,c.byref(it))
 ready.set()
 while gui.IsWindow(hwnd):
    gui.PumpWaitingMessages()
    time.sleep(.01)
threading.Thread(target=show_fixture,daemon=True).start()
assert ready.wait(5)
time.sleep(.45)
try:
 m=runpy.run_path("src-tauri/src/workspace.py")
 w={"hwnd":hwnd,"pid":os.getpid(),"name":title}
 pixels=m["capture"](w)
 import asyncio
 assert "Данные" in asyncio.run(m["recognize"](pixels,"ru"))
 controls=m["controls"]({"window":w,"action":"controls"})
 assert controls
 chosen=next(c for c in controls if c["name"]=="Данные")
 m["controls"]({"window":w,"action":"activate","control":chosen})
 assert gui.SendMessage(ctrl,0x130b,0,0)==1
 print("PASS Windows OCR + UIA controls")
finally:
 gui.PostMessage(hwnd,16,0,0)
 time.sleep(.25)
