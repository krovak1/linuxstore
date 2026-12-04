"""Windows pomocné funkce: oprávnění správce (UAC), PowerShell, zástupci v nabídce Start."""
import os
import sys
import time
import uuid
import glob
import tempfile
import subprocess

IS_WIN = sys.platform.startswith("win")
NO_WINDOW = 0x08000000 if IS_WIN else 0          # CREATE_NO_WINDOW


def is_admin():
    if not IS_WIN:
        return False
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def ps_quote(s):
    return "'" + str(s).replace("'", "''") + "'"


def run_ps(script, timeout=120):
    """Spustí PowerShell skript (bez okna) a vrátí (rc, stdout)."""
    try:
        p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                            "-Command", script], capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
        return p.returncode, p.stdout.decode("utf-8", "replace")
    except Exception as e:  # noqa
        return -1, str(e)


def run_elevated(ps_body, log, progress=None, elevate=True):
    """Spustí PowerShell kód jako správce (jedno UAC okno) a průběžně posílá výstup do log().

    Vyhazuje RuntimeError při chybě nebo zrušení UAC.
    """
    tmp = tempfile.gettempdir()
    tag = uuid.uuid4().hex[:10]
    ps1 = os.path.join(tmp, f"winstore_{tag}.ps1")
    logf = os.path.join(tmp, f"winstore_{tag}.log")
    rcf = os.path.join(tmp, f"winstore_{tag}.rc")
    script = (
        "$ErrorActionPreference = 'Continue'\n"
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8\n"
        f"& {{\n{ps_body}\n}} *>&1 | ForEach-Object {{ $_.ToString() }} | "
        f"Out-File -FilePath {ps_quote(logf)} -Encoding utf8 -Append\n"
        "$code = if ($LASTEXITCODE -ne $null) { $LASTEXITCODE } elseif ($?) { 0 } else { 1 }\n"
        f"Set-Content -Path {ps_quote(rcf)} -Value $code\n"
        "exit $code\n")
    with open(ps1, "w", encoding="utf-8-sig") as f:
        f.write(script)
    args = ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps1]
    if elevate and not is_admin():
        arglist = ",".join(ps_quote(a) for a in args)
        launcher = (f"try {{ $p = Start-Process powershell -ArgumentList {arglist} -Verb RunAs "
                    f"-WindowStyle Hidden -PassThru -Wait; exit $p.ExitCode }} "
                    f"catch {{ Write-Output 'UAC_CANCELLED'; exit 1223 }}")
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", launcher]
    else:
        cmd = ["powershell"] + args
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
    pos = 0

    def tail():
        nonlocal pos
        if not os.path.exists(logf):
            return
        try:
            with open(logf, "r", encoding="utf-8-sig", errors="replace") as f:
                f.seek(pos)
                chunk = f.read()
                pos = f.tell()
        except OSError:
            return
        for line in chunk.splitlines():
            line = line.rstrip()
            if line and not _is_progress_noise(line):
                log(line)
    while proc.poll() is None:
        tail()
        time.sleep(0.4)
    tail()
    out = (proc.stdout.read() or b"").decode("utf-8", "replace") if proc.stdout else ""
    code = proc.returncode
    if os.path.exists(rcf):
        try:
            code = int(open(rcf, encoding="utf-8-sig").read().strip() or code)
        except ValueError:
            pass
    for p in (ps1, logf, rcf):
        try:
            os.remove(p)
        except OSError:
            pass
    if "UAC_CANCELLED" in out or code == 1223:
        raise RuntimeError("Oprávnění správce (UAC) bylo zamítnuto.")
    if code not in (0, 1641, 3010):          # 1641/3010 = hotovo, vyžaduje restart
        raise RuntimeError(f"Příkaz skončil s kódem {code}.")
    if code in (1641, 3010):
        log("Hotovo – pro dokončení je potřeba restart počítače.")


def _is_progress_noise(line):
    s = line.strip()
    if not s:
        return True
    if all(c in "-\\|/ █▒░▓■" for c in s):
        return True
    return ("█" in s or "▒" in s) and "%" not in s


def start_menu_shortcuts():
    dirs = [os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), r"Microsoft\Windows\Start Menu\Programs"),
            os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs")]
    res = []
    for d in dirs:
        res += glob.glob(os.path.join(d, "**", "*.lnk"), recursive=True)
    return res


def launch_by_name(*names):
    """Najde zástupce v nabídce Start podle názvu aplikace a spustí ho."""
    names = [n.lower() for n in names if n]
    if not names:
        return False
    best = None
    for lnk in start_menu_shortcuts():
        base = os.path.splitext(os.path.basename(lnk))[0].lower()
        if "uninstall" in base or "odinstal" in base:
            continue
        for n in names:
            if base == n:
                best = lnk
                break
            if n in base and (best is None or len(base) < len(os.path.basename(best))):
                best = lnk
        if best and os.path.splitext(os.path.basename(best))[0].lower() in names:
            break
    if best:
        try:
            os.startfile(best)       # noqa
            return True
        except OSError:
            return False
    return False
