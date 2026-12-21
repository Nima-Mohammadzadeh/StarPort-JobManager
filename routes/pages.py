"""
The HTML pages (main app, rewind, floor), their QR signs and the per-PC helper downloads.
"""
import base64
import importlib.util
import io
import re
from html import escape

from flask import Blueprint, Response, jsonify, render_template, request

from config import PORT, Z_DRIVE_BASE
import db as DB
from services.settings import get_settings
from services.common import app_version


bp = Blueprint("pages", __name__)


@bp.route("/")
def index():
    return render_template("index.html", version=app_version())


@bp.route("/favicon.ico")
def favicon():
    return Response(status=204)


def rewind_link(path="/rewind"):
    """(url, where it came from, usable_by_other_devices). The address other devices
    should open: the one set in Settings, else the address this request used, else this
    PC's network address. `path` is the page: /rewind or /floor."""
    base = (get_settings().get("rewind_base_url") or "").strip().rstrip("/")
    if base:
        return (base if base.lower().startswith("http") else "http://" + base) + path, "set in Settings", True
    host = request.host
    hostname = host.rsplit(":", 1)[0].strip("[]").lower() if not host.startswith("[") else "::1"
    if hostname not in ("localhost", "127.0.0.1", "::1"):
        return f"http://{host}{path}", "the address this page was opened with", True
    ips = lan_ips()
    private = [i for i in ips if i.startswith(("10.", "192.168.")) or re.match(r"172\.(1[6-9]|2\d|3[01])\.", i)]
    pick = (private or ips or [None])[0]
    if pick:
        return f"http://{pick}:{PORT}{path}", "this PC's network address", True
    return f"http://localhost:{PORT}{path}", "this PC only", False


# The two handheld pages share their link and QR code routes:
#   /<page>  /api/<page>/link  /<page>/qr.svg  /<page>/qr (printable sign)
HANDHELD_PAGES = {
    "rewind": {"template": "rewind.html", "title": "REWIND", "page_title": "Rewind",
               "subtitle": "Scan with the tablet camera, then pick the job you are rewinding"},
    "floor":  {"template": "floor.html", "title": "FLOOR", "page_title": "Floor",
               "subtitle": "Scan with the handheld or tablet camera. Encoders pick their name; "
                          "rewind operators tap Open Rewind."},
}
HANDHELD = "<any(" + ", ".join(HANDHELD_PAGES) + "):page>"


def has_qr():
    """True when the QR code package (segno) is installed."""
    return importlib.util.find_spec("segno") is not None


def _link_json(path):
    url, source, shareable = rewind_link(path)
    return jsonify({"url": url, "source": source, "shareable": shareable, "qr": has_qr()})


def _qr_svg(path):
    if not has_qr():
        return Response("The QR package isn't installed. Run run.bat again, or: pip install segno", status=501)
    import segno
    buf = io.BytesIO()
    segno.make(rewind_link(path)[0], error="m").save(buf, kind="svg", scale=10, border=3, omitsize=True,
                                                     dark="#111111", light="#ffffff")
    return Response(buf.getvalue(), mimetype="image/svg+xml", headers={"Cache-Control": "no-store"})


def _qr_sign(path, title, subtitle, page_title):
    """A printable sign with the QR code, to put up where the page is used."""
    url, source, shareable = rewind_link(path)
    if has_qr():
        qr = f'<img src="{escape(path)}/qr.svg" alt="QR code" style="width:5.2in;height:5.2in">'
    else:
        qr = '<p style="font-size:14pt">The QR package isn\'t installed (run run.bat again). Type the address below instead.</p>'
    warn = ("" if shareable else '<p style="color:#a23b3b;font-size:13pt">This address only works on this PC. '
            "Set the address the devices use in Settings, or open this page from another PC.</p>")
    html = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{page_title}: scan to open</title>
<style>body{{font-family:"Segoe UI",Arial,sans-serif;text-align:center;margin:.5in;color:#111}}
h1{{font-size:44pt;margin:.1in 0 0}}p.s{{font-size:18pt;margin:.05in 0 .25in;color:#444}}
.u{{font-family:Consolas,monospace;font-size:20pt;margin-top:.15in;word-break:break-all}}
@page{{size:letter;margin:.4in}}@media print{{button{{display:none}}}}</style></head><body>
<h1>{title}</h1><p class="s">{subtitle}</p>
{qr}<div class="u">{escape(url)}</div>{warn}
<p><button onclick="print()" style="font-size:16pt;padding:8px 20px;margin-top:.2in">Print</button></p></body></html>"""
    return Response(html, mimetype="text/html")


@bp.route("/" + HANDHELD)
def handheld_page(page):
    return render_template(HANDHELD_PAGES[page]["template"], version=app_version())


@bp.route("/api/" + HANDHELD + "/link")
def handheld_link(page):
    return _link_json("/" + page)


@bp.route("/" + HANDHELD + "/qr.svg")
def handheld_qr_svg(page):
    return _qr_svg("/" + page)


@bp.route("/" + HANDHELD + "/qr")
def handheld_qr_sign(page):
    p = HANDHELD_PAGES[page]
    return _qr_sign("/" + page, p["title"], p["subtitle"], p["page_title"])


_HELPER_VBS = r'''Option Explicit
' Job Manager: opens a job folder from a jobmanager:// link
Dim arg, hexs, p, i, v, roots, r, rr, ok, fso
If WScript.Arguments.Count = 0 Then WScript.Quit
arg = WScript.Arguments(0)
i = InStr(1, arg, "open/", vbTextCompare)
If i = 0 Then WScript.Quit
hexs = Mid(arg, i + 5)
p = ""
For i = 1 To Len(hexs) - 3 Step 4
  v = HexVal(Mid(hexs, i, 4))
  If v < 0 Then Exit For
  p = p & ChrW(v)
Next
roots = Split("__ROOTS__", "|")
ok = False
For Each r In roots
  rr = r
  If Right(rr, 1) <> "\" And Right(rr, 1) <> "/" Then rr = rr & "\"
  If LCase(Left(p, Len(rr))) = LCase(rr) Then ok = True
Next
If InStr(p, "..") > 0 Then ok = False
If Not ok Then
  MsgBox "That folder is outside the job folders:" & vbCrLf & p, 48, "Job Manager"
  WScript.Quit
End If
Set fso = CreateObject("Scripting.FileSystemObject")
If Not fso.FolderExists(p) Then
  MsgBox "Folder not found:" & vbCrLf & p, 48, "Job Manager"
  WScript.Quit
End If
CreateObject("Shell.Application").Explore p
Function HexVal(s)
  Dim k, d
  HexVal = 0
  For k = 1 To Len(s)
    d = InStr("0123456789ABCDEF", UCase(Mid(s, k, 1)))
    If d = 0 Then
      HexVal = -1
      Exit Function
    End If
    HexVal = HexVal * 16 + (d - 1)
  Next
End Function
'''


def _helper_roots() -> list:
    """Folders Open folder may open: the configured job-folder root plus the root every
    existing job folder lives under (layout is root\\customer\\size\\job). This covers
    jobs saved with Z:\\ paths and jobs saved with \\\\server\\share paths."""
    roots = [Z_DRIVE_BASE]
    with DB.connect() as conn:
        paths = [r[0] for r in conn.execute("SELECT folder_path FROM jobs WHERE folder_path IS NOT NULL")]
    seen = {}
    for p in paths:
        parts = re.split(r"[\\/]", p)
        if len(parts) >= 5:
            root = ("\\" if "\\" in p else "/").join(parts[:-3])
            seen[root] = seen.get(root, 0) + 1
    # A root must be shared by several jobs, so one oddly-placed folder can't widen access.
    for root, n in sorted(seen.items(), key=lambda kv: -kv[1]):
        if n >= 5 and root.lower() not in (r.lower() for r in roots):
            roots.append(root)
    return roots[:8]


@bp.route("/helper/open-folder-setup.cmd")
def helper_installer():
    """One-time, per-PC setup (no admin rights, no background program): registers a
    jobmanager:// link type so the Open folder button opens Explorer on that PC."""
    roots = "|".join(r.replace('"', '""') for r in _helper_roots())
    vbs = _HELPER_VBS.replace("__ROOTS__", roots)
    def bat_echo(line):
        # cmd.exe: ^-escape special characters outside quotes only; % always doubles.
        out, quoted = [], False
        for ch in line:
            if ch == '"':
                quoted = not quoted
            elif ch == "%":
                ch = "%%"
            elif ch in "^&<>|" and not quoted:
                ch = "^" + ch
            out.append(ch)
        return '>>"%F%" echo(' + "".join(out)
    lines = ["@echo off",
             "echo Setting up Job Manager Open folder for this Windows user...",
             'set "D=%APPDATA%\\JobManager"',
             'if not exist "%D%" mkdir "%D%"',
             'set "F=%D%\\open-folder.vbs"',
             'if exist "%F%" del "%F%"']
    lines += [bat_echo(l) for l in vbs.splitlines()]
    lines += ['reg add "HKCU\\Software\\Classes\\jobmanager" /ve /d "URL:Job Manager folder" /f >nul',
              'reg add "HKCU\\Software\\Classes\\jobmanager" /v "URL Protocol" /d "" /f >nul',
              'reg add "HKCU\\Software\\Classes\\jobmanager\\shell\\open\\command" /ve /d '
              '"wscript.exe \\"%F%\\" \\"%%1\\"" /f >nul',
              "if errorlevel 1 (echo Setup failed. & pause & exit /b 1)",
              "echo.",
              "echo Done. Go back to Job Manager and click Open folder.",
              "echo The browser will ask once whether to open Job Manager links. Tick Always allow.",
              "echo.",
              "echo To remove it later: reg delete HKCU\\Software\\Classes\\jobmanager /f",
              "pause"]
    body = "\r\n".join(lines) + "\r\n"
    return Response(body, mimetype="application/octet-stream",
                    headers={"Content-Disposition": "attachment; filename=JobManager-OpenFolder-setup.cmd"})


_PRINT_SHORTCUT_PS = r'''$ErrorActionPreference = 'Stop'
$url = '__URL__'
$exe = @(
  "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
  "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
  "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
  "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
  "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $exe) { throw 'Neither Microsoft Edge nor Google Chrome was found on this PC.' }
$dir = Join-Path $env:LOCALAPPDATA 'JobManager\PrintWindow'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$a = "--user-data-dir=`"$dir`" --kiosk-printing --no-first-run --no-default-browser-check --app=$url"
$lnk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Job Manager.lnk'
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$s.TargetPath = $exe
$s.Arguments = $a
$s.IconLocation = "$exe,0"
$s.Description = 'Job Manager: roll tracking sheets print straight to the default printer'
$s.Save()
Write-Host "Shortcut made on the desktop: $lnk"
try {
  $p = (Get-CimInstance Win32_Printer -Filter 'Default=TRUE' | Select-Object -First 1).Name
  if ($p) { Write-Host "Sheets will print to this PC's default printer: $p" }
  else { Write-Host 'This PC has no default printer yet. Set one in Windows Settings, Printers.' }
} catch { }
Start-Process -FilePath $exe -ArgumentList $a
'''


@bp.route("/helper/print-shortcut.cmd")
def helper_print_shortcut():
    """One-time, per-PC setup (no admin rights): a desktop shortcut that opens Job Manager in its own
    Edge (or Chrome) window with silent printing on, so the roll tracking sheet printed when a job is
    created goes straight to this PC's default printer with no print dialog. The window has its own
    browser profile because the silent-printing switch is ignored by a browser that is already open."""
    host = request.host if re.fullmatch(r"[A-Za-z0-9.\-]+(:\d{1,5})?|\[[0-9A-Fa-f:]+\](:\d{1,5})?", request.host or "") \
        else f"localhost:{PORT}"
    ps = _PRINT_SHORTCUT_PS.replace("__URL__", f"http://{host}/?silentprint=1")
    enc = base64.b64encode(ps.encode("utf-16-le")).decode("ascii")
    lines = ["@echo off",
             "echo Making the Job Manager shortcut for this PC (roll sheets print without a dialog)...",
             f"powershell -NoProfile -ExecutionPolicy Bypass -EncodedCommand {enc}",
             "if errorlevel 1 (echo Setup failed. & pause & exit /b 1)",
             "echo.",
             "echo Done. From now on, open Job Manager with the Job Manager shortcut on the desktop.",
             "echo Close other Job Manager tabs. Enter your name once in that window.",
             "echo To undo it, delete the shortcut.",
             "echo.",
             "pause"]
    return Response("\r\n".join(lines) + "\r\n", mimetype="application/octet-stream",
                    headers={"Content-Disposition": "attachment; filename=JobManager-PrintShortcut-setup.cmd"})


def lan_ips():
    """This PC's network addresses, for the startup message."""
    import socket
    ips = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1)); ips.add(s.getsockname()[0]); s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith("127."))
