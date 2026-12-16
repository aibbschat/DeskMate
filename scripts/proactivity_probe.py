#!/usr/bin/env python3
"""主动性「能不能看见」体检：写之前跑一次，回答四个问题。

    python scripts/proactivity_probe.py

1. 她能不能读到屏幕上的正文？（AX API，Word/docx 未必暴露）
2. 她知道你的书吗？（workspace 解析 + `.deskmate/CHARACTERS.md` 是否非空）
3. 现在这个状态下她会不会被打断纪律按住？（focus = deep 就不当场说，改暂存）
4. 她今天动过脑子吗？（心跳：tick 次数 / judge 次数 / 上次跳过原因）

这是只读探针：不跑 tick、不调 LLM、不写任何状态。
任何一项 ✗ 都意味着「写两小时也测不到东西」，先修那一项再写。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

OK = "✓"
NO = "✗"
WARN = "!"


def _base_dir() -> Path:
    return Path(os.environ.get("DESKMATE_DIR", os.path.expanduser("~/.deskmate")))


def check_screen() -> bool:
    """1. 前台文本能不能读出来。"""
    from deskmate.proactivity.context_builder import get_active_window_info

    window, text = get_active_window_info()
    print(f"\n[1] 屏幕")
    print(f"    前台：{window or '(读不到}'}")
    if not text:
        print(f"    {NO} 前台文本 0 字符 —— 没有眼睛，judge 看不到正文")
        print("       （Word 不暴露 AX 文本时就会这样；先确认窗口是前台、不是在别的 Space）")
        return False
    head = text.strip().replace("\n", " ⏎ ")[:160]
    print(f"    {OK} 前台文本 {len(text)} 字符：{head}…")
    return True


def check_workspace() -> bool:
    """2. 书稿目录与人物圣经。"""
    from deskmate.proactivity.context_builder import get_bible_from_workspace
    from deskmate.proactivity.writing_context import resolve_writing_workspace

    print(f"\n[2] 书稿")
    ws = resolve_writing_workspace(base_dir=_base_dir())
    if ws is None:
        print(f"    {NO} 解析不到写作工作区")
        return False
    print(f"    工作区：{ws}")
    env = os.environ.get("DESKMATE_WRITING_WORKSPACE", "")
    print(f"    {'（env 指定）' if env else '（来自 ingest_dirs / 默认根，非 env）'}")

    bible = get_bible_from_workspace(str(ws))
    if not bible:
        print(f"    {NO} 没有人物圣经：{ws}/.deskmate/CHARACTERS.md 不存在或为空")
        print("       没有圣经就只能看正文，不能比对「和设定是否冲突」")
        return False
    files = sorted(p.name for p in (ws / ".deskmate").glob("*.md"))
    print(f"    {OK} 人物圣经 {len(bible)} 字符（{', '.join(files)}）")
    return True


def check_focus() -> str:
    """3. 专注度：deep 时她会克制（建议暂存，不打断）。"""
    try:
        from deskmate.perception.focus import get_focus_score

        focus = get_focus_score()
    except Exception as e:  # noqa: BLE001
        print(f"\n[3] 专注度\n    {WARN} 取不到：{e}")
        return "unknown"

    print(f"\n[3] 专注度")
    if focus is None:
        print(f"    {WARN} 无信号（fail-open，按 casual 处理）")
        return "none"
    level = getattr(focus, "level", "?")
    reason = getattr(focus, "reason", "")
    mark = OK if level != "deep" else WARN
    print(f"    {mark} level={level} score={getattr(focus, 'score', 0):.2f}  {reason}")
    if level == "deep":
        print("       深度专注：她就算发现矛盾也不会当场打断，会把建议「暂存待递」。")
        print("       这是设计。想在写作时看到原话，得等她非深度专注，或走开聊递出。")
    return level


def check_heartbeat() -> None:
    """4. 心跳：她今天动过脑子吗。"""
    from deskmate.proactivity.heartbeat import read_heartbeat

    print(f"\n[4] 心跳（{_base_dir()}）")
    hb = read_heartbeat(_base_dir())
    if not hb:
        print(f"    {WARN} 没有心跳文件：后台 tick 可能没跑过（sidecar 没起？）")
        return
    print(f"    tick 今日 {hb.get('ticks_today', 0)} 次，"
          f"距上次 {hb.get('tick_age_seconds')}s")
    print(f"    judge 今日 {hb.get('judge_calls_today', 0)} 次，"
          f"距上次 {hb.get('judge_age_seconds')}s")
    if hb.get("last_skip_reason"):
        print(f"    上次跳过：{hb['last_skip_reason']}")
    if hb.get("last_acted"):
        print(f"    上次开口：是")


def check_ledger() -> None:
    """5. 台账：有没有攒着没说的。"""
    import sqlite3

    db = _base_dir() / "deskmate.db"
    print(f"\n[5] 台账")
    if not db.is_file():
        print(f"    {WARN} 没有 {db}")
        return
    try:
        con = sqlite3.connect(str(db))
        for status, n in con.execute(
            "select status, count(*) from proactive_ledger group by status order by 2 desc"
        ):
            print(f"    {status}: {n}")
        rows = list(
            con.execute(
                "select created_at, kind, substr(content,1,50) from proactive_ledger "
                "order by created_at desc limit 3"
            )
        )
        for created, kind, content in rows:
            print(f"      {created}  {kind}  {content}")
        con.close()
    except Exception as e:  # noqa: BLE001
        print(f"    {WARN} 读不到：{e}")


def main() -> int:
    print("=" * 72)
    print("主动性体检（只读，不调 LLM、不写状态）")
    print("=" * 72)
    screen = check_screen()
    workspace = check_workspace()
    level = check_focus()
    check_heartbeat()
    check_ledger()

    print("\n" + "=" * 72)
    if not screen:
        print(f"{NO} 结论：她看不见正文。现在写多久都没用——先让前台文本可读。")
    elif not workspace:
        print(f"{NO} 结论：看得见正文，但没有人物圣经，只能发现「读不通」，不能发现「和设定冲突」。")
    elif level == "deep":
        print(f"{OK} 结论：眼睛和圣经都在。但现在是深度专注——她会克制，发现的东西暂存。")
    else:
        print(f"{OK} 结论：眼睛、圣经、非深度专注都在。她该说话的时候会当场说。")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    sys.exit(main())
