"""DSH 队列：格式化、过滤、过期、落盘。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from deskmate.proactivity.dsh_queue import build_item, enqueue


def _suggest(**over):
    base = {
        "action": "suggest",
        "suggestion_type": "character_inconsistency",
        "suggestion_content": "第2章写张三40岁，第4章写45岁，请统一。",
        "reasoning": "前后章矛盾",
        "confidence": 0.98,
        "what_user_doing": "你在写第4章",
    }
    base.update(over)
    return base


def test_no_action_does_not_queue():
    assert build_item({"action": "no_action", "reason": "专注度高"}) is None


def test_suggest_without_content_does_not_queue():
    """空内容会变成一张空卡（已踩：cloud_audit:no_action），源头拦掉。"""
    assert build_item(_suggest(suggestion_content="   ")) is None


def test_item_carries_expiry_and_two_part_shape():
    item = build_item(_suggest(), now=1000.0, ttl_s=900.0)

    assert item is not None
    assert item["created_at"] == 1000.0
    assert item["expire_at"] == 1900.0
    # 两段式：要点在 context（inject），触发在 text（followup）。
    assert "张三40岁" in item["context"]
    assert "40岁" not in item["text"]  # 触发里不带事实，否则模型会去执行
    assert "不是任务" in item["text"]
    assert len(item["summary"]) <= 60
    assert item["kind"] == "character_inconsistency"


def test_confidence_optional():
    item = build_item(_suggest(confidence=None), now=0.0, ttl_s=1.0)
    assert item is not None
    assert item["confidence"] is None


def test_enqueue_appends_one_jsonl_line(tmp_path):
    queue = tmp_path / "q.jsonl"
    item = enqueue(_suggest(), queue_path=queue, now=10.0, ttl_s=60.0)

    assert item is not None
    lines = queue.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["summary"] == item["summary"]

    # 追加，不重写
    enqueue(_suggest(suggestion_content="另一条"), queue_path=queue, now=11.0, ttl_s=60.0)
    assert len(queue.read_text(encoding="utf-8").splitlines()) == 2


def test_enqueue_creates_parent_dir(tmp_path):
    queue = tmp_path / "deep" / "nested" / "q.jsonl"
    assert enqueue(_suggest(), queue_path=queue) is not None
    assert queue.is_file()


def test_enqueue_swallows_write_error(tmp_path):
    """送达失败不能拖垮 tick。"""
    block = tmp_path / "not-a-dir"
    block.write_text("x", encoding="utf-8")
    assert enqueue(_suggest(), queue_path=block / "q.jsonl") is None


def test_tickresult_object_reads_finding_key():
    """manager 那侧给的是 TickResult 对象，不是 dict。"""

    class _J:
        finding_key = "ch2-ch4-人物-张三"
        suggestion_type = "character_inconsistency"
        suggestion_content = "第2章40岁，第4章45岁"
        reasoning = "矛盾"

    class _R:
        judgment = _J()

        def to_dict(self):
            return _suggest()

    item = build_item(_R(), now=0.0, ttl_s=1.0)
    assert item is not None
    assert item["kind"] == "character_inconsistency"
