#!/usr/bin/env python3
"""补采 P5 7 天实测日报快照（只读，不调 LLM）。

    python scripts/p5_snapshot.py                  # 采到「最后一个活跃日」（通常昨天）
    python scripts/p5_snapshot.py --end 2026-12-24 # 指定末日（补到该日）
    python scripts/p5_snapshot.py --start 2026-12-17 --end 2026-12-17 --force

背景：`proactivity_daily.py --date` 只能一天一天手跑；实测窗口跨 7 天，
漏一天就少一行 B1 数据。这个脚本按窗口扫一遍，补缺失日期。

采集时机（2026-12-17 晚修正，萧哥指出 23:55 电脑早关机）：
  - **主路径**：`xiaojie_up.sh` 在启动 openworker-server **之前**调本脚本。
    电脑关机/重启不会清心跳文件，`proactive_heartbeat.json` 里还留着上一个
    活跃日的 tick/judge 计数；趁 server 还没起、心跳还没被新一天覆盖，把
    上一天定稿。关机后那段本来就没有新 tick，不需要补。
  - **兜底**：OpenCode 定时任务每小时 :55 跑一次（不关机/熬夜时持续刷新当天）。
  - 心跳只保留「当天」一份；真错过了（比如睡眠到第二天、server 先 tick 了），
    只能补台账原文与人的触发源，tick/judge 记 0。

覆盖规则：窗口内缺失日期会补写；已存在的快照默认不覆盖，**只有心跳仍停留在
那一天**（说明那天还没定稿）或 `--force` 时才重写。

口径与 `docs/ops/p5-7day-validation.md` 一致：Day 1 = 2026-12-18。
快照落在 `~/.deskmate/p5-validation/YYYY-MM-DD.json`（含台账原文，不入库）。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import proactivity_daily as daily  # noqa: E402

DEFAULT_START = "2026-12-18"
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _heartbeat_days(base: Path) -> set[str]:
    """心跳文件当前记着哪一天（ticks/judge/skips 各自日期字段）。"""
    try:
        data = json.loads((base / "proactive_heartbeat.json").read_text(encoding="utf-8"))
    except Exception:
        return set()
    days = set()
    for key in ("ticks_date", "judge_date", "skips_date"):
        v = data.get(key)
        if isinstance(v, str) and _DAY_RE.match(v):
            days.add(v)
    return days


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
        default=None,
        help="窗口末日（默认：心跳最后活跃日与昨天里较晚的那个）",
    )
    ap.add_argument(
        "--out",
        default=str(Path("~/.deskmate/p5-validation").expanduser()),
        help="快照目录（默认 ~/.deskmate/p5-validation）",
    )
    ap.add_argument("--deskmate-dir", default=None, help="deskmate 数据目录（测试用）")
    ap.add_argument("--force", action="store_true", help="已有快照也重写")
    args = ap.parse_args()

    base = (
        Path(args.deskmate_dir).expanduser()
        if args.deskmate_dir
        else Path("~/.deskmate").expanduser()
    )
    hb_days = _heartbeat_days(base)
    today = _dt.date.today()
    yesterday = today - _dt.timedelta(days=1)

    try:
        start = _dt.date.fromisoformat(args.start)
        if args.end:
            end = _dt.date.fromisoformat(args.end)
        else:
            active = []
            for d in hb_days:
                try:
                    dd = _dt.date.fromisoformat(d)
                except ValueError:
                    continue
                if dd <= today:
                    active.append(dd)
            end = max([yesterday, *active])
    except ValueError as exc:
        print(f"[p5-snapshot] 日期格式不对：{exc}", file=sys.stderr)
        return 2
    if end < start:
        print(f"[p5-snapshot] 窗口还没开始（{start} .. {end}），本次不采。")
        return 0

    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)

    wrote = skipped = 0
    for day in _dates(start, end):
        path = out / f"{day.isoformat()}.json"
        existed = path.exists()
        unfinalized = day.isoformat() in hb_days
        if existed and not args.force and not unfinalized:
            skipped += 1
            continue
        rep = daily.build_report(base, day.isoformat())
        path.write_text(
            json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        wrote += 1
        tag = "（更新/定稿）" if existed else ""
        print(f"[p5-snapshot] {day} -> {path}{tag}")
    print(
        f"[p5-snapshot] 新写 {wrote} 天，跳过已有 {skipped} 天"
        f"（窗口 {start} .. {end}；心跳日期 {sorted(hb_days) or '无'}）"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
