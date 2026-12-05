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
