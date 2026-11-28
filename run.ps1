# NeonClipping launcher (Windows). Creates .venv on first run, starts the app, opens the browser.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path .venv/Scripts/python.exe)) {
    python -m venv .venv
    .venv/Scripts/python.exe -m pip install -r requirements.txt
    # streamer-only captions (lipsync.py): MediaPipe without its own OpenCV, which would clash with opencv-python-headless
    .venv/Scripts/python.exe -m pip install --no-deps mediapipe absl-py
}
if (-not $env:NEONCLIPPING_PORT) {
    $port = 8770
    $busy = Get-NetTCPConnection -LocalPort 8770 -State Listen -ErrorAction SilentlyContinue
    if ($busy) { $port = 8771 }
    $env:NEONCLIPPING_PORT = "$port"
}
Start-Process "http://127.0.0.1:$env:NEONCLIPPING_PORT"
.venv/Scripts/python.exe app.py
