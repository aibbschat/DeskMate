"""DSH 侧的记忆必须只读。

为什么值得一条测试守：一旦模型手里有 `vault_delete` / `memory_write`，
「记忆是真相源」这条就不成立了——她可以一边道歉一边改掉自己写错的那一行，
而没人看得出来。行文上说得再清楚，也不如工具列表里根本没有。
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from deskmate.memory.server import READ_ONLY_TOOLS, apply_read_only


def _fake_server(names):
    m = FastMCP("t")

    def make(n):
        def fn():
            return n

        fn.__name__ = n
        return fn

    for n in names:
        m.tool()(make(n))
    return m


def test_write_tools_are_removed_and_reads_survive():
    names = [
        "memory_read",
        "memory_search",
        "vault_read",
        "vault_list",
        "memory_write",
        "memory_reset",
        "vault_write",
        "vault_delete",
        "set_active_project",
    ]
    m = _fake_server(names)
    removed = apply_read_only(m._tool_manager)

    assert set(removed) == {"memory_write", "memory_reset", "vault_write", "vault_delete", "set_active_project"}
    left = set(m._tool_manager._tools)
    assert left == {"memory_read", "memory_search", "vault_read", "vault_list"}
    assert left <= READ_ONLY_TOOLS


def test_unknown_future_tool_defaults_to_not_exposed():
    """白名单的意义：以后新加的写工具，不加进名单就不会被暴露。"""
    m = _fake_server(["memory_read", "some_new_dangerous_tool"])
    removed = apply_read_only(m._tool_manager)
    assert removed == ["some_new_dangerous_tool"]
    assert set(m._tool_manager._tools) == {"memory_read"}


def test_apply_twice_is_idempotent():
    m = _fake_server(["memory_read", "vault_write"])
    assert apply_read_only(m._tool_manager) == ["vault_write"]
    assert apply_read_only(m._tool_manager) == []
