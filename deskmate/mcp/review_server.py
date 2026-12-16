"""脑核审校 MCP 包装（载体适配，**不属于** ``deskmate.brain``）。

为什么放在 ``brain/`` 之外：本模块必然 import ``mcp``（连带 starlette/uvicorn），
而 ``tests/test_brain_zero_host_dependency.py`` 会对 ``deskmate.brain.*`` 的
``sys.modules`` 传递闭包断言 denylist 为空。包装层放进脑核 = 自己把自己锁在门外。

本模块只做参数/会话适配，不写业务规则：选章、圣经注入、Markdown 渲染全在
``deskmate.brain.review``。

启动（独立进程）::

    python -m deskmate.mcp.review_server --transport streamable-http --port 18095

它也是 ``memory.llm.configure()`` 的**真实注入点**（脑核内只认端口）：
进程启动时若 OpenWorker 环境可用，就注入真实 ``SecretStore`` / 状态目录 /
provider 描述表；否则保持脑核默认（会尝试惰性 import，失败即「LLM 未就绪」）。
"""
from __future__ import annotations

from mcp.server.fastmcp import FastMCP


def configure_host() -> bool:
    """把 OpenWorker 宿主实现注入脑核。返回是否成功。

    这是 ``configure()`` 约定里的「brain/ 之外的入口适配器」。
    """
    try:
        from coworker.providers.registry import get_descriptor
        from coworker.secrets import SecretStore, state_dir

        from deskmate.memory.llm import configure

        configure(
            secret_store=SecretStore(),
            state_dir=state_dir(),
            descriptor_resolver=get_descriptor,
        )
        return True
    except Exception:  # noqa: BLE001 - 独立运行时允许没有 coworker
        return False


def build_server() -> FastMCP:
    mcp = FastMCP(
        "openworker-brain-review",
        instructions=(
            "小说审校：读章 → 以文学方向（人物/结构/节奏/意图）优先评析，非逐字校对；"
            "细节可提但不抠死，留白/半句是写法还是没写清要结合上下文判断。"
            "读章与圣经都走本地真相源，只读；不修改正文。"
        ),
    )

    @mcp.tool()
    async def brain_list_books() -> list[str]:
        """列出本机可审校的书稿名（~/.deskmate/manuscripts）。"""
        import asyncio

        def _run() -> list[str]:
            from deskmate.brain.adapters import ManuscriptStore

            configure_host()
            return ManuscriptStore().list_books()

        return await asyncio.to_thread(_run)

    @mcp.tool()
    async def brain_review_book(
        book: str,
        chapters: str = "",
        bible_dir: str = "",
        style_profile: str = "",
        max_chars: int = 100_000,
        as_json: bool = False,
    ) -> dict:
        """审校一本书（可指定章节），返回 Markdown 或结构化结果。

        book: 书稿名（见 brain_list_books）。
        chapters: 逗号分隔的章号或标题片段，如 "3,4,5"；空 = 全书。
        bible_dir: 小说目录（读设定圣经用）；空 = 不注入圣经。
        as_json: True 返回结构化 dict，False 返回 {markdown}。
        """
        import asyncio

        def _run() -> dict:
            from deskmate.brain.adapters import (
                FolderBibleStore,
                ManuscriptStore,
                ReviewChapterAdapter,
            )
            from deskmate.brain.review import render_markdown, review_book

            configure_host()
            wanted = [x.strip() for x in chapters.split(",") if x.strip()] or None
            report = review_book(
                book,
                store=ManuscriptStore(),
                reviewer=ReviewChapterAdapter(),
                bible_store=FolderBibleStore(bible_dir) if bible_dir else None,
                chapters=wanted,
                style_profile=style_profile,
                max_chars=max_chars,
            )
            return report if as_json else {"markdown": render_markdown(report)}

        # 必须离开事件循环：审校是同步 LLM 调用（可达数分钟），
        # 直接跑会堵住 MCP server，连健康探测/工具列表都答不了。
        return await asyncio.to_thread(_run)

    return mcp


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="deskmate-brain-review MCP server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "sse", "streamable-http"],
        default="stdio",
        help="传输模式 (default: stdio)",
    )
    parser.add_argument("--port", type=int, default=8095, help="SSE/HTTP 端口 (default: 8095)")
    args = parser.parse_args()
    server = build_server()
    if args.transport == "stdio":
        server.run(transport="stdio")
    else:
        # --port 必须真正生效：FastMCP 默认绑 8000（mount_path 参数对 streamable-http 无效）。
        server.settings.port = args.port
        print(f"deskmate-brain-review MCP server listening on port {args.port} ({args.transport})")
        server.run(transport=args.transport)


if __name__ == "__main__":
    main()
