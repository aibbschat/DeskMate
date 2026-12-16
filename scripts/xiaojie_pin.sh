#!/usr/bin/env bash
# 记录本次可复现基线（工程计划 P0）：版本 + 真实运行时路径，全部贴原始输出，不写结论。
#
#   scripts/xiaojie_pin.sh          # 写入 docs/ops/xiaojie-pin.md
#   scripts/xiaojie_pin.sh --print  # 只打印，不写文件
#
# 为什么要记录 node 的绝对路径：本机有三份 node，dsh 的 shebang 是 #!/usr/bin/env node，
# 谁在 PATH 前就用谁。同一个 dsh 版本在不同 shell 里可能跑在不同运行时上。
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

OUT="$ROOT/docs/ops/xiaojie-pin.md"
DSH="${DSH:-$HOME/.npm-global/bin/dsh}"
MODE="${1:-write}"

raw() { # 原始输出，失败也给一行
  local label="$1"; shift
  printf '\n### %s\n\n```\n$ %s\n' "$label" "$*"
  "$@" 2>&1 || printf '[exit %s]\n' "$?"
  printf '```\n'
}

body() {
  printf '# 小桔迁移 · 可复现基线\n\n'
  printf '生成时间：%s\n\n' "$(date '+%Y-%m-%d %H:%M:%S %Z')"
  printf '本文件由 `scripts/xiaojie_pin.sh` 生成，不手改。\n'

  raw "dsh 版本" "$DSH" --version
  raw "dsh 路径" command -v "$DSH"
  raw "dsh 安装位置与时间" ls -ld "$("$ROOT/.venv/bin/python" -c 'import os,sys;print(os.path.dirname(os.path.realpath(sys.argv[1])))' "$DSH")"

  printf '\n### node（PATH 顺序）\n\n```\n$ which -a node\n'
  which -a node 2>&1 || true
  printf '```\n'
  printf '\n### node 版本（当前 shell 实际使用的那个）\n\n```\n$ node -v\n'
  node -v 2>&1 || true
  printf '```\n'
  printf '\n### 三份 node 逐一实测\n\n```\n'
  for n in "$HOME/.local/bin/node" /usr/local/bin/node /usr/bin/node; do
    [ -x "$n" ] || continue
    printf '%s → %s\n' "$n" "$("$n" -v 2>&1)"
  done
  [ -x "$HOME/.hermes/node/bin/node" ] && printf '%s → %s\n' "$HOME/.hermes/node/bin/node" "$("$HOME/.hermes/node/bin/node" -v 2>&1)"
  printf '```\n'

  raw "python" .venv/bin/python -V
  raw "pytest" .venv/bin/python -m pytest --version
  raw "git 分支" git rev-parse --abbrev-ref HEAD
  raw "git HEAD" git rev-parse HEAD
  raw "dsh preset 快照（升级 diff 的基准）" ls -l \
    "$HOME/.npm-global/lib/node_modules/@deepseek-ai/dsh/node_modules/@deepseek-ai/dsh-web-app/presets"

  printf '\n## 升级时怎么用\n\n'
  printf '1. 升级前后各跑一次本脚本，diff 两份基线。\n'
  printf '2. 先看 `dsh 版本` 与 `node 版本` 是否同时变了——只变一个更容易归因。\n'
  printf '3. `presets/` 的 mtime 变了，说明上游改了标准插件列表，必须同步我们的 patch。\n'
  printf '4. 跑 `scripts/xiaojie_gate.sh` 全绿，再谈升级完成。\n'
}

if [ "$MODE" = "--print" ]; then
  body
else
  mkdir -p "$(dirname "$OUT")"
  body >"$OUT"
  printf '已写入 %s\n' "$OUT" >&2
fi
