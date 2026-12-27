from pathlib import Path
import zipfile

BASE = Path(r"C:\ProgramData\Microsoft\VisualStudio\Packages")
OUT = Path(__file__).resolve().parent / "msvc-packages"
PACKAGES = [
    "Microsoft.VC.14.50.18.0.CRT.Headers.base",
    "Microsoft.VC.14.50.18.0.CRT.x64.Desktop.base",
    "Microsoft.VC.14.50.18.0.CRT.x86.Desktop.base",
    "Microsoft.VC.14.50.18.0.CRT.x64.OneCore.Desktop.base",
    "Microsoft.VC.14.50.18.0.CRT.Redist.X64.base",
    "Microsoft.VC.14.50.18.0.CRT.x64.Store.base",
    "Microsoft.VC.14.50.18.0.Tools.HostX64.TargetX64.base",
    "Microsoft.VC.14.50.18.0.Tools.HostX64.TargetX86.base",
    "Microsoft.VC.14.50.18.0.Tools.HostX86.TargetX64.base",
    "Microsoft.VC.14.50.18.0.Tools.HostX86.TargetX86.base",
    "Microsoft.VC.14.50.18.0.Tools.HostX64.TargetX64.Res.base",
    "Microsoft.VC.14.50.18.0.Tools.HostX64.TargetX86.Res.base",
    "Microsoft.VC.14.50.18.0.Tools.HostX86.TargetX64.Res.base",
    "Microsoft.VC.14.50.18.0.Tools.HostX86.TargetX86.Res.base",
    "Microsoft.VC.14.50.18.0.Tools.Core.Props",
    "Microsoft.VC.14.50.18.0.Props",
    "Microsoft.VC.14.50.18.0.Props.x64",
    "Microsoft.VC.14.50.18.0.Props.x86",
    "Microsoft.VC.14.50.18.0.Servicing.Compilers",
]
OUT.mkdir(exist_ok=True)
for name in PACKAGES:
    matches = list(BASE.glob(name + ",version=*"))
    if not matches:
        print("SKIP_MISSING", name, flush=True)
        continue
    folder = matches[0]
    with zipfile.ZipFile(folder / "payload.vsix") as archive:
        archive.extractall(OUT)
    print("EXTRACTED", name, flush=True)
print("MSVC_PACKAGES_OK", OUT)
