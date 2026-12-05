"""``deskmate.brain.review`` —— 读章 + 审校闭环（脑核第一块可用能力）。

为什么单独一块：现有 ``tools/review.py::review_chapter`` 是**单章**函数，
``report.py`` 里的整书流程把选章、限流、重试、格式化和前端事件耦合在一起。
脑核需要的是「给定书 + 章号列表 → 结构化审校结果」这个纯编排，载体侧
（DSH / CLI / MCP）只负责传参和展示。

用法::

    python -m deskmate.brain.review --book 碧蹄馆 --chapters 3,4,5
    python -m deskmate.brain.review --book 碧蹄馆 --chapters 3 --bible-dir ~/novels/碧蹄馆

脑核零宿主依赖：密钥/模型走 ``memory.llm``（由 ``brain/`` 外的入口注入），
本模块不认识 coworker。
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Iterable, Optional

from .ports import BibleStore, ChapterReviewer, ChapterStore

_DEFAULT_MAX_CHARS = 100_000


def _select_chapters(chapters: list[dict], wanted: Optional[Iterable]) -> list[dict]:
    """按 1-based 序号或标题片段选章；``wanted`` 为空表示全书。"""
    if not wanted:
        return list(chapters)
    picked: list[dict] = []
    for key in wanted:
        k = str(key).strip()
        if not k:
            continue
        hit = None
        if k.isdigit():
            idx = int(k)
            hit = next((c for c in chapters if int(c.get("idx", -1)) == idx), None)
            if hit is None and 1 <= idx <= len(chapters):
                hit = chapters[idx - 1]
        else:
            norm = k.replace(" ", "")
            hit = next(
                (c for c in chapters if norm and norm in str(c.get("title", "")).replace(" ", "")),
                None,
            )
        if hit is not None and hit not in picked:
            picked.append(hit)
    return picked


def _chapter_pairs(chapters: list[dict]) -> list[tuple[str, str]]:
    return [
        (str(c.get("title") or f"第{c.get('idx', '?')}章"), str(c.get("text") or ""))
        for c in chapters
    ]


def _prompt_text(
    pairs: list[tuple[str, str]],
    index: int,
    *,
    max_chars: int,
) -> tuple[str, bool]:
    """返回 (带覆盖率标注的正文, 是否截断)。截断必须显式，不许静默。"""
    from deskmate.perception.file_reader import coverage_note

    title, full = pairs[index]
    partial = bool(max_chars and len(full) > max_chars)
    body = full[:max_chars] if partial else full

    if partial and len(pairs) <= 1:
        note = (
            f"【覆盖率】本稿无章节标记；本次只加载前 {max_chars:,} 字，后段未加载。\n"
            "未加载的部分不等于书里没写：不得据此声称「正文没有」。"
        )
    else:
        note = coverage_note(pairs, index, partial=partial)

    if partial:
        body += (
            f"\n\n（本章共 {len(full):,} 字，本次只加载前 {max_chars:,} 字；"
            "后段未加载，不得据此声称读完本章。）"
        )
    return f"{note}\n\n{body}", partial


class _CiteChapter:
    def __init__(self, label: str, start: int, end: int) -> None:
        self.label = label
        self.start = start
        self.end = end


class _CiteManuscript:
    """给 ``deskmate.bots.citations`` 的最小稿件形状（全文，不截断）。"""

    def __init__(self, text: str, chapters: tuple[_CiteChapter, ...]) -> None:
        self.text = text
        self.chapters = chapters


def _cite_manuscript(chapters: list[dict]) -> _CiteManuscript:
    parts: list[str] = []
    spans: list[_CiteChapter] = []
    offset = 0
    for ch in chapters:
        title = str(ch.get("title") or f"第{ch.get('idx', '?')}章")
        text = str(ch.get("text") or "")
        parts.append(text)
        spans.append(_CiteChapter(title, offset, offset + len(text)))
        offset += len(text) + 2  # "\n\n"
    return _CiteManuscript("\n\n".join(parts), tuple(spans))


def _verify_issues(results: list[dict], manuscript: _CiteManuscript) -> dict:
    """逐条核引文：excerpt 必须是正文原句（只忽略标点空白）。"""
    from deskmate.bots.citations import scan

    stats = {"total": 0, "found": 0, "unverified": 0, "unverifiable": 0}
    for item in results:
        for it in item.get("issues") or []:
            excerpt = str(it.get("excerpt") or "").strip()
            if not excerpt:
                continue
            cites = scan(f"「{excerpt}」", manuscript)
            if not cites:
                it["verified"] = None  # 太短，机械核验不适用
                stats["unverifiable"] += 1
                continue
            ok = all(c.found for c in cites)
            it["verified"] = ok
            stats["total"] += 1
            stats["found" if ok else "unverified"] += 1
    return stats


def review_book(
    book: str,
    *,
    store: ChapterStore,
    reviewer: ChapterReviewer,
    bible_store: Optional[BibleStore] = None,
    chapters: Optional[Iterable] = None,
    style_profile: str = "",
    max_chars: int = _DEFAULT_MAX_CHARS,
) -> dict:
    """读章 → 逐章审校，返回结构化结果（不打印、不落盘）。

    ``chapters`` 为 1-based 序号或标题片段；``None`` = 全书。
    读章带覆盖率标注，超长显式截断；审校结果的引文再过机械核验。
    """
    all_chapters = store.load_chapters(book)
    if not all_chapters:
        return {"book": book, "error": f"书稿不存在或为空：{book}", "results": []}

    selected = _select_chapters(all_chapters, chapters)
    if not selected:
        return {"book": book, "error": "所选章节均不存在", "results": []}

    index_of = {id(c): i for i, c in enumerate(all_chapters)}
    pairs = _chapter_pairs(all_chapters)

    bible_text = ""
    if bible_store is not None:
        try:
            from deskmate.report import format_bible_for_prompt

            bible_text = format_bible_for_prompt(bible_store.read_bible(book))
        except Exception as exc:  # noqa: BLE001 - 圣经只是加分项，不能拖垮审校
            bible_text = ""
            print(f"[warn] 圣经读取失败：{exc}", file=sys.stderr)

    results: list[dict] = []
    truncated: list[str] = []
    for ch in selected:
        i = index_of[id(ch)]
        title = pairs[i][0]
        text, partial = _prompt_text(pairs, i, max_chars=max_chars)
        if partial:
            truncated.append(title)
        result = reviewer.review(
            title,
            text,
            style_profile=style_profile,
            bible=bible_text,
        )
        if isinstance(result, dict):
            result.setdefault("title", title)
        results.append(result)

    citation_stats = _verify_issues(results, _cite_manuscript(selected))

    return {
        "book": book,
        "chapter_count": len(all_chapters),
        "reviewed": [pairs[index_of[id(ch)]][0] for ch in selected],
        "coverage": {
            "total_chapters": len(all_chapters),
            "loaded": [pairs[index_of[id(ch)]][0] for ch in selected],
            "truncated": truncated,
        },
        "citations": citation_stats,
        "results": results,
    }


def render_markdown(report: dict) -> str:
    """把 ``review_book`` 的结构化结果渲染成可提交的 Markdown。

    核验结论放在**最前面**（投递正文先亮结论，再给细节）：引用正文未见原句时，
    读者第一眼就该知道，而不是翻到文末才发现。
    """
    lines: list[str] = [f"# 审校：{report.get('book', '')}", ""]
    if report.get("error"):
        lines.append(f"> {report['error']}")
        return "\n".join(lines) + "\n"

    stats = report.get("citations") or {}
    unverified = [
        str(it.get("excerpt", ""))
        for item in report.get("results", [])
        for it in (item.get("issues") or [])
        if it.get("verified") is False
    ]
    if stats:
        if stats.get("unverified"):
            lines.append(
                f"> ⚠ 引文核验：{stats.get('unverified', 0)} 处引文正文未见原句"
                "（已在下文就地标注，不得当作已写事实引用）。"
            )
        else:
            lines.append(
                f"> 引文核验：{stats.get('total', 0)} 条可核引文全部逐字命中"
                f"（过短未核 {stats.get('unverifiable', 0)} 条）。"
            )
        lines.append("")

    cov = report.get("coverage") or {}
    if cov:
        lines.append(
            f"> 覆盖率：共 {cov.get('total_chapters', '?')} 章；本次加载 "
            f"{'、'.join(cov.get('loaded') or []) or '（无）'}"
            + (f"；截断：{'、'.join(cov.get('truncated') or [])}" if cov.get("truncated") else "")
            + "。未加载的部分不等于书里没写。"
        )
        lines.append("")

    for item in report.get("results", []):
        lines.append(f"## {item.get('title', '（无标题）')}")
        lines.append("")
        if item.get("error"):
            lines.append(f"> {item['error']}")
            lines.append("")
            continue
        if item.get("summary"):
            lines.append(str(item["summary"]))
            lines.append("")
        if item.get("analysis"):
            lines.append(str(item["analysis"]))
            lines.append("")
        issues = item.get("issues") or []
        if issues:
            lines.append("### 问题")
            for it in issues:
                mark = "（正文未见原句）" if it.get("verified") is False else ""
                lines.append(
                    f"- **{it.get('type', '其他')}**：「{it.get('excerpt', '')}」{mark}"
                    f"{(' — ' + it['comment']) if it.get('comment') else ''}"
                )
            lines.append("")

    if stats:
        lines += [
            "---",
            "### 引文核验明细（机械比对）",
            "",
            f"共 {stats.get('total', 0)} 条可核引文：命中 {stats.get('found', 0)}，"
            f"未见 {stats.get('unverified', 0)}，过短未核 {stats.get('unverifiable', 0)}。",
        ]
        if unverified:
            lines.append("- 正文未见：" + "、".join(f"「{x}」" for x in unverified[:8]))
        lines.append("")
    return "\n".join(lines)


def _parse_chapters(raw: Optional[str]) -> Optional[list[str]]:
    if not raw:
        return None
    return [p for p in (x.strip() for x in raw.split(",")) if p]


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m deskmate.brain.review",
        description="读章 + 审校（脑核 CLI，不启动 Tauri / DSH）",
    )
    parser.add_argument("--book", required=True, help="书稿名（~/.deskmate/manuscripts/<name>.json）")
    parser.add_argument("--chapters", help="逗号分隔的章号或标题片段，如 3,4,5；省略=全书")
    parser.add_argument("--bible-dir", help="小说目录（读设定圣经用）；省略=不注入圣经")
    parser.add_argument("--style-profile", default="", help="作者风格画像文本")
    parser.add_argument("--max-chars", type=int, default=_DEFAULT_MAX_CHARS, help="单章正文上限")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON 而非 Markdown")
    parser.add_argument("--out", help="写入文件；省略=stdout")
    args = parser.parse_args(argv)

    from .adapters import FolderBibleStore, ManuscriptStore, ReviewChapterAdapter

    report = review_book(
        args.book,
        store=ManuscriptStore(),
        reviewer=ReviewChapterAdapter(),
        bible_store=FolderBibleStore(args.bible_dir) if args.bible_dir else None,
        chapters=_parse_chapters(args.chapters),
        style_profile=args.style_profile,
        max_chars=args.max_chars,
    )

    payload = json.dumps(report, ensure_ascii=False, indent=2) if args.json else render_markdown(report)
    if args.out:
        from pathlib import Path

        Path(args.out).expanduser().write_text(payload, encoding="utf-8")
    else:
        print(payload)
    return 1 if report.get("error") else 0


if __name__ == "__main__":  # pragma: no cover - CLI 入口
    raise SystemExit(main())
