#!/usr/bin/env python3
"""黄金闭环计时：同一本书同一章，跑 CLI 与 DSH 两条路径，记录 wall clock 与工具往返。

用途：给 kill criteria 提供可复现的数据（判据见
``docs/小桔大脑迁移DSH技术方案_2026-12-06.md`` §6）。它**不做判断**，只产出表格。

前置：
- CLI 模式：无。
- DSH 模式：三个器官服务已在跑（端口见 docs/ops/xiaojie-brain-kickoff.md）。

用法::

    python scripts/brain_loop_bench.py --mode cli --book 夜不收：绝命救援 --chapters 1
    python scripts/brain_loop_bench.py --mode dsh --book 夜不收：绝命救援 --chapters 1 --runs 2
    python scripts/brain_loop_bench.py --mode both --out out/bench.json

注意：这是真实 LLM 调用，会花钱；默认只跑 1 次。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = ROOT / ".venv" / "bin" / "python"
LAUNCHER = ROOT / "scripts" / "run_xiaojie_dsh.sh"


def _base_env() -> dict:
    env = os.environ.copy()
    lab = Path.home() / ".cache" / "xiaojie-lab"
    env.setdefault("COWORKER_STATE_DIR", str(lab / "coworker"))
    env.setdefault("DESKMATE_DIR", str(lab / "deskmate"))
    env["PYTHONPATH"] = str(ROOT)
    return env


def run_cli(book: str, chapters: str, out: Path) -> dict:
    cmd = [
        str(PY), "-m", "deskmate.brain.review",
        "--book", book, "--chapters", chapters, "--out", str(out),
    ]
    t0 = time.monotonic()
    proc = subprocess.run(cmd, cwd=str(ROOT), env=_base_env(), capture_output=True, text=True)
    return {
        "mode": "cli",
        "seconds": round(time.monotonic() - t0, 1),
        "exit": proc.returncode,
        "tool_round_trips": 0,  # CLI 里工具调用是进程内函数，不是模型往返
        "output": str(out),
        "stderr_tail": proc.stderr.strip().splitlines()[-1:] or [],
    }


def run_dsh(book: str, chapters: str, prompt_extra: str) -> dict:
    prompt = (
        f"用 brain-review 的 MCP 工具审校《{book}》第 {chapters} 章："
        f"先 brain_list_books 确认书名，再 brain_review_book(book='{book}', chapters='{chapters}')。"
        "必须使用工具，不要自己读文件。最后原样贴出审校结果。"
    )
    if prompt_extra:
        prompt += " " + prompt_extra
    env = _base_env()
    env["PROFILE"] = "xiaojie-headless"
    cmd = [str(LAUNCHER), "--json", prompt]
    t0 = time.monotonic()
    proc = subprocess.run(cmd, cwd=str(ROOT), env=env, capture_output=True, text=True)
    seconds = round(time.monotonic() - t0, 1)

    tool_calls = 0
    final = ""
    errors: list[str] = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = ev.get("type")
        if kind == "tool_call":
            tool_calls += 1
        elif kind == "final":
            final = str(ev.get("text") or "")
        elif kind == "error":
            errors.append(str(ev))
    return {
        "mode": "dsh",
        "seconds": seconds,
        "exit": proc.returncode,
        "tool_round_trips": tool_calls,
        "final_chars": len(final),
        "errors": errors,
        "stderr_tail": proc.stderr.strip().splitlines()[-2:],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mode", choices=["cli", "dsh", "both"], default="both")
    ap.add_argument("--book", required=True)
    ap.add_argument("--chapters", default="1")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--prompt-extra", default="")
    ap.add_argument("--out", type=Path, help="把结果写成 JSON")
    args = ap.parse_args()

    out_dir = ROOT / "out"
    out_dir.mkdir(exist_ok=True)
    rows: list[dict] = []
    for i in range(args.runs):
        if args.mode in ("cli", "both"):
            rows.append(run_cli(args.book, args.chapters, out_dir / f"bench-cli-{i}.md"))
        if args.mode in ("dsh", "both"):
            rows.append(run_dsh(args.book, args.chapters, args.prompt_extra))

    for r in rows:
        print(
            f"{r['mode']:4s} run  {r['seconds']:7.1f}s  exit={r['exit']}  "
            f"tool_round_trips={r['tool_round_trips']}"
        )
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"wrote {args.out}")
    return 0 if all(r["exit"] == 0 for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
