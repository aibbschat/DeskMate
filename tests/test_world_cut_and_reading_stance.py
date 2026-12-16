"""P5.5/P5.6：看世界链停机开关 + 读稿先大方向。"""

from __future__ import annotations

import os

from deskmate.cognitive.memory_injector import worldview_context_enabled
from deskmate.memory.world_context import world_channel_enabled
from deskmate.persona import XIAOJU_SYSTEM, for_scene


def test_world_channel_switch(monkeypatch):
    monkeypatch.delenv("DESKMATE_WORLD_CONTEXT", raising=False)
    assert world_channel_enabled() is True  # 单测默认不变
    monkeypatch.setenv("DESKMATE_WORLD_CONTEXT", "0")
    assert world_channel_enabled() is False
    monkeypatch.setenv("DESKMATE_WORLD_CONTEXT", "1")
    assert world_channel_enabled() is True


def test_worldview_injection_switch(monkeypatch):
    monkeypatch.delenv("DESKMATE_WORLDVIEW_CONTEXT", raising=False)
    assert worldview_context_enabled() is True
    monkeypatch.setenv("DESKMATE_WORLDVIEW_CONTEXT", "0")
    assert worldview_context_enabled() is False


def test_persona_reading_stance_is_big_picture_first_and_judges_not_hardcodes():
    s = XIAOJU_SYSTEM
    assert "读作品的时候" in s
    assert "先看大方向" in s
    # 细节该说但不抠死；留白/半句不作死规则，要她自己结合上下文判断
    assert "细节该说" in s and "不要抠到死" in s
    assert "自己结合上下文" in s and "别一律当错" in s
    assert "不是「不完整」" not in s
    assert "校对" in s and "逐句核" in s
    assert "先看大方向" in for_scene("你是圆桌主持人。")


def test_review_tool_description_prioritizes_direction_with_judgment():
    from deskmate.mcp.review_server import build_server

    srv = build_server()
    instr = getattr(srv, "instructions", "") or ""
    assert "非逐字校对" in instr
    assert "不抠死" in instr and "结合上下文判断" in instr
