Option Explicit
Dim shell
Set shell = CreateObject("WScript.Shell")
shell.CurrentDirectory = "F:\LocalAI\qwen4-upgrade\strata\4gbVramStrata-v0.2.0-windows-x64"
shell.Environment("PROCESS")("STRATA_CONFIG_HOME") = "F:\LocalAI\config"
shell.Environment("PROCESS")("HF_HOME") = "F:\LocalAI\cache\huggingface"
shell.Environment("PROCESS")("STRATA_BACKEND") = "shared"
shell.Run """C:\Python314\pythonw.exe"" ""F:\LocalAI\qwen4-upgrade\strata\4gbVramStrata-v0.2.0-windows-x64\serve\magnitude_bridge.py"" --config ""F:\LocalAI\config\strata-models.json"" --port 18080", 0, True
