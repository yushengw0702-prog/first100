@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -m opc_agent web --host 127.0.0.1 --port 8787
) else (
  python -m opc_agent web --host 127.0.0.1 --port 8787
)
pause
