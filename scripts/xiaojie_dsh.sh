#!/usr/bin/env bash
# 小桔 DSH 统一入口（工程计划 P0）。
#
# 一条命令做完全部前置：起三个器官服务 → 生成模型 overlay → 隔离全局人格 →
# 挂插件 → 起 DSH。密钥只在进程环境里存在，不落盘。
#
# 用法：
#   scripts/xiaojie_dsh.sh                      # 起服务 + 开 web（默认 18400）
#   scripts/xiaojie_dsh.sh --port 7000 --no-open
#   scripts/xiaojie_dsh.sh --services           # 只起器官，然后退出
#   scripts/xiaojie_dsh.sh --status             # 打印现状，不起任何东西
#   scripts/xiaojie_dsh.sh --sync-profile       # 把仓库里的 profile 同步到 ~/.dsh
#   scripts/xiaojie_dsh.sh --no-serve           # 器官已由外部常驻，跳过
#   scripts/xiaojie_dsh.sh "回答两个字：收到"    # 其余参数原样透传给 dsh
#
# 环境变量：
#   PROFILE=xiaojie            DSH profile 名
#   DSH=/path/to/dsh           可执行文件
#   XIAOJIE_LAB=~/.cache/xiaojie-lab   lab 目录（影子 home / 日志 / 队列）
#   DESKMATE_DIR=...           覆盖后插件读的不是生产库（默认就是生产 ~/.deskmate，只读）
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="${ROOT}/.venv/bin/python"
PROFILE="${PROFILE:-xiaojie}"
DSH="${DSH:-$HOME/.npm-global/bin/dsh}"
LAB="${XIAOJIE_LAB:-$HOME/.cache/xiaojie-lab}"
LOG_DIR="$LAB/logs"
OVERLAY="$HOME/.dsh/profiles/${PROFILE}/generated.model.patch.yml"
REPO_PROFILE="$ROOT/dsh-profiles/${PROFILE}"

# 端口登记：与 docs/ops/xiaojie-brain-kickoff.md 保持一致，不随机。
PORT_PERCEPTION=18093
PORT_NOVEL=18094
PORT_REVIEW=18095
PORT_MEMORY=18096

DO_SERVE=1
DO_STATUS=0
DO_SERVICES_ONLY=0
DO_SYNC_PROFILE=0
DSH_ARGS=()

while [ $# -gt 0 ]; do
  case "$1" in
    --no-serve) DO_SERVE=0; shift ;;
    --services) DO_SERVICES_ONLY=1; shift ;;
    --status) DO_STATUS=1; shift ;;
    --sync-profile) DO_SYNC_PROFILE=1; shift ;;
    -h|--help) sed -n '2,26p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) DSH_ARGS+=("$1"); shift ;;
  esac
done

say() { printf '[xiaojie] %s\n' "$*" >&2; }
die() { printf '[xiaojie] 错误：%s\n' "$*" >&2; exit 1; }

port_up() { nc -z 127.0.0.1 "$1" 2>/dev/null; }

# 启动自检（P2）：全局 ~/.dsh/AGENTS.md 是「二蛋」人格，直接 dsh 启动会被注入。
# 本入口用影子 DSH_HOME 隔离它——但发现它就要告警，提醒别绕过入口裸启。
check_global_agents() {
  local g="$HOME/.dsh/AGENTS.md"
  if [ -f "$g" ] && grep -q "二蛋" "$g" 2>/dev/null; then
    say "自检：检测到全局 ~/.dsh/AGENTS.md（含「二蛋」人格）。本入口用影子 DSH_HOME 隔离它；直接 dsh 启动会注入，请走本入口。"
  fi
}

print_status() {
  printf 'profile      %s\n' "$PROFILE"
  printf 'dsh          %s (%s)\n' "$("$DSH" --version 2>/dev/null || echo '取不到')" "$DSH"
  printf 'node         %s (%s)\n' "$(node -v)" "$(command -v node)"
  printf 'python       %s\n' "$("$PY" -V 2>&1)"
  printf 'overlay      %s %s\n' "$OVERLAY" "$([ -f "$OVERLAY" ] && echo 存在 || echo 缺失)"
  printf '仓库 profile %s %s\n' "$REPO_PROFILE" "$([ -d "$REPO_PROFILE" ] && echo 存在 || echo 缺失)"
  for pair in "perception:$PORT_PERCEPTION" "novel-memory:$PORT_NOVEL" "brain-review:$PORT_REVIEW" "memory:$PORT_MEMORY"; do
    name="${pair%%:*}"; port="${pair##*:}"
    if port_up "$port"; then
      printf '  %-14s %s  up\n' "$name" "$port"
    else
      printf '  %-14s %s  down\n' "$name" "$port"
    fi
  done
  printf 'DESKMATE_DIR %s\n' "${DESKMATE_DIR:-$HOME/.deskmate（默认，生产库，只读）}"
}

# 器官服务由 sidecar 脚本管理（scripts/xiaojie_services.sh）：本机 nohup 脱离，
# 云侧 systemd 拉同一入口；都不作为 DSH 的子进程。这里只 ensure。
start_services() {
  "$ROOT/scripts/xiaojie_services.sh" ensure
}

# P3 闸门：任何器官没起来就不启动 DSH（fail-closed）。
# 上游 failOnStartupError:true 只拒绝该 MCP 插件激活、不中止进程（dsh 只打
# warning 仍退出 0）；所以在入口这层用端口/进程状态硬拦，并把缺哪个说清楚。
verify_services() {
  local out
  if ! out="$("$ROOT/scripts/xiaojie_services.sh" status 2>&1)"; then
    die "器官服务未就绪，拒绝启动 DSH（fail-closed）：
$out
先跑 scripts/xiaojie_services.sh ensure"
  fi
}

# 仓库是 profile 的唯一源；~/.dsh 里的是部署副本。
sync_profile() {
  [ -d "$REPO_PROFILE" ] || die "仓库里没有 $REPO_PROFILE"
  local dst="$HOME/.dsh/profiles/${PROFILE}"
  mkdir -p "$dst"
  for f in "$REPO_PROFILE"/*.yml; do
    [ -e "$f" ] || continue
    cp "$f" "$dst/$(basename "$f")"
    say "同步 $(basename "$f") → $dst"
  done
}

# 隔离全局指令与编码技能：小桔的人设只来自 persona.py。
# ~/.dsh/AGENTS.md 是「二蛋」的全局人格，~/.agents/skills 是编码技能，都是噪声。
# 做法：影子 DSH_HOME（除 AGENTS.md 外全部软链回真身）+ 空 agents home，不动全局文件。
isolate_home() {
  local shadow="$LAB/dsh-home" agents_home="$LAB/agents-home"
  mkdir -p "$shadow" "$agents_home"
  local entry name
  for entry in "$HOME"/.dsh/* "$HOME"/.dsh/.[!.]*; do
    [ -e "$entry" ] || continue
    name="$(basename "$entry")"
    [ "$name" = "AGENTS.md" ] && continue
    [ -e "$shadow/$name" ] || ln -s "$entry" "$shadow/$name"
  done
  rm -f "$shadow/AGENTS.md"
  export DSH_HOME="$shadow"
  export DSH_AGENTS_HOME="$agents_home"
}

gen_overlay() {
  "$PY" scripts/gen_xiaojie_dsh_overlay.py --output "$OVERLAY" >&2
}

export_api_key() {
  # 从 canonical SecretStore 读，只进本进程环境，不写任何文件。
  export XIAOJIE_LLM_API_KEY="$("$PY" - <<'PY'
import json, os, sys
sys.path.insert(0, os.getcwd())
from coworker.secrets import SecretStore
from deskmate.memory.llm import state_dir

model = os.environ.get("DESKMATE_BOT_MODEL", "").strip()
if not model:
    try:
        model = json.loads((state_dir() / "prefs.json").read_text(encoding="utf-8")).get("default_model", "")
    except Exception:
        model = ""
prefix = model.split(":", 1)[0] if ":" in model else ""
profile = SecretStore().get(f"provider:{prefix}")
print((profile or {}).get("api_key", ""))
PY
)"
  [ -n "${XIAOJIE_LLM_API_KEY:-}" ] || say "警告：没取到 API key，模型调用会失败"
}

if [ "$DO_STATUS" = 1 ]; then
  print_status
  check_global_agents
  exit 0
fi

[ -x "$PY" ] || die "找不到 ${PY}（先 python -m venv .venv && pip install -e .）"
[ -x "$DSH" ] || die "找不到 ${DSH}（设 DSH=/path/to/dsh）"

if [ "$DO_SYNC_PROFILE" = 1 ]; then
  sync_profile
  exit 0
fi

if [ "$DO_SERVE" = 1 ]; then
  start_services || die "器官服务没起来，闭环必然跑不通"
fi
verify_services
if [ "$DO_SERVICES_ONLY" = 1 ]; then
  say "器官已就绪，按要求停在这里"
  exit 0
fi

check_global_agents
gen_overlay
# 人物骨架：Python 侧脱敏 + 指纹校验后渲染成插件读的成品。失败不阻塞（少一段上下文而已）。
"$PY" scripts/person_skeleton_check.py --render >/dev/null 2>&1 || say "警告：人物骨架渲染失败，本轮没有个人上下文"
export_api_key
isolate_home

PATCHES=(--patch "$OVERLAY")
# 后端插件（dsh-plugins/）与客户端 UI 插件（dsh-client-plugins/）分开两仓：
# 前者受门禁 300 行/服务端单测约束，后者只是浏览器皮肤，不参与服务端加载。
# 默认加载晨雾皮肤 xiaojie-ui；要对比校样皮肤：XJ_CLIENT_PLUGINS=xiaojie-proof。
# （多套皮肤同时挂会抢 single slot、互相覆盖 token；必须二选一。）
CLIENT_PLUGIN="${XJ_CLIENT_PLUGINS:-xiaojie-ui}"
for p in "$ROOT"/dsh-plugins/*/mount.patch.yml "$ROOT"/dsh-client-plugins/*/cordis.patch.yml; do
  [ -e "$p" ] || continue
  case "$p" in
    */dsh-client-plugins/*)
      case "$p" in */dsh-client-plugins/"${CLIENT_PLUGIN}"/*) ;; *) continue ;; esac ;;
  esac
  PATCHES+=(--patch "$p")
done

say "启动 DSH：${DSH_ARGS[*]:-web}"
exec "$DSH" --profile "$PROFILE" "${PATCHES[@]}" "${DSH_ARGS[@]}"
