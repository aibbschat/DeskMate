"""脑核零宿主依赖契约测试（1.4 门禁）。

为什么用子进程：pytest 本轮进程已经被 ``tests/conftest.py`` 拉进了 coworker，
``sys.modules`` 断言必然失败。只能在全新解释器里 import。

denylist 覆盖**传递闭包**：``deskmate/novel_memory/__init__.py`` 曾经
``from .server import main``，任何叶子模块 import 都连带 19 个 uvicorn 模块。
只查直接 import 行的 grep 型测试会「通过」而冷启动没有变轻。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DENY = ("coworker", "fastapi", "uvicorn", "starlette", "mcp")

_PROBE = """
import sys
import {mod}
bad = sorted({{m.split('.')[0] for m in sys.modules}} & set({deny!r}))
print(','.join(bad))
"""


def _loaded_denied(module: str) -> str:
    code = _PROBE.format(mod=module, deny=list(DENY))
    out = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout.strip()


def test_brain_package_has_no_host_deps():
    assert _loaded_denied("deskmate.brain") == ""


def test_brain_review_has_no_host_deps():
    assert _loaded_denied("deskmate.brain.review") == ""


def test_brain_adapters_have_no_host_deps():
    assert _loaded_denied("deskmate.brain.adapters") == ""


def test_novel_memory_is_lazy():
    """惰性 ``__init__``：叶子模块 import 不再拖 Web 栈。"""
    assert _loaded_denied("deskmate.novel_memory") == ""
    assert _loaded_denied("deskmate.memory.llm") == ""


@pytest.mark.parametrize(
    "module",
    [
        "deskmate.novel_memory.core",
        "deskmate.memory.llm",
        "deskmate.llm_channels",
    ],
)
def test_p0_modules_have_no_host_deps(module):
    """P0「脑靠壳」清单：这些模块 import 时不得出现 denylist（传递闭包）。"""
    assert _loaded_denied(module) == ""


def test_configure_can_replace_every_coworker_hook():
    """``configure()`` 必须覆盖三个回落点，否则 chat() 一跑就把 coworker 拉回来。"""
    code = """
import sys
import deskmate.memory.llm as llm

class SecretStore:
    def get(self, key):
        return {"api_key": "k", "base_url": "https://example.invalid/v1"}

llm.configure(
    secret_store=SecretStore(),
    state_dir="/nonexistent-state-dir",
    descriptor_resolver=lambda name: None,
)
assert llm._secret_store().__class__.__name__ == "SecretStore"
assert str(llm._state_dir()) == "/nonexistent-state-dir"
assert llm._descriptor("xiaomi") is None
bad = sorted({m.split('.')[0] for m in sys.modules} & {"coworker"})
print(",".join(bad))
"""
    out = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert out.stdout.strip() == ""
