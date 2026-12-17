"""judge 截断重试：解析失败要重试一次，不能把已经跑完的判断白丢掉。

背景（2026-12-17 实测）：P5 给 judge 输出加了 evidence 字段，回复变长后
max_tokens=1000 更容易被截断；截断的 JSON 括号不闭合，_parse_judgment 直接
判 parse_error。当天 81 次 judge 有 7 次落在这条路上（≈8.6%）。
空返回已有「加大预算重试一次」，截断这条没有。
"""

from __future__ import annotations

from deskmate.proactivity import judge as judge_mod

TRUNCATED = (
    '{\n  "should_act": true,\n  "confidence": 0.7,\n'
    '  "suggestion_type": "relationship_recall",\n'
    '  "suggestion_content": "妻子上次被提到还是 10 月 17'
)
GOOD = (
    '{"should_act": true, "confidence": 0.7, '
    '"suggestion_type": "relationship_recall", '
    '"suggestion_content": "妻子上次被提到还是 10 月 17 日", '
    '"evidence": "memory_chunks:f2c6fe8f08d2cf39"}'
)


def test_truncated_response_retries_with_larger_budget(monkeypatch):
    calls: list[int] = []

    def fake_call_llm(prompt, model=None, max_tokens=1000):
        calls.append(max_tokens)
        return TRUNCATED if len(calls) == 1 else GOOD

    monkeypatch.setattr(judge_mod, "_call_llm", fake_call_llm)
    result = judge_mod.judge_proactive_action("ctx")

    assert calls == [1000, 4000]
    assert result.suggestion_type == "relationship_recall"
    assert result.evidence == "memory_chunks:f2c6fe8f08d2cf39"


def test_still_unparseable_after_retry_returns_parse_error(monkeypatch):
    calls: list[int] = []

    def fake_call_llm(prompt, model=None, max_tokens=1000):
        calls.append(max_tokens)
        return TRUNCATED

    monkeypatch.setattr(judge_mod, "_call_llm", fake_call_llm)
    result = judge_mod.judge_proactive_action("ctx")

    assert calls == [1000, 4000]
    assert result.suggestion_type == "parse_error"
    assert result.should_act is False


def test_parse_ok_does_not_retry(monkeypatch):
    calls: list[int] = []

    def fake_call_llm(prompt, model=None, max_tokens=1000):
        calls.append(max_tokens)
        return GOOD

    monkeypatch.setattr(judge_mod, "_call_llm", fake_call_llm)
    result = judge_mod.judge_proactive_action("ctx")

    assert calls == [1000]
    assert result.suggestion_type == "relationship_recall"
