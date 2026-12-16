#!/usr/bin/env bash
# 小桔器官服务 sidecar：常驻的本机 MCP 服务（不属于 DSH 子进程）。
#
#   scripts/xiaojie_services.sh ensure            # 缺哪个起哪个（xiaojie_dsh.sh 启动时调）
#   scripts/xiaojie_services.sh start             # 起全部（已在的跳过）
#   scripts/xiaojie_services.sh stop [name]       # 停全部 / 停一个
#   scripts/xiaojie_services.sh restart [name]
#   scripts/xiaojie_services.sh status [name]     # 有 down 时退出码 1
#
# 端口登记（与 docs/ops/xiaojie-brain-kickoff.md 一致，不随机）：
#   perception    18093  deskmate.perception.server
#   novel-memory  18094  deskmate.novel_memory.server
#   brain-review  18095  deskmate.mcp.review_server
#   memory        18096  deskmate.memory.server --read-only
#
# 为什么单独一个 sidecar 脚本：
#   - DSH 重启/升级不能把器官带走（这里用 nohup 脱离，日志/端口可查）；
#   - 本地不用 launchd（macOS 不再常驻自定义 LaunchAgent），云侧由 systemd 拉起同一入口；
#   - `xiaojie_dsh.sh` 只「ensure」，不重复写一套起停逻辑。
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${PY:-$ROOT/.venv/bin/python}"
LAB="${XIAOJIE_LAB:-$HOME/.cache/xiaojie-lab}"
LOG_DIR="$LAB/logs"

# name|port|module|extra
SERVICES=(
  "perception|18093|deskmate.perception.server|"
  "novel-memory|18094|deskmate.novel_memory.server|"
  "brain-review|18095|deskmate.mcp.review_server|"
  "memory|18096|deskmate.memory.server|--read-only"
)

say() { printf '[xiaojie-services] %s\n' "$*" >&2; }

port_up() { nc -z 127.0.0.1 "$1" >/dev/null 2>&1; }
port_pid() { lsof -nP -iTCP:"$1" -sTCP:LISTEN -t 2>/dev/null | head -1; }

service_rows() {
  local filter="${1:-}" row name
  for row in "${SERVICES[@]}"; do
    name="${row%%|*}"
    if [ -n "$filter" ] && [ "$name" != "$filter" ]; then continue; fi
    printf '%s\n' "$row"
  done
}

start_one() {
  local row="$1" name port module extra
  IFS='|' read -r name port module extra <<<"$row"
  if port_up "$port"; then
    say "$name 已在 $port"
    return 0
  fi
  mkdir -p "$LOG_DIR"
  say "启动 ${name}（${port}）…"
  local args=()
  [ -n "$extra" ] && args+=("$extra")
  # shellcheck disable=SC2086
  PYTHONPATH="$ROOT" nohup "$PY" -m "$module" --transport streamable-http --port "$port" ${extra:+$extra} \
    >>"$LOG_DIR/$name.log" 2>&1 </dev/null &
  local pid=$! i
  for i in $(seq 1 40); do
    if port_up "$port"; then
      say "$name 就绪（${i}s，pid $(port_pid "$port")）"
      return 0
    fi
    if ! kill -0 "$pid" 2>/dev/null; then
      break
    fi
    sleep 1
  done
  say "$name 起不来，看 $LOG_DIR/$name.log"
  tail -5 "$LOG_DIR/$name.log" >&2 2>/dev/null || true
  return 1
}

stop_one() {
  local row="$1" name port module extra pid i
  IFS='|' read -r name port module extra <<<"$row"
  pid="$(port_pid "$port")"
  if [ -z "$pid" ]; then
    say "$name 没在跑（$port）"
    return 0
  fi
  say "停 ${name}（pid ${pid}）…"
  kill "$pid" 2>/dev/null || true
  for i in $(seq 1 10); do
    port_up "$port" || { say "$name 已停"; return 0; }
    sleep 1
  done
  kill -9 "$pid" 2>/dev/null || true
  sleep 1
  if port_up "$port"; then
    say "$name 停不下来（$port 仍被占用）"
    return 1
  fi
  say "$name 已停（强制）"
}

status() {
  local filter="${1:-}" row name port module extra rc=0 pid
  for row in $(service_rows "$filter"); do
    IFS='|' read -r name port module extra <<<"$row"
    if port_up "$port"; then
      pid="$(port_pid "$port")"
      printf '  %-14s %s  up   (pid %s)\n' "$name" "$port" "${pid:-?}"
    else
      printf '  %-14s %s  down\n' "$name" "$port"
      rc=1
    fi
  done
  if [ -n "$filter" ] && [ -z "$(service_rows "$filter")" ]; then
    say "未知服务：$filter"
    return 2
  fi
  return "$rc"
}

cmd="${1:-status}"
name="${2:-}"
case "$cmd" in
  ensure|start)
    if [ -n "$name" ] && [ -z "$(service_rows "$name")" ]; then say "未知服务：$name"; exit 2; fi
    rc=0
    for row in $(service_rows "$name"); do
      start_one "$row" || rc=1
    done
    exit "$rc"
    ;;
  stop)
    if [ -n "$name" ] && [ -z "$(service_rows "$name")" ]; then say "未知服务：$name"; exit 2; fi
    rc=0
    for row in $(service_rows "$name"); do
      stop_one "$row" || rc=1
    done
    exit "$rc"
    ;;
  restart)
    if [ -n "$name" ] && [ -z "$(service_rows "$name")" ]; then say "未知服务：$name"; exit 2; fi
    rc=0
    for row in $(service_rows "$name"); do
      stop_one "$row" || rc=1
    done
    for row in $(service_rows "$name"); do
      start_one "$row" || rc=1
    done
    exit "$rc"
    ;;
  status)
    echo "小桔器官服务（sidecar）："
    status "$name"
    exit $?
    ;;
  -h|--help|help)
    sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//'
    exit 0
    ;;
  *)
    say "未知子命令：$cmd（可用：ensure/start/stop/restart/status）"
    exit 2
    ;;
esac
