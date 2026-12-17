"""P5 日子触发源的农历生日支持（先红后绿）。

红线：
- 农历库缺失时必须 fail-open：农历条目跳过、公历条目照常，绝不抛异常（云端没装库也不崩）。
- 真名不进 judge 上下文：label 走脱敏（redact + 人物模型 alias）。
- 农历→公历每年浮动：换算错一天就是「在错的日子开口」，用 zhdate（已与 lunardate 交叉核验）。
"""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
from pathlib import Path

from deskmate.proactivity import human_triggers
from deskmate.proactivity.human_triggers import collect_dates


def _base(tmp_path: Path, entries: list[dict], *, aliases: dict[str, str] | None = None) -> Path:
    base = tmp_path / ".deskmate"
    (base / "person").mkdir(parents=True)
    (base / "person" / "dates.json").write_text(
        json.dumps(entries, ensure_ascii=False), encoding="utf-8"
    )
    (base / "person" / "redact.json").write_text(
        json.dumps(["张丽莹", "尹逍", "尹遥"], ensure_ascii=False), encoding="utf-8"
    )
    con = sqlite3.connect(str(base / "deskmate.db"))
    con.execute(
        "CREATE TABLE profile_items (topic TEXT, category TEXT, layer TEXT, dimension TEXT, status TEXT)"
    )
    for name, role in (aliases or {}).items():
        con.execute(
            "INSERT INTO profile_items VALUES (?,?,?,?,?)",
            (name, role, "person_model", "person", "active"),
        )
    con.commit()
    con.close()
    return base


def test_lunar_birthday_hits_today_and_marks_lunar(tmp_path):
    # 农历五月初二 = 2026-06-16（双库核验）
    base = _base(
        tmp_path,
        [{"label": "我的生日", "lunar_month": 5, "lunar_day": 2, "kind": "生日"}],
    )
    items = collect_dates(base, dt.datetime(2026, 6, 16), lookahead_days=3)
    assert len(items) == 1
    line = items[0].line
    assert "我的生日" in line and "今天" in line
    assert "农历" in line and "06-16" in line  # 换算出的公历写清楚，judge 不靠猜
    assert "dates.json" in items[0].evidence


def test_lunar_birthday_hits_within_lookahead(tmp_path):
    base = _base(
        tmp_path,
        [{"label": "长子生日", "lunar_month": 9, "lunar_day": 3, "kind": "生日"}],
    )
    # 农历九月初三 = 2026-10-12
    items = collect_dates(base, dt.datetime(2026, 10, 10), lookahead_days=3)
    assert any("长子生日" in x.line and "2 天后" in x.line for x in items)


def test_lunar_birthday_rolls_to_next_year():
    # 今天已过今年农历五月初二 → 落到次年（2027-06-06）
    from deskmate.proactivity.human_triggers import lunar_birthday_gregorian

    got = lunar_birthday_gregorian(5, 2, dt.date(2026, 6, 17))
    assert got == dt.date(2027, 6, 6)


def test_lunar_failopen_without_library(tmp_path, monkeypatch):
    base = _base(
        tmp_path,
        [
            {"label": "我的生日", "lunar_month": 5, "lunar_day": 2, "kind": "生日"},
            {"label": "结婚纪念", "date": "06-18", "kind": "纪念日"},
        ],
    )
    monkeypatch.setattr(human_triggers, "_lunar_converter", None)
    items = collect_dates(base, dt.datetime(2026, 6, 16), lookahead_days=3)
    lines = [x.line for x in items]
    assert not any("我的生日" in x for x in lines)  # 农历条目跳过
    assert any("结婚纪念" in x for x in lines)  # 公历条目照常
    # 绝不抛异常（上面能跑完即证明）


def test_lunar_label_masks_real_name(tmp_path):
    base = _base(
        tmp_path,
        [{"label": "张丽莹生日", "lunar_month": 5, "lunar_day": 6, "kind": "生日"}],
        aliases={"张丽莹": "妻子"},
    )
    items = collect_dates(base, dt.datetime(2026, 6, 20), lookahead_days=3)
    assert len(items) == 1
    assert "妻子" in items[0].line and "张丽莹" not in items[0].line
