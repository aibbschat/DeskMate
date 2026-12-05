"""脑核审校 MCP 包装：工具注册与宿主注入。"""

from __future__ import annotations

import asyncio

import pytest


@pytest.fixture(autouse=True)
def _restore_llm_globals():
    """configure() 是进程级全局；每个用例后必须还原，避免污染同批次其它测试。"""
    import deskmate.memory.llm as llm

    old = (llm._SECRET_STORE, llm._STATE_DIR_OVERRIDE, llm._DESCRIPTOR_RESOLVER)
    try:
        yield
    finally:
        llm._SECRET_STORE, llm._STATE_DIR_OVERRIDE, llm._DESCRIPTOR_RESOLVER = old
        llm._HEADERS_CACHE.clear()


def test_build_server_registers_tools():
    from deskmate.mcp.review_server import build_server

    server = build_server()
    tools = asyncio.run(server.list_tools())
    names = {t.name for t in tools}
    assert {"brain_list_books", "brain_review_book"} <= names


def test_tools_are_async_so_they_do_not_block_the_loop():
    """同步工具会直接在事件循环里跑：审校长任务期间连 server/discover 都答不了。"""
    from deskmate.mcp.review_server import build_server

    server = build_server()
    internal = server._tool_manager._tools
    assert internal["brain_list_books"].is_async is True
    assert internal["brain_review_book"].is_async is True


def test_configure_host_injects_real_store():
    import deskmate.memory.llm as llm
    from deskmate.mcp.review_server import configure_host

    old = (llm._SECRET_STORE, llm._STATE_DIR_OVERRIDE, llm._DESCRIPTOR_RESOLVER)
    try:
        assert configure_host() is True
        assert llm._SECRET_STORE is not None
        assert llm._STATE_DIR_OVERRIDE is not None
        assert llm._DESCRIPTOR_RESOLVER is not None
    finally:
        # configure() 是进程级全局：测试必须还原，否则污染同批次的其它用例。
        llm._SECRET_STORE, llm._STATE_DIR_OVERRIDE, llm._DESCRIPTOR_RESOLVER = old
        llm._HEADERS_CACHE.clear()


def test_brain_review_tool_with_stub_llm(tmp_path, monkeypatch):
    """MCP 工具全链路：磁盘书稿 → 工具 → 结构化结果（LLM 用 stub）。"""
    import json

    import deskmate.tools.review as review_mod
    from deskmate.mcp import review_server

    manuscripts = tmp_path / "manuscripts"
    manuscripts.mkdir()
    (manuscripts / "测试书.json").write_text(
        json.dumps(
            {
                "name": "测试书",
                "chapters": [
                    {"idx": 1, "title": "第一章：碧蹄馆", "text": "李如松勒马。"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("DESKMATE_DIR", str(tmp_path))
    monkeypatch.setattr(review_mod, "llm_available", lambda: True)
    monkeypatch.setattr(
        review_mod, "chat", lambda *a, **k: '{"summary":"小结","analysis":"分析","issues":[]}'
    )

    server = review_server.build_server()
    result = asyncio.run(
        server.call_tool("brain_review_book", {"book": "测试书", "chapters": "1"})
    )
    text = str(result)
    assert "第一章：碧蹄馆" in text
    assert "小结" in text
