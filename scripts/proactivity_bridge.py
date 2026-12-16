#!/usr/bin/env python3
"""主动性桥：跑一次 deskmate 的 tick，判定「该说话了」就写进 DSH 队列。

分工：
  - 判断层：`deskmate/proactivity`（judge / disturb / confidence / ledger，全部原样复用）
  - 送达层：`dsh-plugins/xiaojie-proactive`（读队列 → inject 要点 + followup 触发）

这个脚本只做「一次 tick」；节奏（多久跑一次）由外部调度决定，不在脚本里 sleep。
这样每次判定都是冷的、可复现的，也方便用 `--dry-run` 只看她怎么想。

用法：
    python scripts/proactivity_bridge.py --dry-run          # 只判定，不投递
    python scripts/proactivity_bridge.py                    # 判定 + 投递
    python scripts/proactivity_bridge.py --state-dir ~/.cache/xiaojie-lab

退出码：0 正常（无论判定结果），2 沙箱守卫拦截。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from deskmate.proactivity.dsh_queue import build_item

LAB = (Path.home() / ".cache" / "xiaojie-lab").resolve()
DEFAULT_QUEUE = LAB / "proactive-queue.jsonl"


def _guard_state_dir(raw: str) -> Path:
    """状态目录必须在实验沙箱下。

    主动性 tick 会写 growth / diary / ledger / disturb_state，跑进 ~/.deskmate
    就是往生产数据里写测试判定，而且无法区分哪条是测试产生的。
    """
    resolved = Path(raw).expanduser().resolve()
    if not str(resolved).startswith(str(LAB) + os.sep) and resolved != LAB:
        raise SystemExit(
            f"拒绝运行：状态目录 {resolved} 不在实验沙箱 {LAB} 下。"
            "主动性 tick 会写成长/日记/台账；先指向沙箱，别碰生产。"
        )
    return resolved


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--state-dir", default=os.environ.get("DESKMATE_DIR", str(LAB / "deskmate")))
    ap.add_argument("--queue", default=str(DEFAULT_QUEUE))
    ap.add_argument("--wait-for-suggest", action="store_true", help="没判定就说时返回 1（循环用）")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    # 仅用于验证链路：把一段情境塞进判断层，看它会不会决定开口。
    # 正式调度不要传（让 tick 自己采集活动/记忆）。
    ap.add_argument("--memory-context", default="", help="调试用：覆盖记忆上下文")
    ap.add_argument("--project-context", default="", help="调试用：覆盖项目上下文")
    ap.add_argument("--skip-activity-check", action="store_true", help="调试用：忽略活跃度拦截")
    ap.add_argument("--ignore-focus", action="store_true", help="调试用：假装不在深度专注")
    args = ap.parse_args()

    base = _guard_state_dir(args.state_dir)
    base.mkdir(parents=True, exist_ok=True)

    from deskmate.proactivity.tick import ProactiveEngine

    engine = ProactiveEngine(base_dir=base)
    # 防打扰状态落沙箱，不读生产那份。
    persist = base / "memory" / "disturb_state.json"
    persist.parent.mkdir(parents=True, exist_ok=True)
    engine.disturb.persist(persist)

    if args.ignore_focus:
        # 深专注拦截是独立纪律（tick.py 里不受 skip_activity_check 影响）。
        # 调试链路时把"当前窗口专注度"喂空，不改编排逻辑本身。
        import deskmate.perception.focus as _focus

        _focus.get_focus_score = lambda *a, **k: None

    if args.memory_context:
        engine.set_memory_context(args.memory_context)
    if args.project_context:
        engine.set_project_context(args.project_context)

    result = engine.tick(
        allow_interactive=False,  # 后台 tick：不发起需要前端浮层的交互
        skip_activity_check=args.skip_activity_check,
    )
    payload = result.to_dict()

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))

    # to_dict() 不含台账锚点，单独取出来给送达凭证用。
    if result.judgment is not None:
        payload["finding_key"] = getattr(result.judgment, "finding_key", "") or ""
    payload["evidence"] = getattr(result.judgment, "evidence", "") or ""

    item = build_item(payload)
    if item is None:
        if not args.json:
            print(f"no_action：{payload.get('reason') or payload.get('action')}", file=sys.stderr)
        return 1 if args.wait_for_suggest else 0

    if args.dry_run:
        print("[dry-run] 会投递：")
        print(json.dumps(item, ensure_ascii=False, indent=2))
        return 0

    # 先落送达凭证：同一条建议重复判定时合并，避免刷屏（小桔原有的纪律）。
    from deskmate.proactivity.ledger import record_suggestion_delivery

    record_suggestion_delivery(
        base,
        content=item["summary"],
        suggestion_type=item["kind"],
        reasoning=f"依据：{payload.get('evidence', '')}" if payload.get("evidence") else "",
        confidence=float(item["confidence"] or 0.0),
        target=payload.get("finding_key", ""),
        delivery_channel="dsh_followup",
    )

    queue = Path(args.queue).expanduser()
    queue.parent.mkdir(parents=True, exist_ok=True)
    with queue.open("a", encoding="utf-8") as f:
        f.write(json.dumps(item, ensure_ascii=False) + "\n")
    print(f"已投递队列：{item['summary']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
