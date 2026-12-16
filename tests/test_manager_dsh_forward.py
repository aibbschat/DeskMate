"""manager 的 DSH 转发：双写不互伤、异常不外抛。

这一段没有分支逻辑，但它站在 scheduler 的路径上——抛一次异常就整轮挂掉，
所以「吞掉一切」这个行为必须有测试兜着。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture()
def manager():
    from coworker.server.manager import SessionManager

    # 只测这一个方法，不跑 __init__（它要 DB / loop / 一堆依赖）。
    return object.__new__(SessionManager)


def test_forward_enqueues_suggestion(manager, monkeypatch):
    import deskmate.proactivity.dsh_queue as dsh_queue

    seen = []
    monkeypatch.setattr(dsh_queue, "enqueue", lambda result: seen.append(result) or {"summary": "x"})

    manager._forward_to_dsh_queue(object())

    assert len(seen) == 1


def test_forward_swallows_errors(manager, monkeypatch):
    """队列写失败只是少说一句话，绝不能让 scheduler 这一轮炸掉。"""
    import deskmate.proactivity.dsh_queue as dsh_queue

    def boom(_result):
        raise RuntimeError("disk full")

    monkeypatch.setattr(dsh_queue, "enqueue", boom)

    manager._forward_to_dsh_queue(object())  # 不抛即通过


def test_forward_tolerates_import_failure(manager, monkeypatch):
    """模块级失败（部署缺文件）也不许冒泡。"""
    monkeypatch.setitem(sys.modules, "deskmate.proactivity.dsh_queue", None)

    manager._forward_to_dsh_queue(object())  # 不抛即通过
