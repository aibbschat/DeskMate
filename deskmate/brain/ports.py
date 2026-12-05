"""脑核端口（Protocol）。

脑核只认这些形状，不认具体存储。适配器见 ``adapters.py``，真实实现可在
``brain/`` 之外替换（云端、测试 stub、未来独立包）。
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class ChapterStore(Protocol):
    """书稿读取。``chapters`` 每项至少含 ``idx`` / ``title`` / ``text``。"""

    def list_books(self) -> list[str]:
        ...

    def load_chapters(self, book: str) -> list[dict] | None:
        ...


@runtime_checkable
class BibleStore(Protocol):
    """设定圣经读取，返回 ``{CHARACTERS/OUTLINE/TIMELINE/NOTES: text}``。"""

    def read_bible(self, book: str) -> dict[str, str]:
        ...


@runtime_checkable
class ChapterReviewer(Protocol):
    """单章审校。返回 ``{title, summary, analysis, issues[]}`` 或 ``{error}``。"""

    def review(
        self,
        title: str,
        text: str,
        *,
        style_profile: str = "",
        bible: str = "",
    ) -> dict:
        ...
