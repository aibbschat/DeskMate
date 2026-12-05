"""小说记忆 MCP 服务包。

暴露给 OpenWorker agent 的工具：
- analyze_novel(folder)   通读全书，抽取权威人物关系圣经，写入 workspace 记忆
- novel_recall(query, folder)  跨章检索正文片段 + 圣经
- novel_relationships(char, folder)  查某角色的全部关系

**惰性导出**（2026-12-05，脑核解耦第一步）：包级不再 ``from .server import main``。
``server`` 会拖进 FastMCP / Starlette / uvicorn，任何 ``import deskmate.novel_memory.*``
（含叶子模块）都会连带加载整条 Web 栈——这让「脑核零依赖」的契约测试形同虚设，
冷启动也一分没省。``main`` 仍可按旧写法 ``from deskmate.novel_memory import main``
取到（模块级 ``__getattr__``），但只在真正需要时才加载。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

__all__ = ["main"]

if TYPE_CHECKING:  # pragma: no cover - 仅供类型检查，不产生运行时导入
    from .server import main as main


def __getattr__(name: str):
    if name == "main":
        from .server import main

        return main
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted({*globals(), "main"})
