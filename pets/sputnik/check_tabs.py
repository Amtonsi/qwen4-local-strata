"""Windows only. Creates a two-tab fixture, switches tabs and checks the native selection."""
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
 m=runpy.run_path('src-tauri/src/desktop.py')
 data={'action':'tabs','window':{'name':title,'pid':os.getpid(),'hwnd':hwnd}}
 assert "● Сводка" in m["main"](data)
 for bad in [dict(data,window=dict(data["window"],pid=os.getpid()+1)),dict(data,tab="Несуществующая")]:
    try:m["main"](bad)
    except ValueError:pass
    else:raise AssertionError("Expected safe rejection")
 assert gui.SendMessage(ctrl,0x130b,0,0)==0
 m["main"](dict(data,tab="Данные"))
 assert "● Данные" in m["main"](data)
 assert gui.SendMessage(ctrl,0x130b,0,0)==1
 print("PASS real UIA tabs, PID mismatch, unknown label, native selection readback")
finally:
 gui.PostMessage(hwnd,16,0,0)
 time.sleep(.25)
