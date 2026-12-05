"""端口适配器：把现有 deskmate 能力贴到脑核端口上。

只允许依赖「已经零 coworker / 零 Web 栈」的模块：
- ``deskmate.writing``（书稿 JSON）
- ``deskmate.novel_memory.core``（圣经、FTS5）
- ``deskmate.tools.review``（审校骨架）

如果哪天其中一个又把 Web 栈拖进来，契约测试会先失败——这是有意的。
"""

from __future__ import annotations

from typing import Optional

from .ports import BibleStore, ChapterStore, ChapterReviewer


class ManuscriptStore:
    """``ChapterStore`` 的默认实现：``~/.deskmate/manuscripts/<book>.json``。

    ``writing.load_manuscript`` 会先把书名过一遍 ``_safe_name``（全角标点变下划线），
    而历史书稿文件是按原名落的（如 ``夜不收：绝命救援.json``）——两边对不上就
    「书稿不存在」。所以这里先走官方口径，再按**原始文件名**兜一次。
    """

    def list_books(self) -> list[str]:
        from deskmate.writing import list_manuscripts

        return [m["name"] for m in list_manuscripts()]

    def load_chapters(self, book: str) -> Optional[list[dict]]:
        from deskmate.writing import load_manuscript

        chapters = load_manuscript(book)
        if chapters:
            return chapters
        return self._load_by_exact_filename(book)

    @staticmethod
    def _load_by_exact_filename(book: str) -> Optional[list[dict]]:
        import json
        from pathlib import Path

        from deskmate.writing import _manuscript_dir

        p = _manuscript_dir() / f"{book}.json"
        if not p.is_file():
            return None
        try:
            return json.loads(Path(p).read_text(encoding="utf-8")).get("chapters")
        except Exception:  # noqa: BLE001
            return None


class FolderBibleStore:
    """``BibleStore``：圣经按**小说目录**组织，而不是按书稿名。"""

    def __init__(self, folder: str) -> None:
        self.folder = folder

    def read_bible(self, book: str) -> dict[str, str]:
        from deskmate.novel_memory.core import read_bible

        return read_bible(self.folder)


class ReviewChapterAdapter:
    """``ChapterReviewer``：复用 ``deskmate.tools.review.review_chapter``。"""

    def review(
        self,
        title: str,
        text: str,
        *,
        style_profile: str = "",
        bible: str = "",
    ) -> dict:
        from deskmate.tools.review import review_chapter

        return review_chapter(
            title,
            text,
            style_profile=style_profile,
            bible=bible,
        )


__all__ = [
    "BibleStore",
    "ChapterReviewer",
    "ChapterStore",
    "FolderBibleStore",
    "ManuscriptStore",
    "ReviewChapterAdapter",
]
