"""静态指令前缀：人设 + 行为纪律，顺序即缓存前缀。

为什么盯这个：
- 往返次数是端到端耗时的主要乘数（D5 实测 41/43 轮只发一个工具调用），而引擎的
  并发执行只在模型一次发多个 tool_calls 时才有意义 ⇒ 必须让模型知道可以批量发。
- 缓存命中的前提是「稳定内容在前、变量在后」，所以人设与纪律必须整块在前面，
  动态内容（环境、技能索引、记忆上下文）只能追加在后面。
"""

from __future__ import annotations

from types import SimpleNamespace

from coworker.agent import (
    _BATCHING_GUIDANCE,
    _FIRST_CONTACT_GUIDANCE,
    _NARRATION_GUIDANCE,
    _compose_static_instructions,
)


def test_batching_guidance_tells_the_model_to_batch_reads():
    text = _BATCHING_GUIDANCE.lower()
    assert "same turn" in text
    # 只鼓励只读批量，不允许把写/命令/需批准的动作混进并发
    assert "never batch writes" in text
    assert "approval" in text


def test_static_prefix_starts_with_the_persona():
    agent = SimpleNamespace(system_prompt="你是小桔，一个写作搭档。")
    instructions = _compose_static_instructions(agent)
    assert instructions.startswith("你是小桔，一个写作搭档。")
    # 三条纪律都在，且顺序固定（人设 → narration → first contact → batching）
    for block in (_NARRATION_GUIDANCE, _FIRST_CONTACT_GUIDANCE, _BATCHING_GUIDANCE):
        assert block in instructions
    order = [
        instructions.index("你是小桔"),
        instructions.index(_NARRATION_GUIDANCE),
        instructions.index(_FIRST_CONTACT_GUIDANCE),
        instructions.index(_BATCHING_GUIDANCE),
    ]
    assert order == sorted(order)


def test_static_prefix_carries_no_per_turn_state():
    """静态前缀里不能有时间戳/会话 id 这类每轮变化的东西，否则缓存前缀每轮失效。"""
    agent = SimpleNamespace(system_prompt="人设")
    first = _compose_static_instructions(agent)
    second = _compose_static_instructions(agent)
    assert first == second
    for needle in ("system-context", "session_id", "2026-"):
        assert needle not in first
