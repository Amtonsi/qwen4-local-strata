"""Resolve optional integrations relative to the installation, with local overrides."""
import json
import os
from pathlib import Path
import sys

HOME = Path(__file__).resolve().parents[4]
CONFIG = HOME / "config"
file = CONFIG / "paths.local.json"
settings = json.loads(file.read_text(encoding="utf-8-sig")) if file.is_file() else {}

def path(name, default):
    value = Path(os.path.expandvars(settings.get(name, str(default)))).expanduser()
    return value if value.is_absolute() else HOME / value

WORKSPACE = str(path("workspace", HOME))
PYTHON = path("python",sys.executable)
FREEFALL = path("freefall_python","Freefall/brain/python/python.exe")
MAGNITUDE = path("magnitude","magnitude/cli/0.3.50/magnitude-launcher.exe")
