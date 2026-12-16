#!/usr/bin/env bash
# 小桔迁移门禁（工程计划 P0）：一条命令回答「现在这套东西还是好的吗」。
#
#   scripts/xiaojie_gate.sh               # 全跑（不含端口硬判定）
#   scripts/xiaojie_gate.sh --with-services  # 器官没起就算失败
#   scripts/xiaojie_gate.sh --quick       # 跳过 pytest（只跑插件与数据）
#
# 六道门：
#   1 插件单测（每题文件一个 node --test）
#   2 插件行数预算（E4：单插件手写 ≤300 行）
#   3 Python 主动性测试（pytest -k "proactive or proactivity"）
#   4 真相源只读可访问（关键表在、计数取得到）
#   5 profile 漂移（仓库 dsh-profiles/ vs ~/.dsh/profiles/）
#   6 器官端口（默认只报告，--with-services 才硬判定）
#
# 任何一道红，退出码非 0。离线可跑，不调 LLM，不写任何状态。
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="${ROOT}/.venv/bin/python"
PROFILE="${PROFILE:-xiaojie}"
LAB="${XIAOJIE_LAB:-$HOME/.cache/xiaojie-lab}"
REPO_PROFILE="$ROOT/dsh-profiles/${PROFILE}"
INSTALLED="$HOME/.dsh/profiles/${PROFILE}"
DESKMATE_DIR_="${DESKMATE_DIR:-$HOME/.deskmate}"
LOG_DIR="$LAB/logs"

WITH_SERVICES=0
QUICK=0
for arg in "$@"; do
  case "$arg" in
    --with-services) WITH_SERVICES=1 ;;
    --quick) QUICK=1 ;;
    -h|--help) sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "未知参数：$arg" >&2; exit 2 ;;
  esac
done

PASS=0; FAIL=0; WARN=0
ok()   { PASS=$((PASS+1)); printf '  ✓ %s\n' "$*"; }
bad()  { FAIL=$((FAIL+1)); printf '  ✗ %s\n' "$*"; }
warn() { WARN=$((WARN+1)); printf '  ! %s\n' "$*"; }
hdr()  { printf '\n%s\n' "$*"; }

# ---------- 1 插件单测 ----------
hdr "[1] 插件单测"
shopt -s nullglob
for dir in "$ROOT"/dsh-plugins/*/; do
  plugin="$(basename "$dir")"
  tests=("$dir"test/*.test.js)
  if [ ${#tests[@]} -eq 0 ]; then
    warn "$plugin 没有测试"
    continue
  fi
  out="$(cd "$dir" && node --test "test/*.test.js" 2>&1)"
  if printf '%s' "$out" | grep -qE '^# fail 0$'; then
    n="$(printf '%s' "$out" | grep -E '^# pass ' | awk '{print $3}')"
    ok "${plugin}（${n} 条）"
  else
    bad "$plugin"
    printf '%s\n' "$out" | grep -E '^not ok|^# fail' | head -5 | sed 's/^/      /'
  fi
done
shopt -u nullglob

# ---------- 2 行数预算 ----------
hdr "[2] 插件行数预算（E4 单插件 ≤300 行）"
for f in "$ROOT"/dsh-plugins/*/index.js; do
  [ -e "$f" ] || continue
  n="$(wc -l <"$f" | tr -d ' ')"
  plugin="$(basename "$(dirname "$f")")"
  if [ "$n" -le 300 ]; then ok "$plugin $n 行"; else bad "${plugin} ${n} 行，超预算（业务规则可能漏进插件）"; fi
done

# ---------- 3 pytest ----------
hdr "[3] Python 主动性测试"
if [ "$QUICK" = 1 ]; then
  warn "跳过（--quick）"
else
  out="$("$PY" -m pytest tests/ -k "proactive or proactivity" -q 2>&1)"
  tail="$(printf '%s' "$out" | tail -3 | tr '\n' ' ')"
  if printf '%s' "$out" | grep -qE '[0-9]+ (passed|passed,)'; then
    if printf '%s' "$out" | grep -qE '[1-9][0-9]* failed'; then
      bad "pytest 有失败：$tail"
    else
      ok "pytest：$tail"
    fi
  else
    bad "pytest 没跑成"
    printf '%s\n' "$out" | tail -8 | sed 's/^/      /'
  fi
fi

# ---------- 4 真相源 ----------
hdr "[4] 真相源只读可访问"
if [ ! -f "$DESKMATE_DIR_/deskmate.db" ]; then
  bad "找不到 $DESKMATE_DIR_/deskmate.db"
else
  "$PY" - "$DESKMATE_DIR_/deskmate.db" <<'PY'
import sqlite3, sys
db = sys.argv[1]
need = ["proactive_ledger", "profile_items", "memory_chunks", "emotion_log", "known_persons", "json_blobs"]
try:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
except Exception as e:
    print(f"  ✗ 打不开：{e}")
    raise SystemExit(1)
have = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
missing = [t for t in need if t not in have]
if missing:
    print(f"  ✗ 缺表：{', '.join(missing)}")
    raise SystemExit(1)
counts = {t: con.execute(f'select count(*) from "{t}"').fetchone()[0] for t in need}
print("  ✓ 只读打开成功；" + "，".join(f"{k}={v}" for k, v in counts.items()))
PY
  if [ $? -eq 0 ]; then PASS=$((PASS+1)); else FAIL=$((FAIL+1)); fi
fi

# ---------- 5 profile 漂移 ----------
hdr "[5] profile 漂移（仓库 → ~/.dsh）"
if [ ! -d "$REPO_PROFILE" ]; then
  bad "仓库里没有 $REPO_PROFILE"
else
  shopt -s nullglob
  drift=0
  for f in "$REPO_PROFILE"/*.yml; do
    name="$(basename "$f")"
    if [ ! -f "$INSTALLED/$name" ]; then
      warn "$name 尚未安装（scripts/xiaojie_dsh.sh --sync-profile）"
      drift=1
    elif ! diff -q "$f" "$INSTALLED/$name" >/dev/null; then
      warn "$name 与部署副本不一致"
      diff "$f" "$INSTALLED/$name" | head -6 | sed 's/^/      /'
      drift=1
    fi
  done
  shopt -u nullglob
  [ "$drift" = 0 ] && ok "仓库与部署副本一致"
fi

# ---------- 6 器官端口 ----------
hdr "[6] 器官端口"
for pair in "perception:18093" "novel-memory:18094" "brain-review:18095"; do
  name="${pair%%:*}"; port="${pair##*:}"
  if nc -z 127.0.0.1 "$port" 2>/dev/null; then
    ok "$name $port up"
  else
    if [ "$WITH_SERVICES" = 1 ]; then bad "$name $port down"; else warn "${name} ${port} down（未要求硬判定）"; fi
  fi
done

# ---------- 汇总 ----------
printf '\n%s\n' "────────────────────────────────────────"
printf '通过 %d  失败 %d  提示 %d\n' "$PASS" "$FAIL" "$WARN"
if [ -d "$LOG_DIR" ]; then printf '日志目录 %s\n' "$LOG_DIR"; fi
[ "$FAIL" = 0 ] || exit 1
