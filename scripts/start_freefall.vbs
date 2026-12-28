Option Explicit
Dim shell, fs, root, exe, script, custom
Set shell = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
root = fs.GetParentFolderName(fs.GetParentFolderName(WScript.ScriptFullName))
shell.CurrentDirectory = root
exe = root & "\.venv\Scripts\pythonw.exe"
custom = root & "\config\python.local.txt"
If fs.FileExists(custom) Then exe = Trim(fs.OpenTextFile(custom, 1).ReadLine)
If Not fs.FileExists(exe) Then exe = "pythonw.exe"
script = root & "\scripts\freefall_service.py"
shell.Run """" & exe & """ -X utf8 """ & script & """", 0, True
