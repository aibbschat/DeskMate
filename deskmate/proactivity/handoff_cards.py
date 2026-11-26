"""跨边任务单：小桔与 nanoMuse 之间唯一的一条通路。

共享文件夹里一张 Markdown 就是一件事：请求方写、用户批、接收方做、结果写回同一张卡。
这里是收件的那一半：扫「已批准、接收方是小桔、还没人接」的单，用独占锁文件抢下来，
再交给主动管道，让小桔在自己的对话里知道有这么个活。

三条硬规矩（与 `shared-agents/README.md` 一致，代码里也拦）：
1. 没批准的单不接。`用户批准` 不是「是」就当没看见。
2. 一张单只接一次。锁文件用 ``O_EXCL`` 建，抢输的一方看到文件就走。
3. 记忆不混。任务单只带「这次做什么」，不读、不写任何一方的记忆。

路径可用 ``DESKMATE_SHARED_TASKS`` 覆盖，默认 ``~/workspace/shared-agents/tasks``。
"""

from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

#: 两边在卡片上的名字，与卡片里的写法一字不差。
OWN = "小桔"
PEER = "nanoMuse"

DRAFT = "待批准"
APPROVED = "已批准待接"
TAKEN = "已接"
DONE = "已完成"

#: 一张单最多这么大；再大就不是任务单了。
MAX_CARD_BYTES = 64 * 1024
#: 接了却一直没写结果的单，超过这么久就再提一次，免得烂在「已接」里。
STALE_AFTER_S = 6 * 3600

_ID = re.compile(r"^(\d{8})-(\d{4})-([0-9a-z]{4})$")
_FIELDS = {
    "单号": "id",
    "请求方": "requester",
    "接收方": "recipient",
    "状态": "status",
    "日期": "date",
    "请干什么": "what",
    "做到什么程度": "done_when",
    "什么时候要": "due",
    "用户批准": "approved",
    "接单人": "claimed_by",
    "接单时间": "claimed_at",
    "做了什么": "did",
    "结果是什么": "result",
}


def tasks_dir() -> Path:
    """共享区的任务单文件夹。文件夹不在，就是这套功能没开。"""
    raw = os.environ.get("DESKMATE_SHARED_TASKS", "").strip()
    return Path(raw).expanduser() if raw else Path("~/workspace/shared-agents/tasks").expanduser()


def shared_root() -> Path:
    """两张给彼此看的卡片所在的文件夹，给小桔的文件工具当一个只读根。"""
    return tasks_dir().parent


@dataclass
class Card:
    id: str
    requester: str = ""
    recipient: str = ""
    status: str = DRAFT
    date: str = ""
    what: str = ""
    done_when: str = ""
    due: str = ""
    approved: str = "否"
    claimed_by: str = ""
    claimed_at: str = ""
    did: str = ""
    result: str = ""
    path: Optional[Path] = field(default=None, compare=False)

    @property
    def approved_yes(self) -> bool:
        return self.approved.strip().startswith("是")


def parse(text: str, path: Optional[Path] = None) -> Optional[Card]:
    """读一张卡；没有单号的返回 None（不是卡，别猜）。"""
    values: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith(("-", "*")):
            continue
        parts = re.split(r"([：:])", stripped[1:].strip(), maxsplit=1)
        if len(parts) < 3:
            continue
        name = _FIELDS.get(parts[0].strip())
        if name:
            values[name] = parts[2].strip()
    if not values.get("id"):
        return None
    return Card(path=path, **values)


def read_card(folder: Path, card_id: str) -> Optional[Card]:
    if not _ID.match(card_id):
        return None
    path = folder / f"{card_id}.md"
    if path.is_symlink() or not path.is_file():
        return None
    try:
        if path.stat().st_size > MAX_CARD_BYTES:
            return None
        return parse(path.read_text(encoding="utf-8"), path)
    except OSError:
        return None


def list_cards(folder: Optional[Path] = None) -> list[Card]:
    target = folder if folder is not None else tasks_dir()
    if not target.is_dir():
        return []
    out: list[Card] = []
    for path in sorted(target.glob("*.md")):
        # 只有 <单号>.md 才是单：同一层还放着 README.md 和 TEMPLATE.md
        if not _ID.match(path.stem):
            continue
        card = read_card(target, path.stem)
        if card is not None:
            out.append(card)
    return out


def waiting_for_me(folder: Optional[Path] = None) -> list[Card]:
    """已批准、接收方是小桔、还没被接走的单。"""
    return [
        card
        for card in list_cards(folder)
        if card.status == APPROVED and card.approved_yes and card.recipient == OWN
    ]


def _stamp(at: Optional[datetime] = None) -> str:
    return (at or datetime.now()).strftime("%Y-%m-%d %H:%M")


def _set_status(card: Card, status: str, extra: dict[str, str]) -> bool:
    """把状态写回卡片。整张重写不现实（本模块只管读和抢），只改这两行。"""
    path = card.path
    if path is None:
        return False
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    wanted = {"状态": status, **extra}
    seen: set[str] = set()
    for index, line in enumerate(lines):
        parts = re.split(r"([：:])", line.strip().lstrip("-* ").strip(), maxsplit=1)
        if len(parts) < 3:
            continue
        key = parts[0].strip()
        if key in wanted:
            lines[index] = f"- {key}：{wanted[key]}"
            seen.add(key)
    for key, value in wanted.items():
        if key not in seen:
            lines.append(f"- {key}：{value}")
    try:
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        return False
    card.status = status
    return True


def claim(card: Card, who: str = OWN) -> bool:
    """抢单：锁文件建成即成功。抢输的一方看到文件就放弃，读和写之间不留窗口。"""
    path = card.path
    if path is None:
        return False
    lock = path.with_suffix(".claim")
    try:
        handle = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        return False
    except OSError as exc:
        logger.debug("handoff 抢单失败（不阻断）：%s", exc)
        return False
    stamp = _stamp()
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            fh.write(f"{who} {stamp}\n")
    except OSError:
        lock.unlink(missing_ok=True)
        return False
    if not _set_status(card, TAKEN, {"接单人": who, "接单时间": stamp}):
        # 卡片改不了就别占着锁：否则这张单谁都接不走
        lock.unlink(missing_ok=True)
        return False
    return True


def _claimed_at_epoch(card: Card) -> float:
    try:
        return datetime.strptime(card.claimed_at, "%Y-%m-%d %H:%M").timestamp()
    except (TypeError, ValueError):
        return time.time()


def stale_claims(folder: Optional[Path] = None) -> list[Card]:
    """接了却没有结果的单，超过 ``STALE_AFTER_S`` 仍空着。"""
    now = time.time()
    return [
        card
        for card in list_cards(folder)
        if card.status == TAKEN
        and card.claimed_by == OWN
        and not card.result.strip()
        and now - _claimed_at_epoch(card) > STALE_AFTER_S
    ]


def finding_text(card: Card) -> str:
    """交给主动管道的那段话。把「在哪、做完往哪写」一起说清，她就不用猜。"""
    lines = [
        f"{PEER} 送来一张任务单，用户已经批准了：《{card.what}》",
    ]
    if card.done_when:
        lines.append(f"做到什么程度：{card.done_when}")
    if card.due:
        lines.append(f"什么时候要：{card.due}")
    lines.append(f"卡片在 {card.path}。")
    lines.append(
        "做完了把结果写回这张卡：用 replace_in_file 改这几行，别重写整张："
        "「- 做了什么：」「- 结果是什么：」「- 完成时间：」各填一行，"
        "「- 状态：」改成「已完成」。再把这几件真实做过的事说给我听。"
    )
    lines.append("做不了就照实说，别让单子空着；这是用户批过的活，不能推回给请求方。")
    return "\n".join(lines)


__all__ = [
    "APPROVED",
    "Card",
    "DONE",
    "DRAFT",
    "OWN",
    "PEER",
    "TAKEN",
    "claim",
    "finding_text",
    "list_cards",
    "parse",
    "read_card",
    "shared_root",
    "stale_claims",
    "tasks_dir",
    "waiting_for_me",
]
