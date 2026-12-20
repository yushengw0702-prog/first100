$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    throw "npm not found. Install Node.js 20+ first (tested on Node 24.18.0)."
}
if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    throw ".venv not found. Create the virtualenv and install requirements.txt first."
}

Write-Host "[1/2] Installing Remotion dependencies (remotion/node_modules)..."
npm --prefix remotion install --no-audit --no-fund

Write-Host "[2/2] Installing Playwright ffmpeg for browser recording (cache: runs/.playwright-browsers)..."
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $root "runs\.playwright-browsers"
$env:TEMP = Join-Path $root "runs\.playwright-tmp"
$env:TMP = $env:TEMP
$env:TMPDIR = $env:TEMP
New-Item -ItemType Directory -Force -Path $env:PLAYWRIGHT_BROWSERS_PATH, $env:TEMP | Out-Null
& ".\.venv\Scripts\python.exe" -m playwright install ffmpeg

Write-Host "Done. Edge/Chrome can be used for browser tools; override with PLAYWRIGHT_BROWSER_EXECUTABLE or REMOTION_BROWSER_EXECUTABLE if needed."
