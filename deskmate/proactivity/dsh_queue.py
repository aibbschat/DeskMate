"""DSH 送达队列：把一次 tick 的「建议」写成 DSH 插件能读的一行 JSONL。

分工边界（这个模块只干中间那一段）：

    deskmate/proactivity（judge/disturb/confidence/ledger）  ← 判断该不该说，不动
                 ↓  TickResult
    dsh_queue（本模块）                                     ← 格式化 + 落盘，只搬运算结果
                 ↓  ~/.cache/xiaojie-lab/proactive-queue.jsonl
    dsh-plugins/xiaojie-proactive                           ← inject 要点 + followup 触发

三件明确不做的事：

1. **不判断**。这里不做「要不要说」的任何推理，`action != suggest` 就返回 None。
2. **不调度**。节奏由 `coworker/server/manager.py` 的 extra_tick 决定（30s 一跳，
   带 90 秒让路窗口），本模块不含 sleep、不含循环。
3. **不写台账**。送达凭证由调用方写（manager 的 `_broadcast_deskmate_suggestion`
   或 `scripts/proactivity_bridge.py`），一处只写一次——两边各写一遍会出两行台账，
   「同一条建议重复判定时合并」的纪律就废了。

时效（`expire_at`）：DSH 没开着的时候建议会攒在队列里。等界面打开再原样倒出来，
那不是主动性，是刷屏。所以每条都带过期时间，插件按它丢弃过期项。
默认 `DESKMATE_DSH_TTL_S=900`（15 分钟）——超过一刻钟还说「我刚发现」就是撒谎。
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

#: 触发文案：必须是「不是任务」的指令，否则模型会把要点当成待办去执行。
#: 依据见 docs/ops/proactive-loop-verification.md 的单段式/两段式对照
#: （单段式 5+ 工具调用、未完成；两段式 0 工具、3 秒）。
TRIGGER = (
    "[PROACTIVE] 这是你想对萧哥主动说的一句话，不是任务。"
    "直接用一两句自然的话说出来，不要调用任何工具，不要搜索文件，不要列计划。"
)

DEFAULT_TTL_S = 900.0
QUEUE_ENV = "DESKMATE_DSH_QUEUE"
TTL_ENV = "DESKMATE_DSH_TTL_S"


def default_queue_path() -> Path:
    """队列默认落在实验沙箱旁边（与插件 mount.patch.yml 的口径一致）。"""
    raw = os.environ.get(QUEUE_ENV)
    if raw:
        return Path(raw).expanduser()
    return Path.home() / ".cache" / "xiaojie-lab" / "proactive-queue.jsonl"


def ttl_seconds() -> float:
    try:
        return max(0.0, float(os.environ.get(TTL_ENV, str(DEFAULT_TTL_S))))
    except (TypeError, ValueError):
        return DEFAULT_TTL_S


def build_item(
    result: Any,
    *,
    now: float | None = None,
    ttl_s: float | None = None,
) -> dict[str, Any] | None:
    """TickResult（或它的 to_dict()）→ 队列项；不该说话时返回 None。

    参数接受对象与 dict 两种形态：manager 拿到的是 TickResult，脚本走的是
    `to_dict()`（它还要 JSON 打印），两种都被支持，避免两份口径漂移。
    """
    payload = result if isinstance(result, dict) else _as_dict(result)
    if payload.get("action") != "suggest":
        return None

    content = str(payload.get("suggestion_content") or "").strip()
    if not content:
        # 空内容的建议落到队列里就是一张空卡（已踩：cloud_audit:no_action），
        # 在源头拦掉，别指望下游兜。
        return None

    stype = str(payload.get("suggestion_type") or "generic")
    reasoning = str(payload.get("reasoning") or "").strip()
    confidence = payload.get("confidence")
    doing = str(payload.get("what_user_doing") or "").strip()

    evidence = str(payload.get("evidence") or "").strip()
    context_lines = [
        "你现在想主动对萧哥说一件事。",
        f"类型：{stype}。",
        f"你想说的要点：{content}",
    ]
    if reasoning:
        context_lines.append(f"你这么想的理由：{reasoning}")
    if evidence:
        context_lines.append(f"依据（说出具体来源，别说空话「我记得」）：{evidence}")
    if doing:
        context_lines.append(f"你观察到他在做什么：{doing}")
    if isinstance(confidence, (int, float)):
        context_lines.append(f"你自己的把握程度：{float(confidence):.2f}。")

    created = time.time() if now is None else float(now)
    ttl = ttl_seconds() if ttl_s is None else float(ttl_s)

    return {
        "created_at": created,
        "expire_at": created + ttl,
        "context": "\n".join(context_lines),
        "text": TRIGGER,
        # UI 那一行摘要：太长会被截断，主动消息要能一眼看完。
        "summary": content[:60],
        "kind": stype,
        "confidence": confidence if isinstance(confidence, (int, float)) else None,
        "evidence": evidence,
    }


def _as_dict(result: Any) -> dict[str, Any]:
    """TickResult → dict，顺带把 judgment 里的锚点提上来。

    `finding_key` 是台账的去重锚点（同一处发现合并回同一行），
    `to_dict()` 里没有它，得单独取。
    """
    if hasattr(result, "to_dict"):
        payload = dict(result.to_dict())
        judgment = getattr(result, "judgment", None)
        if judgment is not None:
            payload.setdefault("finding_key", getattr(judgment, "finding_key", "") or "")
        return payload
    return {}


def enqueue(
    result: Any,
    *,
    queue_path: str | Path | None = None,
    base_dir: str | Path | None = None,
    now: float | None = None,
    ttl_s: float | None = None,
) -> dict[str, Any] | None:
    """追加一行到队列；不该说话时返回 None（异常一律不外抛）。

    `base_dir` 只用于日志口径，不参与落盘路径——队列路径是单一事实，
    插件那侧读同一个文件，两边各算一次路径就会读空。
    """
    try:
        item = build_item(result, now=now, ttl_s=ttl_s)
    except Exception:  # noqa: BLE001 — 结构化失败不该拖垮 tick
        return None
    if item is None:
        return None

    path = Path(queue_path).expanduser() if queue_path else default_queue_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 — 送达失败不能影响 tick / scheduler
        return None
    return item
