"""Открывает GUI на консольном интерпретаторе без окна консоли."""
from pathlib import Path
import subprocess
import sys

app = Path(__file__).resolve().parent
console = Path(sys.executable).with_name("python.exe")
subprocess.Popen([str(console), str(app / "widget.pyw"), *sys.argv[1:]],
                 cwd=app, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                 stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
