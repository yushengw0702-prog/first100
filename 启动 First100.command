#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if [[ ! -x .venv/bin/python ]]; then
  uv venv --python 3.12 .venv
  uv pip install -r requirements.txt
fi

base=http://127.0.0.1:8788
label=local.first100.workspace
workdir="$PWD/runs/participant-public"
umask 077
mkdir -p "$workdir"
log="$workdir/workspace.log"
first100_ready() {
  curl --noproxy '*' -fsS --max-time 2 "$base/api/public-status" >/dev/null 2>&1
}
if ! first100_ready; then
  if nc -z 127.0.0.1 8788; then
    echo "8788 已被其他服务或旧版工作台占用，请先检查该进程。"
    exit 1
  fi
  # A per-session launchd job survives closing Terminal, without running at login.
  if launchctl list "$label" >/dev/null 2>&1; then
    launchctl kickstart "gui/$(id -u)/$label" || true
  else
    launchctl submit -l "$label" -o "$log" -e "$log" -- /bin/zsh -c '
      cd "$1" || exit 1
      export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
      exec .venv/bin/python -m uvicorn opc_agent.study:app --host 127.0.0.1 --port 8788 --no-access-log
    ' first100 "$PWD"
  fi
  for attempt in {1..45}; do
    if first100_ready; then break; fi
    sleep 1
  done
  if ! first100_ready; then
    echo "工作台启动失败，请查看 $log"
    exit 1
  fi
fi
if [[ "${FIRST100_NO_OPEN:-0}" != 1 ]]; then
  open -b com.tabbit-ai.Tabbit "$base/" || open "$base/"
fi
echo "First100 已启动，受访入口状态见 $base/api/public-status"
