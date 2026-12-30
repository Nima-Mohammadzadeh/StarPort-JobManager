"""The setup files that put a Job Manager icon on another PC's desktop. No admin rights, nothing in the background.

Each is a .cmd with a PowerShell script inside. JM_DESKTOP names another folder than the desktop, for the tests."""
import base64

# Leaves the address to use in $url: the host PC's name if Job Manager answers there on this PC, else the one in use now.
FIND_ADDRESS = r'''$ErrorActionPreference = 'Stop'
$url = '__URL__'
$lasting = '__LASTING__'
if ($lasting) {
  try {
    $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 10 -Uri "$lasting/api/stamp"
    if ($r.StatusCode -eq 200 -and "$($r.Content)" -match '"stamp"') {
      $url = "$lasting/__PAGE__"
      Write-Host "The shortcut opens $lasting, which stays the same."
    }
  } catch { }
  if (-not $url.StartsWith("$lasting/")) { Write-Host "$lasting did not open on this PC, so the shortcut keeps the address you use now." }
}
$desk = if ($env:JM_DESKTOP) { $env:JM_DESKTOP } else { [Environment]::GetFolderPath('Desktop') }
$dir = Join-Path $env:LOCALAPPDATA 'JobManager'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$ico = Join-Path $dir 'jobmanager.ico'
try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 10 -Uri ($url -replace '(://[^/]+)/.*$', '$1/favicon.ico') -OutFile $ico } catch { }
'''

# An icon that opens Job Manager in the browser this PC normally uses. If the silent printing shortcut is already there,
# that one gets the address and logo instead, so there is never a second icon.
_OPEN = r'''$lnk = Join-Path $desk 'Job Manager.lnk'
$s = $null
if (Test-Path $lnk) { $s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk) }
if ($s -and $s.Arguments -match 'launcher\.py') {
  Write-Host 'This is the host PC, and its Job Manager icon is already on the desktop.'
} elseif ($s -and $s.Arguments -match '--kiosk-printing') {
  $s.Arguments = $s.Arguments -replace '--app=\S+', "--app=$url`?silentprint=1"
  if (Test-Path $ico) { $s.IconLocation = "$ico,0" }
  $s.Save()
  Write-Host 'The Job Manager icon on the desktop was updated.'
} else {
  $text = "[InternetShortcut]`r`nURL=$url`r`n"
  if (Test-Path $ico) { $text += "IconFile=$ico`r`nIconIndex=0`r`n" }
  [IO.File]::WriteAllText((Join-Path $desk 'Job Manager.url'), $text, [Text.Encoding]::Default)
  Write-Host 'The Job Manager icon is on the desktop.'
}
'''


def script(rest, url, lasting, page=""):
    return (FIND_ADDRESS + rest).replace("__URL__", f"{url}/{page}").replace("__LASTING__", lasting).replace("__PAGE__", page)


def cmd(ps, start, done):
    """The .cmd around a script: a line before it, and lines to read after it."""
    enc = base64.b64encode(ps.encode("utf-16-le")).decode("ascii")
    lines = ["@echo off", f"echo {start}", f"powershell -NoProfile -ExecutionPolicy Bypass -EncodedCommand {enc}",
             "if errorlevel 1 (echo Setup failed. & pause & exit /b 1)", "echo.", *(f"echo {x}" for x in done), "echo.", "pause"]
    return "\r\n".join(lines) + "\r\n"


def open_cmd(url, lasting):
    return cmd(script(_OPEN, url, lasting), "Putting the Job Manager icon on this PC's desktop...",
               ["Done. From now on, open Job Manager with the icon on the desktop.", "To undo it, delete the icon."])
