#!/usr/bin/env python3
"""通道 A/B：同一提示词、同一参照长度，比 wall clock 与 decode tok/s。

为什么单独量：端到端耗时 = 往返次数 × 单轮 decode × 模型-harness 亲和（路径/缓存）。
换底座之前先把「通道」这一项量出来，否则把通道差异误记成载体收益
（见 docs/brainstorm/rounds/2026-12-05-迁大脑底座候选DSH核验.md 追加⑤）。

用法::

    .venv/bin/python scripts/bench_channel_ab.py                 # 默认两侧各跑 2 轮
    .venv/bin/python scripts/bench_channel_ab.py --rounds 3

凭证只从 SecretStore 读（provider:<前缀>），不落盘、不打印。
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SYSTEM = "你是中文写作助手。只输出正文，不要标题、不要解释、不要列表。"
USER = (
    "用大约 200 个汉字写一段说明：为什么在长文写作里，先把事实核对清楚再动笔，"
    "比写完再回头改更省事。要求：平实、具体，不要口号。"
)

CANDIDATES = [
    ("opencode-go", "minimax-m3.1-flash"),
    ("deepseek", "deepseek-flash"),
]


def run_one(provider: str, model: str, max_tokens: int) -> dict:
    from openai import OpenAI

    from coworker.secrets import SecretStore
    from deskmate.memory.llm import _provider_headers

    profile = SecretStore().get(f"provider:{provider}") or {}
    api_key = profile.get("api_key") or ""
    base_url = profile.get("base_url") or ""
    if not api_key or not base_url:
        return {"provider": provider, "model": model, "error": "no credential"}

    # 必须带 provider 默认请求头：opencode-go 缺 x-opencode-session 直接 400
    # （MissingSessionID）。生产链路一直走这一个来源，脚本不要另拼一套。
    client = OpenAI(
        api_key=api_key,
        base_url=base_url,
        timeout=120.0,
        default_headers=_provider_headers(provider) or None,
    )
    started = time.perf_counter()
    resp = client.chat.completions.create(
        model=model,
        temperature=0.3,
        max_tokens=max_tokens,
        messages=[
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": USER},
        ],
    )
    wall = time.perf_counter() - started
    usage = getattr(resp, "usage", None)
    completion = getattr(usage, "completion_tokens", 0) or 0
    text = (resp.choices[0].message.content or "") if resp.choices else ""
    return {
        "provider": provider,
        "model": model,
        "seconds": round(wall, 2),
        "completion_tokens": completion,
        "tok_per_s": round(completion / wall, 1) if completion and wall else None,
        "chars": len(text),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="通道 A/B 计时")
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--max-tokens", type=int, default=320)
    args = parser.parse_args(argv)

    results: dict[str, list[dict]] = {p: [] for p, _ in CANDIDATES}
    for round_idx in range(1, args.rounds + 1):
        for provider, model in CANDIDATES:
            row = run_one(provider, model, args.max_tokens)
            row["round"] = round_idx
            results[provider].append(row)
            status = row.get("error") or (
                f"{row['seconds']}s · {row['completion_tokens']} tok · {row['tok_per_s']} tok/s"
            )
            print(f"[{round_idx}] {provider}:{model} → {status}", flush=True)

    print("\n汇总（墙钟中位数 / decode 中位数）")
    for provider, rows in results.items():
        ok = [r for r in rows if not r.get("error") and r.get("tok_per_s")]
        if not ok:
            print(f"- {provider}: 无有效样本（{rows[0].get('error') if rows else 'n/a'}）")
            continue
        print(
            f"- {provider}: wall {statistics.median(r['seconds'] for r in ok):.1f}s ·"
            f" decode {statistics.median(r['tok_per_s'] for r in ok):.1f} tok/s ·"
            f" n={len(ok)}"
        )
    print("\n注：n 小、通道拥塞会主导 wall；decode 只作解释，判据仍是端到端任务时间。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
