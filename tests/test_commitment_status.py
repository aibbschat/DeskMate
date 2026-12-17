"""承诺状态 in_progress（开始做了）的抽取纪律。

萧哥 12-17 反馈：《夜不收》通读修改当天启动，真相源 status 从
not_started 改 in_progress。抽取必须：
  1. 显示中文「进行中」，不能漏出英文 in_progress；
  2. 不再抽「当前还没动 / 卡在 N 条」的旧快照（那是 not_started 时才成立的）；
  3. not_started 时旧快照照常抽（不能误伤还没开的承诺）。
"""

from __future__ import annotations

import json

from deskmate.person.extract import extract_from_commitments


def _commitments(path, status: str):
    path.write_text(
        json.dumps(
            [
                {
                    "id": "yebushou-revise",
                    "book": "夜不收",
                    "what": "自己通读一遍统一修改",
                    "promised_at": "2026-12-07",
                    "due": "2026-12-20",
                    "status": status,
                    "blocker_count": 11,
                    "blocker": "方也行的伤补在哪：2922 还是 2982",
                    "reason_quote": "稿子不动，修改推到下周（孩子上学、感冒好了再动）",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return path


def test_in_progress_label_is_chinese(tmp_path):
    entries = extract_from_commitments(_commitments(tmp_path / "c.json", "in_progress"))
    promises = [e for e in entries if e.category == "promise"]
    assert len(promises) == 1
    content = promises[0].content
    assert "进行中" in content
    assert "尚未开始" not in content
    assert "in_progress" not in content


def test_in_progress_drops_stale_blocker_snapshot(tmp_path):
    entries = extract_from_commitments(_commitments(tmp_path / "c.json", "in_progress"))
    events = [e for e in entries if e.category == "event"]
    assert not any("当前还没动" in e.content for e in events)
    assert not any("11 条" in e.content for e in events)


def test_not_started_still_emits_blocker_snapshot(tmp_path):
    entries = extract_from_commitments(_commitments(tmp_path / "c.json", "not_started"))
    events = [e for e in entries if e.category == "event"]
    assert any("当前还没动" in e.content and "11 条" in e.content for e in events)
    promises = [e for e in entries if e.category == "promise"]
    assert "尚未开始" in promises[0].content
