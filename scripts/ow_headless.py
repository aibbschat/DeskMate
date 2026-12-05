#!/usr/bin/env python3
"""OpenWorker 现路径的一次性 headless 驱动（对照实验用）。

用途：给 kill criteria 提供「当前路径」的同一提示词基线（工具往返 + wall clock）。
它只跑一轮对话、打印事件摘要，不启动 TUI / sidecar。

用法::

    python scripts/ow_headless.py --workspace . "读 out/task-corpus 下三章并找出矛盾"

沙箱：默认用 ~/.cache/xiaojie-lab 的 COWORKER_STATE_DIR / DESKMATE_DIR
（密钥软链、熔断与账本隔离），可用 --state-dir 覆盖。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("prompt")
    ap.add_argument("--workspace", default=str(ROOT))
    ap.add_argument("--model", default="")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    lab = Path.home() / ".cache" / "xiaojie-lab"
    os.environ.setdefault("COWORKER_STATE_DIR", str(lab / "coworker"))
    os.environ.setdefault("DESKMATE_DIR", str(lab / "deskmate"))
    os.environ.setdefault("OPENWORKER_LAB", "1")

    from coworker.agent import build_code_engine
    from coworker.config import load_config
    from coworker.permissions import Mode
    from coworker.providers.router import ProviderRouter
    from coworker.secrets import SecretStore, state_dir

    cfg = load_config()
    prefs_model = ""
    try:
        prefs_model = json.loads((state_dir() / "prefs.json").read_text(encoding="utf-8")).get(
            "default_model", ""
        )
    except Exception:  # noqa: BLE001
        pass
    model = args.model or prefs_model or cfg.model
    workspace = str(Path(args.workspace).resolve())
    provider = ProviderRouter(SecretStore(), default_provider="openai")

    engine = build_code_engine(
        workspace=workspace,
        model=model,
        mode=Mode.BYPASS_APPROVALS,
        provider=provider,
        memory_off=True,
        session_id=f"bench-{int(time.time())}",
    )

    async def run() -> dict:
        t0 = time.monotonic()
        tool_calls: list[str] = []
        final_text = ""
        error = ""
        async for ev in engine.run(args.prompt):
            name = ev.type.value
            if name == "tool_started":
                tool_calls.append(str(ev.data.get("name") or ev.data.get("tool") or "?"))
            elif name == "assistant_message":
                final_text = str(ev.data.get("content") or ev.data.get("text") or final_text)
            elif name == "error":
                error = str(ev.data)[:500]
        return {
            "mode": "openworker",
            "seconds": round(time.monotonic() - t0, 1),
            "tool_round_trips": len(tool_calls),
            "tools": tool_calls,
            "final_chars": len(final_text),
            "final_tail": final_text[-800:],
            "error": error,
        }

    result = asyncio.run(run())
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(f"seconds={result['seconds']} tools={result['tool_round_trips']} {result['tools']}")
        print(f"error={result['error'] or '-'}")
        print(result["final_tail"])
    return 0 if not result["error"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
