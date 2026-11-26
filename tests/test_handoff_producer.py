"""跨边任务单：小桔这一侧只接「已批准、给小桔、还没人接」的单，且只接一次。"""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from deskmate.proactivity import handoff_producer
from deskmate.proactivity.handoff_cards import (
    APPROVED,
    DONE,
    OWN,
    PEER,
    TAKEN,
    claim,
    list_cards,
    read_card,
    shared_root,
    tasks_dir,
    waiting_for_me,
)


def _folder(tmp_path: Path, monkeypatch) -> Path:
    folder = tmp_path / "shared-agents" / "tasks"
    folder.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DESKMATE_SHARED_TASKS", str(folder))
    return folder


def _card(
    folder: Path,
    card_id: str = "20261126-1500-a1b2",
    recipient: str = OWN,
    status: str = APPROVED,
    approved: str = "是（批准时间：2026-11-26 14:30）",
    claimed_at: str = "",
) -> str:
    text = (
        f"# 任务单 {card_id}\n\n"
        f"- 单号：{card_id}\n"
        f"- 请求方：{PEER}\n"
        f"- 接收方：{recipient}\n"
        f"- 状态：{status}\n"
        "- 日期：2026-11-26\n"
        "- 请干什么：把这一章的错别字挑出来\n"
        "- 做到什么程度：只标错别字，不改句子\n"
        "- 什么时候要：明天上午\n"
        f"- 用户批准：{approved}\n"
        f"- 接单人：{OWN if status == TAKEN else ''}\n"
        f"- 接单时间：{claimed_at}\n\n"
        "## 结果（接收方做完后填）\n\n"
        "- 做了什么：\n"
        "- 结果是什么：\n"
        "- 备注：\n"
        "- 完成时间：\n"
    )
    (folder / f"{card_id}.md").write_text(text, encoding="utf-8")
    return card_id


def test_the_folder_path_comes_from_the_environment(tmp_path: Path, monkeypatch):
    folder = _folder(tmp_path, monkeypatch)
    assert tasks_dir() == folder
    assert shared_root() == folder.parent


def test_a_missing_folder_means_the_feature_is_off(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DESKMATE_SHARED_TASKS", str(tmp_path / "nope" / "tasks"))
    assert handoff_producer._handoff_producer(base_dir=tmp_path) == []


def test_a_card_for_the_other_side_is_left_alone(tmp_path: Path, monkeypatch):
    folder = _folder(tmp_path, monkeypatch)
    _card(folder, recipient=PEER)
    assert waiting_for_me(folder) == []
    assert handoff_producer._handoff_producer(base_dir=tmp_path) == []


def test_an_unapproved_card_is_not_taken(tmp_path: Path, monkeypatch):
    folder = _folder(tmp_path, monkeypatch)
    _card(folder, approved="否", status="待批准")
    assert waiting_for_me(folder) == []
    assert handoff_producer._handoff_producer(base_dir=tmp_path) == []
    assert read_card(folder, "20261126-1500-a1b2").claimed_by == ""


def test_an_approved_card_becomes_a_finding_and_is_claimed(tmp_path: Path, monkeypatch):
    folder = _folder(tmp_path, monkeypatch)
    card_id = _card(folder)
    items = handoff_producer._handoff_producer(base_dir=tmp_path)
    assert len(items) == 1
    item = items[0]
    assert item["kind"] == "handoff"
    assert card_id in item["evidence"]
    assert str(folder / f"{card_id}.md") in item["content"]
    assert "做完了把结果写回这张卡" in item["content"]
    assert item["anchor"] == f"handoff:{card_id}"
    card = read_card(folder, card_id)
    assert card.status == TAKEN and card.claimed_by == OWN and card.claimed_at
    assert (folder / f"{card_id}.claim").is_file()


def test_the_same_card_is_never_taken_twice(tmp_path: Path, monkeypatch):
    folder = _folder(tmp_path, monkeypatch)
    card_id = _card(folder)
    assert claim(read_card(folder, card_id)) is True
    assert claim(read_card(folder, card_id)) is False
    assert waiting_for_me(folder) == []
    assert handoff_producer._handoff_producer(base_dir=tmp_path) == []


def test_a_claimed_card_with_no_result_is_raised_again(tmp_path: Path, monkeypatch):
    folder = _folder(tmp_path, monkeypatch)
    old = (datetime.now() - timedelta(hours=8)).strftime("%Y-%m-%d %H:%M")
    card_id = _card(folder, status=TAKEN, claimed_at=old)
    items = handoff_producer._handoff_producer(base_dir=tmp_path)
    assert [item["kind"] for item in items] == ["handoff_stale"]
    assert "没有结果" in items[0]["content"]
    assert items[0]["anchor"] == f"handoff-stale:{card_id}"


def test_a_finished_card_is_quiet(tmp_path: Path, monkeypatch):
    folder = _folder(tmp_path, monkeypatch)
    _card(folder, status=DONE, claimed_at="2026-11-26 15:00")
    assert handoff_producer._handoff_producer(base_dir=tmp_path) == []


def test_at_most_two_a_pass_and_one_pass_a_window(tmp_path: Path, monkeypatch):
    folder = _folder(tmp_path, monkeypatch)
    ids = ["20261126-1500-a1b2", "20261126-1501-c3d4", "20261126-1502-e5f6"]
    for card_id in ids:
        _card(folder, card_id=card_id)
    first = handoff_producer._handoff_producer(base_dir=tmp_path)
    assert len(first) == handoff_producer.MAX_PER_PASS
    # the third card keeps waiting: the throttle holds the next look until its window
    assert handoff_producer._handoff_producer(base_dir=tmp_path) == []
    still = [card for card in list_cards(folder) if card.status == APPROVED]
    assert len(still) == 1


def test_the_template_file_is_not_a_card(tmp_path: Path, monkeypatch):
    folder = _folder(tmp_path, monkeypatch)
    (folder / "TEMPLATE.md").write_text("# 任务单（空表）\n", encoding="utf-8")
    assert list_cards(folder) == []


def test_a_person_editing_the_card_by_hand_still_parses(tmp_path: Path, monkeypatch):
    folder = _folder(tmp_path, monkeypatch)
    card_id = "20261126-1600-ff00"
    (folder / f"{card_id}.md").write_text(
        f"- 单号: {card_id}\n- 请求方: {PEER}\n- 接收方: {OWN}\n- 状态: {APPROVED}\n"
        "- 请干什么: 查一下备份\n- 用户批准: 是\n",
        encoding="utf-8",
    )
    card = read_card(folder, card_id)
    assert card.what == "查一下备份" and card.approved_yes
    assert [c.id for c in waiting_for_me(folder)] == [card_id]
