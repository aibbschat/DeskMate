"""判定层在推理模型下的空返回重试。

背景：`minimax-m3.1-flash` 这类推理模型会把 `max_tokens` 全花在 reasoning 上，
content 为空。判定层原来只调一次（max_tokens=1000），于是 json 解析失败，
tick 报「无法解析 LLM 响应」。这与审校路径是同一个坑，处理方式也一致：
**只加大输出预算重试一次，不碰模型内部参数**。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from deskmate.proactivity import judge


def _install_chat(monkeypatch, replies):
    calls = []

    def fake_chat(**kwargs):
        calls.append(kwargs)
        return replies[min(len(calls) - 1, len(replies) - 1)]

    import deskmate.memory.llm as llm

    monkeypatch.setattr(llm, "chat", fake_chat)
    monkeypatch.setattr(llm, "llm_available", lambda: True)
    return calls


def test_empty_content_retries_with_bigger_budget(monkeypatch):
    calls = _install_chat(monkeypatch, ["", '{"should_act": false}'])

    out = judge._call_llm("prompt", max_tokens=1000)

    assert out == '{"should_act": false}'
    assert len(calls) == 2
    assert calls[0]["max_tokens"] == 1000
    assert calls[1]["max_tokens"] >= 6000


def test_non_empty_reply_costs_one_call(monkeypatch):
    calls = _install_chat(monkeypatch, ['{"should_act": true}'])

    out = judge._call_llm("prompt", max_tokens=1000)

    assert out == '{"should_act": true}'
    assert len(calls) == 1


def test_whitespace_only_reply_also_retries(monkeypatch):
    calls = _install_chat(monkeypatch, ["   \n", '{"should_act": false}'])

    judge._call_llm("prompt", max_tokens=1000)

    assert len(calls) == 2
