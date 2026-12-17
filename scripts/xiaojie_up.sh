#!/usr/bin/env bash
# 小桔一键拉起（开机/重启/隔天回来跑这一条；重复运行安全，已在的不重复起）。
#
#   ./scripts/xiaojie_up.sh             # 起齐并打开浏览器
#   ./scripts/xiaojie_up.sh --no-open   # 只起进程，不弹浏览器
#
# 拉起三样：
#   1. 器官服务（4 个 MCP，sidecar）         scripts/xiaojie_services.sh ensure
#   2. openworker-server（后台主动 tick）      :18565
#   3. DSH web（她说话/聊天的地方）           :18400，日志里有 token URL
#
# 不做 launchd（此前已拍板）：重启后双击根目录 `小桔.command`，
# 或在终端跑这一条。日志在 ~/.cache/xiaojie-lab/logs/。
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${PY:-$ROOT/.venv/bin/python}"
SERVER_BIN="${ROOT}/.venv/bin/openworker-server"
LAB="${XIAOJIE_LAB:-$HOME/.cache/xiaojie-lab}"
LOG_DIR="$LAB/logs"
SERVER_PORT="${XIAOJIE_SERVER_PORT:-18565}"
DSH_PORT="${XIAOJIE_DSH_PORT:-18400}"
OPEN_BROWSER=1
[ "${1:-}" = "--no-open" ] && OPEN_BROWSER=0

say() { printf '[xiaojie-up] %s\n' "$*" >&2; }
die() { printf '[xiaojie-up] 错误：%s\n' "$*" >&2; exit 1; }
port_up() { nc -z 127.0.0.1 "$1" >/dev/null 2>&1; }

mkdir -p "$LOG_DIR"

# 1) 器官服务
"$ROOT/scripts/xiaojie_services.sh" ensure || die "器官服务没起来；看 $LOG_DIR/*.log"

# 2) P5 实测快照（必须在 openworker-server 启动前跑！）
#    心跳文件只留当天一份；关机/重启不会清它，但 server 一 tick 就会把日期
#    翻到今天、昨天的 tick/judge 归零。趁它没起把上一个活跃日定稿。
#    脚本只读、失败不影响启动；无缺失时是空跑。
"$ROOT/.venv/bin/python" "$ROOT/scripts/p5_snapshot.py" \
  >>"$LOG_DIR/p5-snapshot.log" 2>&1 || true

# 2) OpenWorker server（后台主动 tick 的唯一驱动）
if port_up "$SERVER_PORT"; then
  say "openworker-server 已在 ${SERVER_PORT}"
else
  [ -x "$SERVER_BIN" ] || die "找不到 $SERVER_BIN（先装好 .venv）"
  say "启动 openworker-server（${SERVER_PORT}）…"
  # PYTHONPATH 必须指向本仓库：共享 .venv 的 console script 默认会 import 到
  # 上游 ~/workspace/openworker/coworker（没有 DSH 双写与 P5 逻辑）。
  # 用 xiaojie_detach.py（start_new_session）而不是 nohup：nohup 只挡 SIGHUP，
  # 挡不住“父进程退出/进程组被杀”连坐（12-17 14:19 OpenCode 退出把从它 shell
  # 起的 openworker-server 一起带走，主动 tick 停了 5 小时）。
  "$PY" "$ROOT/scripts/xiaojie_detach.py" "$LOG_DIR/openworker-server.log" -- \
    env PYTHONPATH="$ROOT" "$SERVER_BIN" --cwd "$ROOT" --port "$SERVER_PORT" \
    >/dev/null || die "openworker-server 拉不起来"
  ok=0
  for i in $(seq 1 40); do
    if port_up "$SERVER_PORT"; then ok=1; break; fi
    sleep 1
  done
  if [ "$ok" != 1 ]; then
    say "openworker-server 起不来，末 8 行日志："
    tail -8 "$LOG_DIR/openworker-server.log" >&2 || true
    die "openworker-server 未就绪"
  fi
  say "openworker-server 就绪（${i}s）"
fi

# 3) DSH web
DSH_LOG="$LOG_DIR/dsh-web.log"
DSH_LOG_START=0
[ -f "$DSH_LOG" ] && DSH_LOG_START=$(wc -c <"$DSH_LOG" | tr -d ' ')
DSH_LAUNCHED=0
if port_up "$DSH_PORT"; then
  say "DSH web 已在 ${DSH_PORT}"
else
  say "启动 DSH web（${DSH_PORT}）…"
  "$PY" "$ROOT/scripts/xiaojie_detach.py" "$DSH_LOG" -- \
    "$ROOT/scripts/xiaojie_dsh.sh" --no-serve --port "$DSH_PORT" --no-open \
    >/dev/null || die "DSH web 拉不起来"
  DSH_LAUNCHED=1
  ok=0
  for i in $(seq 1 60); do
    if port_up "$DSH_PORT"; then ok=1; break; fi
    sleep 1
  done
  if [ "$ok" != 1 ]; then
    say "DSH web 起不来，末 8 行日志："
    tail -8 "$DSH_LOG" >&2 || true
    die "DSH web 未就绪"
  fi
  say "DSH web 就绪（${i}s）"
fi

# token 每次启动都变：刚拉起的进程只认这次启动之后写进日志的 URL，
# 否则会抓到上一次残留的 token（12-17 实测重启后脚本打印了旧地址）。
URL=""
for i in $(seq 1 15); do
  if [ "$DSH_LAUNCHED" = 1 ]; then
    URL="$(tail -c +$((DSH_LOG_START + 1)) "$DSH_LOG" 2>/dev/null \
      | grep -o "http://127.0.0.1:${DSH_PORT}/?token=[A-Za-z0-9_-]*" | tail -1)"
  else
    URL="$(grep -o "http://127.0.0.1:${DSH_PORT}/?token=[A-Za-z0-9_-]*" "$DSH_LOG" 2>/dev/null | tail -1)"
  fi
  [ -n "$URL" ] && break
  sleep 1
done
if [ -n "$URL" ]; then
  printf '%s\n' "$URL" >"$LAB/dsh-url.txt"
  if [ "$OPEN_BROWSER" = 1 ] && command -v open >/dev/null 2>&1; then
    open "$URL" >/dev/null 2>&1 || true
  fi
else
  say "提示：日志里还没见到 DSH token URL；等几秒看 $DSH_LOG"
fi

say "已就绪：器官 4 个 / openworker-server :${SERVER_PORT} / DSH :${DSH_PORT}"
[ -n "${URL:-}" ] && say "DSH 地址：${URL}"
