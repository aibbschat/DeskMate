"""``handoff`` 生产者：把 nanoMuse 送来的任务单变成小桔「该知道的事」。

挂在 ``run_producers_all`` 上，每 tick 被调用一次，内部自节流。产出两条路：

- ``handoff``：已验证、已批准、还没人接的单。抢到锁才产出，所以 Mac 与云端副本
  同时跑也只会有一条。内容带上卡片路径和「做完往哪写」，她不用猜。
- ``handoff_stale``：接了却一直没写结果的单（超过 6 小时）。宁可提醒一次，
  也不让单子烂在「已接」里。

规矩（与 ``shared-agents/README.md`` 同）：没批准的不接、抢到才算、记忆不混、
高风险的事（删/发/付款/发布）永远不走单。找不到文件夹就等于没开，直接返回空。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from deskmate.proactivity.handoff_cards import (
    APPROVED,
    OWN,
    TAKEN,
    claim,
    finding_text,
    stale_claims,
    tasks_dir,
    waiting_for_me,
)
from deskmate.proactivity.health_producers import _throttled
from deskmate.proactivity.ledger import register_producer

logger = logging.getLogger(__name__)

#: 两分钟看一次就够了：任务单是人写的，不会一分钟来十张。
CHECK_EVERY_S = 120
#: 一次最多接两张，剩下的下一轮再说，免得一口气把她的对话塞满。
MAX_PER_PASS = 2


@register_producer("handoff")
def _handoff_producer(base_dir: Optional[Path] = None) -> list:
    """跨边任务单 → ``handoff`` / ``handoff_stale``。"""
    folder = tasks_dir()
    if not folder.is_dir():
        return []
    if not _throttled(base_dir, "producer:handoff", CHECK_EVERY_S):
        return []

    items: list = []
    try:
        for card in waiting_for_me(folder)[:MAX_PER_PASS]:
            if not claim(card):
                continue
            items.append(
                {
                    "kind": "handoff",
                    "content": finding_text(card),
                    "evidence": f"shared-agents/tasks/{card.id}.md 状态={APPROVED} 用户批准=是",
                    "confidence": 0.9,
                    "anchor": f"handoff:{card.id}",
                    "payload": {"card": card.id, "what": card.what},
                }
            )
    except Exception as exc:  # noqa: BLE001  生产者失败绝不阻断 tick
        logger.debug("handoff 生产者读单失败（不阻断）: %s", exc, exc_info=True)

    try:
        for card in stale_claims(folder):
            items.append(
                {
                    "kind": "handoff_stale",
                    "content": (
                        f"《{card.what}》这张单在 {card.claimed_at} 接下了，到现在没有结果。"
                        "要么做完把结果写回卡片，要么说清卡在哪，别让它一直空着。"
                    ),
                    "evidence": f"shared-agents/tasks/{card.id}.md 状态={TAKEN} 接单人={OWN}",
                    "confidence": 0.7,
                    "anchor": f"handoff-stale:{card.id}",
                    "payload": {"card": card.id},
                }
            )
    except Exception as exc:  # noqa: BLE001
        logger.debug("handoff 生产者查超期失败（不阻断）: %s", exc, exc_info=True)

    return items


__all__ = ["CHECK_EVERY_S", "MAX_PER_PASS", "_handoff_producer"]
