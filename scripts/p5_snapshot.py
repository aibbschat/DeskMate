#!/usr/bin/env python3
"""补采 P5 7 天实测日报快照（只读，不调 LLM）。

    python scripts/p5_snapshot.py                  # 补 Day1 .. 昨天
    python scripts/p5_snapshot.py --end 2026-12-24 # 补到指定日期
    python scripts/p5_snapshot.py --start 2026-12-17 --end 2026-12-17 --force

背景：`proactivity_daily.py --date` 只能一天一天手跑；实测窗口跨 7 天，
漏一天就少一行 B1 数据。这个脚本按窗口扫一遍，**只补缺失日期**，已有的不覆盖
（`--force` 才重写）。定时任务（每天 23:55）和 `xiaojie_up.sh` 都可以调它。

口径与 `docs/ops/p5-7day-validation.md` 一致：Day 1 = 2026-12-18。
快照落在 `~/.deskmate/p5-validation/YYYY-MM-DD.json`（含台账原文，不入库）。

注意：心跳里的 tick/judge 计数只保留「当天」一份，隔天会被新一天覆盖。
所以补采只能补台账与人的触发源；tick/judge 必须在当天 23:55 的快照里才有。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import proactivity_daily as daily  # noqa: E402

DEFAULT_START = "2026-12-18"


def _dates(start: _dt.date, end: _dt.date):
    day = start
    while day <= end:
        yield day
        day += _dt.timedelta(days=1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--start", default=DEFAULT_START, help=f"窗口首日（默认 {DEFAULT_START}）")
    ap.add_argument(
        "--end",
        default=(_dt.date.today() - _dt.timedelta(days=1)).isoformat(),
        help="窗口末日（默认昨天）",
    )
    ap.add_argument(
        "--out",
        default=str(Path("~/.deskmate/p5-validation").expanduser()),
        help="快照目录（默认 ~/.deskmate/p5-validation）",
    )
    ap.add_argument("--deskmate-dir", default=None, help="deskmate 数据目录（测试用）")
    ap.add_argument("--force", action="store_true", help="已有快照也重写")
    args = ap.parse_args()

    try:
        start = _dt.date.fromisoformat(args.start)
        end = _dt.date.fromisoformat(args.end)
    except ValueError as exc:
        print(f"[p5-snapshot] 日期格式不对：{exc}", file=sys.stderr)
        return 2
    if end < start:
        print(f"[p5-snapshot] 窗口还没开始（{start} .. {end}），本次不采。")
        return 0

    base = (
        Path(args.deskmate_dir).expanduser()
        if args.deskmate_dir
        else Path("~/.deskmate").expanduser()
    )
    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)

    wrote = skipped = 0
    for day in _dates(start, end):
        path = out / f"{day.isoformat()}.json"
        if path.exists() and not args.force:
            skipped += 1
            continue
        rep = daily.build_report(base, day.isoformat())
        path.write_text(
            json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        wrote += 1
        print(f"[p5-snapshot] {day} -> {path}")
    print(
        f"[p5-snapshot] 新写 {wrote} 天，跳过已有 {skipped} 天"
        f"（窗口 {start} .. {end}）"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
