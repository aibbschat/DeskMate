#!/usr/bin/env bash
# 启动小桔 DSH profile：模型 overlay 由 prefs.json/SecretStore 生成，
# 密钥只在本进程环境里存在，不写进任何配置文件。
#
# 用法：
#   scripts/run_xiaojie_dsh.sh                      # web
#   scripts/run_xiaojie_dsh.sh --no-open --port 7000
#   PROFILE=xiaojie-headless scripts/run_xiaojie_dsh.sh "回答两个字：收到"
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PY="${ROOT}/.venv/bin/python"
PROFILE="${PROFILE:-xiaojie}"
DSH="${DSH:-$HOME/.npm-global/bin/dsh}"
OVERLAY="$HOME/.dsh/profiles/${PROFILE}/generated.model.patch.yml"

# 隔离全局指令与编码技能：小桔的人设只来自 persona.py。
# - ~/.dsh/AGENTS.md 是「二蛋」的全局人格 + 灵枢说明，会在每次会话自动注入；
# - ~/.agents/skills 是 devops/react/jest 等编码技能，对小桔是纯噪声。
# 做法：影子 DSH_HOME（除 AGENTS.md 外全部软链回真身）+ 空 agents home，
# 不改动任何全局文件。
SHADOW="$HOME/.cache/xiaojie-lab/dsh-home"
AGENTS_HOME="$HOME/.cache/xiaojie-lab/agents-home"
mkdir -p "$SHADOW" "$AGENTS_HOME"
for entry in "$HOME"/.dsh/* "$HOME"/.dsh/.[!.]*; do
  [ -e "$entry" ] || continue
  name="$(basename "$entry")"
  [ "$name" = "AGENTS.md" ] && continue
  [ -e "$SHADOW/$name" ] || ln -s "$entry" "$SHADOW/$name"
done
rm -f "$SHADOW/AGENTS.md"
export DSH_HOME="$SHADOW"
export DSH_AGENTS_HOME="$AGENTS_HOME"

"$PY" scripts/gen_xiaojie_dsh_overlay.py --output "$OVERLAY" >&2

# 密钥从 canonical SecretStore 读出，只进入本进程环境。
export XIAOJIE_LLM_API_KEY="$("$PY" - <<'PY'
import json, os, sys
from pathlib import Path
sys.path.insert(0, os.getcwd())
from coworker.providers.registry import get_descriptor
from coworker.secrets import SecretStore
from deskmate.memory.llm import state_dir

model = os.environ.get("DESKMATE_BOT_MODEL", "").strip()
if not model:
    model = json.loads((state_dir() / "prefs.json").read_text(encoding="utf-8")).get("default_model", "")
prefix = model.split(":", 1)[0] if ":" in model else ""
profile = SecretStore().get(f"provider:{prefix}")
print((profile or {}).get("api_key", ""))
PY
)"

exec "$DSH" --profile "$PROFILE" --patch "$OVERLAY" "$@"
