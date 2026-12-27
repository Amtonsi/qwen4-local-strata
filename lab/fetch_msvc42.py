from pathlib import Path
import hashlib
import shutil
import urllib.request
import zipfile

WORK = Path(__file__).resolve().parent
MANIFEST = WORK / "vs2022-ltsc-manifest.json"
OUT = WORK / "msvc42-packages"
NAMES = [
    "Microsoft.VC.14.42.17.12.CRT.Headers.base",
    "Microsoft.VC.14.42.17.12.CRT.x64.Desktop.base",
    "Microsoft.VC.14.42.17.12.CRT.x64.Store.base",
    "Microsoft.VC.14.42.17.12.Tools.HostX64.TargetX64.base",
    "Microsoft.VC.14.42.17.12.Tools.HostX64.TargetX64.Res.base",
    "Microsoft.VC.14.42.17.12.Tools.HostX64.TargetX86.base",
    "Microsoft.VC.14.42.17.12.Tools.HostX64.TargetX86.Res.base",
    "Microsoft.VC.14.42.17.12.Tools.HostX86.TargetX64.base",
    "Microsoft.VC.14.42.17.12.Tools.HostX86.TargetX64.Res.base",
    "Microsoft.VC.14.42.17.12.Tools.HostX86.TargetX86.base",
    "Microsoft.VC.14.42.17.12.Tools.HostX86.TargetX86.Res.base",
    "Microsoft.VC.14.42.17.12.Tools.Core.Props",
    "Microsoft.VC.14.42.17.12.Props",
    "Microsoft.VC.14.42.17.12.Props.x64",
    "Microsoft.VC.14.42.17.12.Props.x86",
    "Microsoft.VC.14.42.17.12.Servicing.Compilers",
]

import json
manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
packages = {item["id"]: item for item in manifest["packages"]}
OUT.mkdir(exist_ok=True)
for name in NAMES:
    if name not in packages:
        print("SKIP_MISSING", name, flush=True)
        continue
    payload = packages[name]["payloads"][0]
    url = payload["url"]
    target = WORK / "staging" / payload["fileName"]
    if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != payload["sha256"]:
        with urllib.request.urlopen(url, timeout=180) as response, target.open("wb") as stream:
            shutil.copyfileobj(response, stream, 4 * 1024 * 1024)
    actual = hashlib.sha256(target.read_bytes()).hexdigest()
    if actual != payload["sha256"]:
        raise RuntimeError(f"SHA-256 mismatch for {name}")
    with zipfile.ZipFile(target) as archive:
        archive.extractall(OUT)
    print("MSVC42_OK", name, actual, flush=True)
print("MSVC42_DONE", OUT)
