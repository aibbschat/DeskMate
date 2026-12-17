"""P5 人的触发源 + B1 任务配额 + 依据字段（纯逻辑，不调 LLM、不碰真实库）。"""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
from pathlib import Path

from deskmate.proactivity.confidence import ActionType, evaluate_action
from deskmate.proactivity.dsh_queue import build_item
from deskmate.proactivity.heartbeat import read_heartbeat, record_tick
from deskmate.proactivity.human_triggers import (
    build_human_triggers,
    classify_kind,
    collect_dates,
    collect_old_stories,
    collect_relations,
    format_human_triggers,
    proactive_daily_cap_reason,
    task_daily_cap_reason,
    today_delivered_suggestions,
    today_suggestion_counts,
)
from deskmate.proactivity.judge import JudgmentResult, _parse_judgment
from deskmate.proactivity.suggestion_types import normalize_suggestion_type, thresholds_for

NOW = dt.datetime(2026, 12, 16, 18, 0)


def _make_base(tmp_path: Path) -> Path:
    base = tmp_path / ".deskmate"
    (base / "person").mkdir(parents=True)
    (base / "person" / "redact.json").write_text(
        json.dumps(["张丽莹", "韩放"], ensure_ascii=False), encoding="utf-8"
    )
    con = sqlite3.connect(str(base / "deskmate.db"))
    con.executescript(
        """
        CREATE TABLE known_persons (name TEXT PRIMARY KEY, source TEXT, status TEXT);
        CREATE TABLE profile_items (topic TEXT, category TEXT, layer TEXT, dimension TEXT, status TEXT);
        CREATE TABLE memory_chunks (id TEXT, source_path TEXT, section TEXT, content TEXT);
        CREATE TABLE loved_entries (id INTEGER PRIMARY KEY, day TEXT, content TEXT);
        CREATE TABLE intents (id TEXT PRIMARY KEY, ts TEXT, status TEXT, goal TEXT);
        CREATE TABLE emotion_log (id TEXT PRIMARY KEY, ts TEXT, object_ref TEXT, event_summary TEXT);
        CREATE TABLE proactive_ledger (
            id TEXT PRIMARY KEY, source TEXT, kind TEXT, content TEXT,
            created_at TEXT, delivered_at TEXT
        );
        """
    )
    con.executemany(
        "INSERT INTO known_persons VALUES (?,?,?)",
        [
            ("张丽莹", "real", "active"),
            ("萧盛", "real", "active"),
            ("金庸", "real", "active"),
            ("方也行", "seed", "active"),
        ],
    )
    con.execute(
        "INSERT INTO profile_items VALUES ('张丽莹','妻子','person_model','person','active')"
    )
    con.execute(
        "INSERT INTO memory_chunks VALUES ('c1','diary/2026-11-20.md','x','今天和妻子张丽莹聊了聊')"
    )
    con.execute(
        "INSERT INTO loved_entries VALUES (7,'2026-10-01','🩷 萧盛的日记：今天张丽莹做了饭 ![a](emote:x)')"
    )
    con.executemany(
        "INSERT INTO intents VALUES (?,?,?,?)",
        [
            ("i-old", "2026-12-04T09:00:00", "active", "我想把旧的简报补完"),
            ("i-new", "2026-12-15T09:00:00", "active", "我想今天做的事"),
            ("i-done", "2026-11-01T09:00:00", "done", "已经做完的事"),
        ],
    )
    con.execute(
        "INSERT INTO proactive_ledger VALUES "
        "('s1','deskmate_suggestion','writing_review','写稿建议','2026-12-16T09:00:00','2026-12-16T09:00:00')"
    )
    con.commit()
    con.close()
    return base


def test_dates_upcoming_today_and_window(tmp_path):
    base = _make_base(tmp_path)
    (base / "person" / "dates.json").write_text(
        json.dumps(
            [
                {"label": "妈妈生日", "date": "12-18", "kind": "生日"},
                {"label": "结婚纪念", "month": 12, "day": 16, "kind": "纪念日"},
                {"label": "太远的", "date": "12-25"},
                {"label": "刚过去的", "date": "12-10"},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    items = collect_dates(base, NOW, lookahead_days=3)
    lines = [x.line for x in items]
    assert any("妈妈生日" in x and "2 天后" in x for x in lines)
    assert any("结婚纪念" in x and "今天" in x for x in lines)
    assert not any("太远的" in x or "刚过去的" in x for x in lines)


def test_dates_missing_file_is_empty(tmp_path):
    base = _make_base(tmp_path)
    assert collect_dates(base, NOW) == []


def test_relations_use_alias_and_mask_names(tmp_path):
    base = _make_base(tmp_path)
    items = collect_relations(base, NOW, min_idle_days=14)
    assert len(items) == 1
    line = items[0].line
    assert "妻子" in line and "26 天" in line
    assert "张丽莹" not in line  # 脱敏名单姓名不送出去
    assert items[0].evidence == "memory_chunks:c1"
    # 非 real 不出现；萧盛/金庸是身份或公共人物，不催「久未联系」
    assert "方也行" not in line and "萧盛" not in line and "金庸" not in line


def test_relations_never_mentioned_archive_only(tmp_path):
    base = _make_base(tmp_path)
    con = sqlite3.connect(str(base / "deskmate.db"))
    con.execute("INSERT INTO known_persons VALUES ('韩放','real','active')")
    con.execute("INSERT INTO profile_items VALUES ('韩放','贵人','person_model','person','active')")
    con.commit()
    con.close()
    items = collect_relations(base, NOW, min_idle_days=14)
    han = [x for x in items if "贵人" in x.line]
    assert han and "档案里记得" in han[0].line
    assert "韩放" not in han[0].line


def test_old_stories_pick_stale_intents_and_rotate_loved_entry(tmp_path):
    base = _make_base(tmp_path)
    items = collect_old_stories(base, NOW)
    text = "\n".join(x.line for x in items)
    assert "旧的简报" in text
    assert "今天做的事" not in text  # active 但不到 3 天
    assert "已经做完" not in text
    assert "旧日记" in text and "妻子" in text
    assert "张丽莹" not in text  # loved entry 里的姓名也被角色称呼替代
    assert any(x.evidence == "intents:i-old" for x in items)


def test_format_human_triggers_empty_and_sections(tmp_path):
    base = _make_base(tmp_path)
    trig = build_human_triggers(base, NOW)
    out = format_human_triggers(trig)
    assert "## 人的触发源" in out
    assert "关系（久未提到的人）" in out
    assert "旧事" in out
    assert format_human_triggers(type(trig)()) == ""


def test_b1_task_quota_counts_and_classifies(tmp_path):
    base = _make_base(tmp_path)
    assert classify_kind("writing_review") == "task"
    assert classify_kind("relationship_recall") == "human"
    assert classify_kind("generic") == "other"
    counts = today_suggestion_counts(base, NOW)
    assert counts["task"] == 1
    reason = task_daily_cap_reason(base, "writing_review", NOW)
    assert "B1 配额" in reason and "上限 1" in reason
    assert task_daily_cap_reason(base, "date_reminder", NOW) == ""


def test_human_trigger_types_have_low_threshold_and_types_normalize():
    assert normalize_suggestion_type("date_reminder") == "date_reminder"
    assert normalize_suggestion_type("relationship_recall") == "relationship_recall"
    assert normalize_suggestion_type("old_story_recall") == "old_story_recall"
    assert thresholds_for("relationship_recall") == (0.6, 0.6)
    assert evaluate_action(0.6, suggestion_type="relationship_recall").action == ActionType.SUGGEST
    assert evaluate_action(0.59, suggestion_type="relationship_recall").action == ActionType.NO_ACTION


def test_judgment_evidence_field_roundtrip_and_queue_context():
    j = _parse_judgment(
        json.dumps(
            {
                "should_act": True,
                "confidence": 0.7,
                "suggestion_type": "old_story_recall",
                "suggestion_content": "你还挂着《妙笔生花》那件事",
                "reasoning": "旧意图 5 天没动",
                "finding_key": "intent:i-old",
                "evidence": "intents:i-old",
            },
            ensure_ascii=False,
        )
    )
    assert j.evidence == "intents:i-old"
    item = build_item(
        {
            "action": "suggest",
            "suggestion_type": "old_story_recall",
            "suggestion_content": j.suggestion_content,
            "reasoning": j.reasoning,
            "evidence": j.evidence,
            "confidence": 0.7,
        }
    )
    assert "intents:i-old" in item["context"]
    assert item["evidence"] == "intents:i-old"


def test_heartbeat_records_skip_reason_histogram(tmp_path):
    base = tmp_path
    record_tick(base, skipped_reason="用户刚聊过，本轮让路", acted=False)
    record_tick(base, skipped_reason="用户刚聊过，本轮让路", acted=False)
    record_tick(base, skipped_reason="上下文未变化", acted=False)
    hb = read_heartbeat(base)
    assert hb["skip_reasons_today"]["用户刚聊过，本轮让路"] == 2
    assert hb["skip_reasons_today"]["上下文未变化"] == 1


def test_b1_counts_only_delivered_dedupes_and_includes_nudge_receipt(tmp_path):
    base = _make_base(tmp_path)
    con = sqlite3.connect(str(base / "deskmate.db"))
    try:
        # pending 判定行没送达：不计数、不占配额（12-17 之前会被多算一条）
        con.execute(
            "INSERT INTO proactive_ledger VALUES "
            "('p1','cloud_audit','old_story_recall','没送达的判定','2026-12-16T10:00:00',NULL)"
        )
        # 同 kind 同正文两条 delivered 凭证：按内容去重只算一次
        con.execute(
            "INSERT INTO proactive_ledger VALUES "
            "('d1','deskmate_suggestion','old_story_recall','旧日记',"
            "'2026-12-16T10:05:00','2026-12-16T10:05:00')"
        )
        con.execute(
            "INSERT INTO proactive_ledger VALUES "
            "('d2','deskmate_suggestion','old_story_recall','旧日记',"
            "'2026-12-16T10:06:00','2026-12-16T10:06:00')"
        )
        con.commit()
    finally:
        con.close()
    rows = today_delivered_suggestions(base, NOW)
    assert [r["kind"] for r in rows] == ["writing_review", "old_story_recall"]
    assert today_suggestion_counts(base, NOW) == {"task": 1, "human": 1, "other": 0}
    assert proactive_daily_cap_reason(base, "relationship_recall", NOW) == ""

    # commitment_nudge 不走台账，由 xiaojie-proactive 写送达回执；按任务侧计入
    receipt = {
        "delivered_at": "2026-12-16T11:00:00",
        "kind": "commitment_nudge",
        "content": "《夜不收》你说了这周要改，还一条没动",
        "evidence": "writing/commitments.json",
    }
    (base / "proactive_nudge_receipts.jsonl").write_text(
        json.dumps(receipt, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    rows2 = today_delivered_suggestions(base, NOW)
    assert [r["kind"] for r in rows2] == [
        "writing_review",
        "old_story_recall",
        "commitment_nudge",
    ]
    assert today_suggestion_counts(base, NOW) == {"task": 2, "human": 1, "other": 0}


def test_pending_cloud_audit_rows_do_not_consume_quota(tmp_path):
    base = _make_base(tmp_path)
    NOW17 = dt.datetime(2026, 12, 17, 8, 5)
    con = sqlite3.connect(str(base / "deskmate.db"))
    try:
        for rid, kind in (
            ("p-task", "task_reminder"),
            ("p-human", "old_story_recall"),
            ("p-self", "self_expression"),
        ):
            con.execute(
                "INSERT INTO proactive_ledger VALUES "
                "(?, 'cloud_audit', ?, '未送达判定', '2026-12-17T08:00:00', NULL)",
                (rid, kind),
            )
        con.commit()
    finally:
        con.close()
    assert today_suggestion_counts(base, NOW17) == {"task": 0, "human": 0, "other": 0}
    assert task_daily_cap_reason(base, "writing_review", NOW17) == ""
    assert proactive_daily_cap_reason(base, "self_expression", NOW17) == ""
    assert proactive_daily_cap_reason(base, "old_story_recall", NOW17) == ""


def test_proactive_daily_caps_stop_repeat_spam(tmp_path):
    base = _make_base(tmp_path)
    NOW17 = dt.datetime(2026, 12, 17, 8, 5)
    con = sqlite3.connect(str(base / "deskmate.db"))
    try:
        # 人触发/自我表达当日首条放行
        assert proactive_daily_cap_reason(base, "relationship_recall", NOW17) == ""
        assert proactive_daily_cap_reason(base, "self_expression", NOW17) == ""
        # 昨天实测灾难：同 kind 同日第二条必须拦、self_expression 同日第二条也拦
        con.execute(
            "INSERT INTO proactive_ledger VALUES "
            "('h2','deskmate_suggestion','relationship_recall','问妻子','2026-12-17T08:00:00','2026-12-17T08:00:00')"
        )
        con.execute(
            "INSERT INTO proactive_ledger VALUES "
            "('s2','deskmate_suggestion','self_expression','松快又空','2026-12-17T08:01:00','2026-12-17T08:01:00')"
        )
        con.commit()
        assert "同 kind 上限" in proactive_daily_cap_reason(base, "relationship_recall", NOW17)
        assert "self_expression" in proactive_daily_cap_reason(base, "self_expression", NOW17)
        # 人触发 2 条合计封顶（h2 + o2），第 3 条人触发应拦
        assert proactive_daily_cap_reason(base, "old_story_recall", NOW17) == ""
        con.execute(
            "INSERT INTO proactive_ledger VALUES "
            "('o2','deskmate_suggestion','old_story_recall','旧日记','2026-12-17T08:02:00','2026-12-17T08:02:00')"
        )
        con.commit()
        # 当前总 3 条（h2/s2/o2）→ 总额封顶
        r = proactive_daily_cap_reason(base, "old_story_recall", NOW17)
        assert "总额" in r or "同 kind" in r
        assert "总额" in proactive_daily_cap_reason(base, "generic", NOW17)
    finally:
        con.close()
