param(
  [int]$Port = 8787
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$env:PYTHONUTF8 = "1"
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
  $python = "python"
}
Write-Host "OPC 助理启动中：http://127.0.0.1:$Port"
& $python -m opc_agent web --host 127.0.0.1 --port $Port
