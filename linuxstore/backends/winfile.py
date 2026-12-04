"""Windows: instalace ze souboru (.msi, .exe, .msix/.appx, .nupkg)."""
import os
from .base import Op
from .winutil import run_elevated, ps_quote

TYPES = {".msi": "MSI", ".exe": "EXE", ".msix": "MSIX", ".msixbundle": "MSIX", ".appx": "APPX",
         ".appxbundle": "APPX", ".nupkg": "Chocolatey"}
FILE_FILTER = "Instalátory (*.msi *.exe *.msix *.msixbundle *.appx *.appxbundle *.nupkg);;Vše (*)"


def detect_type(path):
    return TYPES.get(os.path.splitext(path)[1].lower())


def install_op(path):
    t = detect_type(path)
    name = os.path.basename(path)
    p = ps_quote(os.path.abspath(path))
    if t == "MSI":
        body = f"$r = Start-Process msiexec.exe -ArgumentList '/i', {p}, '/passive', '/norestart' -Wait -PassThru; exit $r.ExitCode"
        elevate = True
    elif t == "EXE":
        body = f"$r = Start-Process -FilePath {p} -Wait -PassThru; exit $r.ExitCode"
        elevate = False                     # instalátor si o UAC řekne sám (manifest)
    elif t in ("MSIX", "APPX"):
        body = f"Add-AppxPackage -Path {p}"
        elevate = False
    elif t == "Chocolatey":
        from .choco import CHOCO_VAR, INSTALL_CHOCO_PS, choco_exe
        d = ps_quote(os.path.dirname(os.path.abspath(path)))
        pid = os.path.basename(path).rsplit(".", 1)[0]
        import re
        pid = re.sub(r"\.\d+(\.\d+)*$", "", pid)
        body = ("" if choco_exe() else INSTALL_CHOCO_PS) + CHOCO_VAR + \
            f"\n& $choco install {ps_quote(pid)} --source {d} -y --no-progress\n"
        elevate = True
    else:
        return None

    def job(log, progress):
        log(f"Spouštím {name}…")
        run_elevated(body, log, progress, elevate=elevate)
    return Op(f"Instalace ze souboru: {name}", func=job, backend="choco" if t == "Chocolatey" else "winget")
