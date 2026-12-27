Option Explicit
Dim shell
Set shell = CreateObject("WScript.Shell")
shell.CurrentDirectory = "F:\LocalAI\scripts"
shell.Run """C:\Python314\pythonw.exe"" ""F:\LocalAI\scripts\magnitude_service.py""", 0, True
