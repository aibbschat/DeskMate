"""脑核审校编排单测：选章、圣经注入、Markdown 渲染。"""

from __future__ import annotations

from deskmate.brain.review import render_markdown, review_book

_CHAPTERS = [
    {"idx": 1, "title": "第一章：碧蹄馆", "text": "正文一"},
    {"idx": 2, "title": "第二章：夜不收", "text": "正文二"},
    {"idx": 3, "title": "第三章：归营", "text": "正文三"},
]


class _Store:
    def __init__(self, chapters):
        self.chapters = chapters

    def list_books(self):
        return ["碧蹄馆"]

    def load_chapters(self, book):
        return self.chapters if book == "碧蹄馆" else None


class _Reviewer:
    def __init__(self):
        self.calls = []

    def review(self, title, text, *, style_profile="", bible=""):
        self.calls.append((title, text, style_profile, bible))
        return {
            "title": title,
            "summary": f"{title} 小结",
            "analysis": f"{title} 分析",
            "issues": [{"type": "史实", "excerpt": text, "comment": "考据存疑"}],
        }


class _Bible:
    def __init__(self, docs):
        self.docs = docs

    def read_bible(self, book):
        return self.docs


def test_review_selected_chapters_only():
    reviewer = _Reviewer()
    report = review_book(
        "碧蹄馆",
        store=_Store(_CHAPTERS),
        reviewer=reviewer,
        chapters=["3", "第一章"],
    )
    assert [c[0] for c in reviewer.calls] == ["第三章：归营", "第一章：碧蹄馆"]
    assert len(report["results"]) == 2
    assert report["chapter_count"] == 3


def test_review_all_chapters_when_unspecified():
    reviewer = _Reviewer()
    review_book("碧蹄馆", store=_Store(_CHAPTERS), reviewer=reviewer)
    assert len(reviewer.calls) == 3


def test_missing_book_returns_error():
    report = review_book("不存在", store=_Store(_CHAPTERS), reviewer=_Reviewer())
    assert report["error"]
    assert report["results"] == []
    assert "不存在" in render_markdown(report)


def test_bible_is_rendered_into_prompt():
    reviewer = _Reviewer()
    review_book(
        "碧蹄馆",
        store=_Store(_CHAPTERS),
        reviewer=reviewer,
        bible_store=_Bible({"CHARACTERS": "张三 —— 李四：敌对"}),
        chapters=["1"],
    )
    bible_text = reviewer.calls[0][3]
    assert "张三" in bible_text and "李四" in bible_text


def test_markdown_has_chapters_and_issues():
    reviewer = _Reviewer()
    report = review_book(
        "碧蹄馆", store=_Store(_CHAPTERS), reviewer=reviewer, chapters=["1"]
    )
    md = render_markdown(report)
    assert "# 审校：碧蹄馆" in md
    assert "第一章：碧蹄馆" in md
    assert "考据存疑" in md


def test_full_pipeline_with_stub_llm(tmp_path, monkeypatch):
    """闭环：磁盘书稿 → ManuscriptStore → review_chapter → 结构化结果。

    LLM 用 stub 顶掉，证明的是编排与端口，不是模型质量。
    """
    import json
    import deskmate.tools.review as review_mod

    book = tmp_path / "manuscripts"
    book.mkdir()
    (book / "测试书.json").write_text(
        json.dumps(
            {
                "name": "测试书",
                "chapters": [
                    {"idx": 1, "title": "第一章：碧蹄馆", "text": "李如松在碧蹄馆外勒马。"},
                    {"idx": 2, "title": "第二章：夜不收", "text": "夜不收出营。"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("DESKMATE_DIR", str(tmp_path))
    monkeypatch.setattr(review_mod, "llm_available", lambda: True)
    monkeypatch.setattr(
        review_mod,
        "chat",
        lambda *a, **k: '{"summary":"小结","analysis":"分析","issues":[]}',
    )

    from deskmate.brain.adapters import ManuscriptStore, ReviewChapterAdapter

    report = review_book(
        "测试书",
        store=ManuscriptStore(),
        reviewer=ReviewChapterAdapter(),
        chapters=["2"],
    )
    assert "error" not in report
    assert report["reviewed"] == ["第二章：夜不收"]
    assert report["results"][0]["summary"] == "小结"
    assert "第二章：夜不收" in render_markdown(report)

