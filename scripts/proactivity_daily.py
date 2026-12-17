#!/usr/bin/env python3
"""主动性日报探针（P5）：今天 judge 几次、说了几条、每条依据什么、跳过几条及理由。

    python scripts/proactivity_daily.py
    python scripts/proactivity_daily.py --date 2026-12-16
    python scripts/proactivity_daily.py --json

只读：heartbeat JSON + proactive_ledger（只读 SQLite）+ nudge 回执 JSONL
+ 人的触发源（只读）。不调 LLM、不写状态。B1/B2 的逐日核对入口。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from deskmate.proactivity.heartbeat import read_heartbeat  # noqa: E402
from deskmate.proactivity.human_triggers import (  # noqa: E402
    build_human_triggers,
    classify_kind,
    format_human_triggers,
    today_delivered_suggestions,
    today_suggestion_counts,
)


def build_report(base: Path, day: str) -> dict:
    hb = read_heartbeat(base)
    same_day = (hb.get("ticks_date") == day)
    judge_same = (hb.get("judge_date") == day)
    day_dt = _dt.datetime.fromisoformat(day + "T12:00:00")
    # 「说了」＝ 今天真正送达的主动建议（delivered_at 当天的台账凭证 + commitment_nudge 回执；
    # 与 B1/配额共用同一个口径，pending 判定行不再算「说了」也不再占额度）
    said = today_delivered_suggestions(base, day_dt)
    counts = today_suggestion_counts(base, day_dt)
    triggers = build_human_triggers(base, day_dt)
    return {
        "day": day,
        "heartbeat": {
            "ticks_today": hb.get("ticks_today") if same_day else 0,
            "judge_calls_today": hb.get("judge_calls_today") if judge_same else 0,
            "model": hb.get("model", ""),
            "last_skip_reason": hb.get("last_skip_reason", ""),
            "skip_reasons_today": hb.get("skip_reasons_today") if hb.get("skips_date") == day else {},
        },
        "said": [
            {
                "id": r["id"],
                "kind": r["kind"],
                "class": classify_kind(r["kind"]),
                "source": r["source"],
                "status": r["status"],
                "content": r["content"],
                "evidence": (r.get("evidence") or "")[:300],
                "delivered_at": r.get("delivered_at") or "",
            }
            for r in said
        ],
        "suggestion_counts": counts,
        "triggers": {
            "dates": len(triggers.dates),
            "relations": len(triggers.relations),
            "old_stories": len(triggers.old_stories),
            "text": format_human_triggers(triggers),
        },
    }


def render(rep: dict) -> str:
    hb = rep["heartbeat"]
    counts = rep["suggestion_counts"]
    total = counts["task"] + counts["human"] + counts["other"]
    non_task = counts["human"] + counts["other"]
    share = (non_task / total * 100) if total else 0.0
    lines = [
        f"===== 主动性日报 {rep['day']} =====",
        f"[心跳] tick {hb['ticks_today']} 次；judge {hb['judge_calls_today']} 次；模型 {hb['model'] or '—'}",
    ]
    skips = hb.get("skip_reasons_today") or {}
    if skips:
        lines.append(f"[跳过] 共 {sum(skips.values())} 次：")
        for reason, n in sorted(skips.items(), key=lambda kv: -kv[1]):
            lines.append(f"    {n:3d} × {reason}")
    elif hb.get("last_skip_reason"):
        lines.append(f"[跳过] 末次：{hb['last_skip_reason']}")
    else:
        lines.append("[跳过] 无记录")
    lines.append(f"[说了] {len(rep['said'])} 条：")
    for i, r in enumerate(rep["said"], 1):
        ev = r.get("evidence") or "（无依据指针）"
        lines.append(f"  {i}. [{r['class']}/{r['kind']}] {r['content'][:100]}")
        lines.append(f"     状态 {r['status']} · 依据 {ev[:160]}")
    lines.append(
        f"[B1 配比] task {counts['task']} / human {counts['human']} / other {counts['other']}；"
        f"非任务占比 {share:.0f}%（{non_task}/{total}）"
    )
    t = rep["triggers"]
    lines.append(f"[人的触发源] 日子 {t['dates']} / 关系 {t['relations']} / 旧事 {t['old_stories']}")
    if t["text"]:
        for ln in t["text"].splitlines():
            if ln.startswith("- "):
                lines.append("    " + ln[:180])
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--deskmate-dir", default=None)
    ap.add_argument("--date", default=_dt.date.today().isoformat())
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    base = Path(args.deskmate_dir).expanduser() if args.deskmate_dir else Path("~/.deskmate").expanduser()
    rep = build_report(base, args.date)
    print(json.dumps(rep, ensure_ascii=False, indent=2) if args.json else render(rep))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
