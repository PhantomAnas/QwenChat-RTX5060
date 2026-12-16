# Qwen Chat setup: engine, Python env, free local web search (SearXNG) and desktop shortcuts.
# Safe to re-run: finished parts are kept. Needs Windows 10/11, an NVIDIA GPU, Python 3.10+ on PATH.
#
#   powershell -ExecutionPolicy Bypass -File setup.ps1                          # downloads llama.cpp (CUDA)
#   powershell -ExecutionPolicy Bypass -File setup.ps1 -EngineDir C:\llama.cpp   # or copy an existing build
#   options: -ModelDir <folder with the Qwen4 GGUF files>  -NoWebSearch  -NoShortcuts
param(
    [string]$EngineDir,                      # folder with llama-server.exe (CUDA build); empty = download b13171
    [string]$ModelDir = 'D:\AIModels\Qwen4',
    [switch]$NoWebSearch,
    [switch]$NoShortcuts
)
$ErrorActionPreference = 'Stop'
$Here = $PSScriptRoot
$Build = 'b13171'; $Cuda = '13.5'          # tested llama.cpp build
$SearxCommit = '8394d4f'                   # tested SearXNG commit
function Step($m) { Write-Host "`n== $m" -ForegroundColor Cyan }
function Write-Utf8($path, $text) { [IO.File]::WriteAllText($path, $text, (New-Object Text.UTF8Encoding($false))) }

# 1. Engine (own copy, renamed so it never clashes with other llama.cpp setups)
Step 'Engine'
$engine = Join-Path $Here 'engine'
if (-not (Test-Path "$engine\qwenchat-server.exe")) {
    New-Item -ItemType Directory -Force $engine | Out-Null
    if ($EngineDir) {
        Copy-Item "$EngineDir\*" $engine -Recurse -Force
    } else {
        foreach ($zip in "llama-$Build-bin-win-cuda-$Cuda-x64.zip", "cudart-llama-bin-win-cuda-$Cuda-x64.zip") {
            $tmp = Join-Path $env:TEMP $zip
            Write-Host "  downloading $zip ..."
            curl.exe -sSL -o $tmp "https://github.com/ggml-org/llama.cpp/releases/download/$Build/$zip"
            if ($LASTEXITCODE) { throw "download failed: $zip" }
            Expand-Archive $tmp $engine -Force; Remove-Item $tmp
        }
    }
    if (-not (Test-Path "$engine\llama-server.exe")) { throw "llama-server.exe not found in $engine" }
    Rename-Item "$engine\llama-server.exe" 'qwenchat-server.exe'
}
Write-Host '  ok: engine\qwenchat-server.exe'

# 2. Model paths
Step 'Model'
$cfgPath = Join-Path $Here 'profiles.json'
$cfg = [IO.File]::ReadAllText($cfgPath)
$cur = ([regex]::Match($cfg, '"model":\s*"([^"]+)\\\\Qwen4-35B')).Groups[1].Value -replace '\\\\', '\'
if ($cur -and $cur -ne $ModelDir.TrimEnd('\')) {
    $cfg = $cfg.Replace($cur.Replace('\', '\\'), $ModelDir.TrimEnd('\').Replace('\', '\\')); Write-Utf8 $cfgPath $cfg
}
foreach ($f in 'Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf', 'mtp-Qwen4-35B-A3B-Q4_0.gguf') {
    if (Test-Path (Join-Path $ModelDir $f)) { Write-Host "  ok: $f" }
    else { Write-Host "  missing: $ModelDir\$f  (see README: Download the model)" -ForegroundColor Yellow }
}

# 3. App Python env
Step 'Python env (PyQt6, psutil)'
if (-not (Test-Path "$Here\venv\Scripts\pythonw.exe")) { python -m venv "$Here\venv" }
& "$Here\venv\Scripts\python.exe" -m pip install -q --upgrade pip
& "$Here\venv\Scripts\python.exe" -m pip install -q -r "$Here\requirements.txt"
if ($LASTEXITCODE) { throw 'pip install failed' }
Write-Host '  ok'

# 4. Web search: SearXNG (own copy, 127.0.0.1:8889)
if (-not $NoWebSearch) {
    Step 'Web search (SearXNG)'
    $src = Join-Path $Here 'searxng'; $venv = Join-Path $Here 'searxng-venv'
    if (-not (Test-Path "$src\searx\webapp.py")) {
        $tgz = Join-Path $env:TEMP "searxng-$SearxCommit.tar.gz"
        curl.exe -sSL -o $tgz "https://github.com/searxng/searxng/archive/$SearxCommit.tar.gz"
        if ($LASTEXITCODE) { throw 'SearXNG download failed' }
        New-Item -ItemType Directory -Force $src | Out-Null
        # Windows' own tar (Git's GNU tar would read C:\ as a remote host). utils/templates has Linux files with ':' in their names (invalid on Windows); not needed.
        & "$env:SystemRoot\System32\tar.exe" -xzf $tgz -C $src --strip-components=1 --exclude '*/utils/templates'
        if ($LASTEXITCODE) { throw 'SearXNG extract failed' }
        Remove-Item $tgz
    }
    if (-not (Test-Path "$venv\Scripts\python.exe")) { python -m venv $venv }
    & "$venv\Scripts\python.exe" -m pip install -q --upgrade pip
    & "$venv\Scripts\python.exe" -m pip install -q -r "$src\requirements.txt"
    if ($LASTEXITCODE) { throw 'SearXNG pip install failed' }
    # SearXNG imports the Unix-only `pwd` module (only for an error message): Windows stand-in.
    Write-Utf8 "$venv\Lib\site-packages\pwd.py" @'
"""Windows stand-in for the Unix-only `pwd` module, for SearXNG (only used in an error message)."""
import getpass, os
from collections import namedtuple
struct_passwd = namedtuple('struct_passwd', 'pw_name pw_passwd pw_uid pw_gid pw_gecos pw_dir pw_shell')
def getpwuid(uid):
    return struct_passwd(getpass.getuser(), 'x', uid, 0, '', os.path.expanduser('~'), '')
def getpwnam(name):
    return getpwuid(0)
'@
    $settings = Join-Path $Here 'searxng-settings.yml'
    if (-not (Test-Path $settings)) {
        $key = -join ((1..48) | ForEach-Object { '{0:x}' -f (Get-Random -Maximum 16) })
        Write-Utf8 $settings @"
# SearXNG for Qwen Chat's web_search tool (only reachable from this PC).
use_default_settings: true
general:
  instance_name: "qwenchat-search"
search:
  safe_search: 0
  formats: [html, json]
server:
  bind_address: "127.0.0.1"
  port: 8889
  secret_key: "$key"
  limiter: false
  public_instance: false
  image_proxy: false
"@
    }
    Write-Host '  ok'
}

# 5. Desktop shortcuts
if (-not $NoShortcuts) {
    Step 'Desktop shortcuts'
    & "$Here\venv\Scripts\python.exe" -c "import sys; sys.argv=['x']; from PyQt6.QtWidgets import QApplication; a=QApplication(sys.argv); sys.path.insert(0, r'$Here'); import qwenchat; qwenchat.make_icon()"
    $sh = New-Object -ComObject WScript.Shell; $desk = [Environment]::GetFolderPath('Desktop')
    $a = $sh.CreateShortcut("$desk\Qwen Chat.lnk")
    $a.TargetPath = "$Here\venv\Scripts\pythonw.exe"; $a.Arguments = "`"$Here\qwenchat.py`" --autostart"
    $a.WorkingDirectory = $Here; $a.IconLocation = "$Here\qwenchat.ico,0"; $a.Description = 'Start Qwen4 chat (local, GPU)'; $a.Save()
    $b = $sh.CreateShortcut("$desk\Stop Qwen Chat.lnk")
    $b.TargetPath = "$Here\venv\Scripts\pythonw.exe"; $b.Arguments = "`"$Here\qwenchat.py`" --stop"
    $b.WorkingDirectory = $Here; $b.IconLocation = 'C:\Windows\System32\shell32.dll,27'; $b.Description = 'Stop Qwen Chat and free RAM/VRAM'; $b.Save()
    Write-Host '  ok: "Qwen Chat" and "Stop Qwen Chat" on the desktop'
}
Write-Host "`nDone. Double-click 'Qwen Chat' on the desktop." -ForegroundColor Green
