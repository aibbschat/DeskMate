"""脑核（xiaojie-brain）——决策/审校/读章工作流，零宿主依赖。

设计约束（见 ``docs/小桔大脑迁移DSH技术方案_2026-12-06.md``）：

1. **不 import ``coworker``**。脑核要能被 DSH、CLI、云端任何载体直接调用，
   宿主能力（密钥、模型注册表、状态目录）一律通过 ``deskmate.memory.llm.configure()``
   在 ``brain/`` 之外注入。
2. **不 import Web 栈**（``mcp`` / ``fastapi`` / ``uvicorn`` / ``starlette``）。
   MCP 包装属于载体适配，放 ``deskmate/mcp/``。
3. 只做纯函数与端口编排：真相源读写走 ``ports.py`` 里的 Protocol。

契约测试：``tests/test_brain_zero_host_dependency.py``。
"""

from __future__ import annotations

__all__ = ["review"]

__version__ = "0.1.0"
