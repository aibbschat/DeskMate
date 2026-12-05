"""脑核审校编排单测：选章、圣经注入、Markdown 渲染。"""

from __future__ import annotations

from deskmate.brain.review import render_markdown, review_book

_CHAPTERS = [
    {"idx": 1, "title": "第一章：碧蹄馆", "text": "李如在碧蹄馆外勒马。"},
    {"idx": 2, "title": "第二章：夜不收", "text": "夜不收出营。"},
    {"idx": 3, "title": "第三章：归营", "text": "大军归营。"},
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


class _ExcerptReviewer:
    def __init__(self, excerpt):
        self.excerpt = excerpt
        self.prompts = []

    def review(self, title, text, *, style_profile="", bible=""):
        self.prompts.append(text)
        return {
            "title": title,
            "summary": "",
            "analysis": "",
            "issues": [{"type": "史实", "excerpt": self.excerpt, "comment": ""}],
        }


def test_coverage_note_names_unloaded_chapters():
    reviewer = _ExcerptReviewer("李如在碧蹄馆外勒马")
    report = review_book(
        "碧蹄馆", store=_Store(_CHAPTERS), reviewer=reviewer, chapters=["2"]
    )
    text = reviewer.prompts[0]
    assert "【覆盖率】本稿共 3 章" in text
    assert "本次仅加载第 2 章" in text
    assert "其余 2 章本次未加载" in text
    assert report["coverage"]["loaded"] == ["第二章：夜不收"]


def test_truncation_is_explicit_not_silent():
    reviewer = _ExcerptReviewer("李如在碧蹄馆外勒马")
    review_book(
        "碧蹄馆", store=_Store(_CHAPTERS), reviewer=reviewer, chapters=["1"], max_chars=2
    )
    text = reviewer.prompts[0]
    assert "后段未加载" in text
    assert "本章共" in text


def test_verbatim_excerpt_verifies():
    reviewer = _ExcerptReviewer("李如在碧蹄馆外勒马")
    report = review_book(
        "碧蹄馆", store=_Store(_CHAPTERS), reviewer=reviewer, chapters=["1"]
    )
    issue = report["results"][0]["issues"][0]
    assert issue["verified"] is True
    assert report["citations"]["found"] == 1
    assert "正文未见原句" not in render_markdown(report)


def test_paraphrased_excerpt_is_flagged():
    reviewer = _ExcerptReviewer("李如松在碧蹄馆外勒马")  # 多了「松」
    report = review_book(
        "碧蹄馆", store=_Store(_CHAPTERS), reviewer=reviewer, chapters=["1"]
    )
    issue = report["results"][0]["issues"][0]
    assert issue["verified"] is False
    md = render_markdown(report)
    assert "正文未见原句" in md
    assert "引文核验" in md
    assert report["citations"]["unverified"] == 1


def test_short_excerpt_is_unverifiable():
    reviewer = _ExcerptReviewer("勒马")
    report = review_book(
        "碧蹄馆", store=_Store(_CHAPTERS), reviewer=reviewer, chapters=["1"]
    )
    assert report["results"][0]["issues"][0]["verified"] is None
    assert report["citations"]["unverifiable"] == 1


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



def test_chat_with_budget_retries_once_on_empty(monkeypatch):
    """推理模型把预算花光时 content 为空：不调模型参数，只加大预算重试一次。"""
    import deskmate.tools.review as R

    calls = []

    def fake(system, user, *, temperature, max_tokens):
        calls.append(max_tokens)
        return "" if len(calls) == 1 else "ok"

    monkeypatch.setattr(R, "chat", fake)
    assert R._chat_with_budget("s", "u") == "ok"
    assert calls == [4000, 12000]


def test_citation_banner_leads_the_body():
    """核验结论必须最先出现，不能翻到文末才看到。"""
    reviewer = _ExcerptReviewer("李如松在碧蹄馆外勒马")  # 改写 → 未见
    report = review_book(
        "碧蹄馆", store=_Store(_CHAPTERS), reviewer=reviewer, chapters=["1"]
    )
    md = render_markdown(report)
    banner = md.index("引文核验：1 处引文正文未见原句")
    assert banner < md.index("> 覆盖率")
    assert banner < md.index("## 第一章：碧蹄馆")


def test_citation_banner_reports_all_verified():
    reviewer = _ExcerptReviewer("李如在碧蹄馆外勒马")
    report = review_book(
        "碧蹄馆", store=_Store(_CHAPTERS), reviewer=reviewer, chapters=["1"]
    )
    md = render_markdown(report)
    assert "全部逐字命中" in md.splitlines()[2]
