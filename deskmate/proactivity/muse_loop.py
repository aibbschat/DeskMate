"""主动性最小闭环 v0.3.1（Muse 范式）· 业务循环（不碰旧 30s tick）。

五段：扫描（``gap_checks`` + 承诺台账）→ 代码核实（投递前复跑）
→ 行动（A 级产物：配图/缺口备忘）→ 时机门控 ``should_speak``
→ 投递（``xiaojie-proactive`` 队列，markdown 本地绝对路径）→ 反馈记账。

红线（见 docs/ops/proactive-muse-design.md v0.3.1）：
- 只写 ``~/.deskmate/proactive_gaps.jsonl``（追加式）、``proactive_muse_receipts.jsonl``
  由插件写；不碰 ``proactive_ledger``；
- A 级产物只落本地副本，不改线上/用户原文件；对外发布/删除永不自动做；
- 时机门控优先于条数：安静时段（23:00–08:00）、用户刚说话、会话仍热、每日 2 条、
  同一 gap 3 天冷却、连续 2 次没回应停提；
- 投递前必须由代码复跑检查/重校验承诺证据；复跑失败 fail-closed（宁可不发）。
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from deskmate.paths import deskmate_base_dir
from deskmate.proactivity import dsh_queue
from deskmate.proactivity.dsh_sessions import (
    collect_recent_activity,
    decode_session,
    iter_user_turns,
    norm_ws,
    session_file_for,
)
from deskmate.proactivity.gap_checks import (
    COLUMN_PATH,
    REGISTRY,
    fetch,
    fetch_status,
    gap_id_of,
    reverify_candidate,
)
from deskmate.proactivity.imagegen import DEFAULT_SIZE, build_cover_prompt, generate_image

GAP_SCHEMA = "proactive_gap.v1"
MUSE_KIND = "muse_gap"
MUSE_QUEUE_TTL_S = 900.0
SUPPORTED_CHECKS = set(REGISTRY) | {"commitment_open"}
# 同类缺口合并汇报：一次只投一条代表，其余记 batched 事件并随同一 3 天冷却静默，
# 避免 11 篇「缺 og:image」连着 6 天逐篇各发一张封面（见 docs/ops/proactive-muse-pilot.md）。
BATCH_EVENT = "batched"
# 承诺类只有台账显式标注了小桔能交付的 A 级产物时才允许主动投递（fail-closed）。
COMMITMENT_DELIVERABLES = {"notes", "checklist", "cover", "draft"}


# --------------------------------------------------------------------------- #
# 路径（调用时解析，方便 DESKMATE_DIR 测试隔离）
# --------------------------------------------------------------------------- #

def gaps_ledger_path() -> Path:
    return deskmate_base_dir() / "proactive_gaps.jsonl"


def commitments_ledger_path() -> Path:
    return deskmate_base_dir() / "proactive_commitments.jsonl"


def receipts_path() -> Path:
    raw = os.environ.get("DESKMATE_MUSE_RECEIPTS")
    if raw:
        return Path(raw).expanduser()
    return deskmate_base_dir() / "proactive_muse_receipts.jsonl"


def artifacts_root() -> Path:
    return deskmate_base_dir() / "proactive_artifacts"


# --------------------------------------------------------------------------- #
# 时机门控（纯函数）
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class SpeakThresholds:
    """试点默认阈值（实现时先写死；之后按实测日志校准）。"""
    quiet_start_hour: int = 23          # 23:00–08:00 安静时段（本地时间）
    quiet_end_hour: int = 8
    idle_minutes: float = 10.0          # 会话最近活动后至少空闲 10 分钟
    recent_user_minutes: float = 15.0   # 最近 15 分钟用户说过话就不打断
    min_interval_minutes: float = 120.0  # 同一会话两次主动最小间隔 ≥2 小时
    daily_cap: int = 2                  # 每天最多 2 条
    gap_cooldown_days: float = 3.0      # 同一缺口 3 天冷却
    max_no_response: int = 2            # 连续 2 次没回应 → 停提


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str


def should_speak(
    now: float,
    *,
    last_activity_ts: float | None,
    last_user_message_ts: float | None,
    last_proactive_ts: float | None,
    today_delivery_count: int,
    gap_last_delivered_ts: float | None = None,
    gap_no_response_count: int = 0,
    gap_already_discussed_today: bool = False,
    gap_done: bool = False,
    gap_suppressed: bool = False,
    new_evidence: bool = False,
    thresholds: SpeakThresholds | None = None,
) -> Decision:
    """纯函数：现在适不适合主动对萧哥说这条缺口。

    返回 ``Decision(allowed, reason)``；reason 是给日志/排查看的中文原因。
    """
    th = thresholds or SpeakThresholds()
    try:
        hour = datetime.fromtimestamp(float(now)).hour
    except (TypeError, ValueError, OSError, OverflowError):
        return Decision(False, "时间戳无效")
    if hour >= th.quiet_start_hour or hour < th.quiet_end_hour:
        return Decision(False, "安静时段（23:00–08:00）")
    if gap_done:
        return Decision(False, "缺口已补齐/已销账")
    if gap_suppressed:
        return Decision(False, "用户说过不用做")
    if gap_already_discussed_today:
        return Decision(False, "今天已经聊到过这个缺口")
    if gap_no_response_count >= th.max_no_response:
        return Decision(False, f"连续 {gap_no_response_count} 次没回应，停提")
    if gap_last_delivered_ts is not None and not new_evidence:
        age = float(now) - float(gap_last_delivered_ts)
        if age < th.gap_cooldown_days * 86400.0:
            return Decision(False, "同一缺口 3 天冷却中")
    if today_delivery_count >= th.daily_cap:
        return Decision(False, f"今日已达上限 {th.daily_cap} 条")
    if last_proactive_ts is not None:
        if float(now) - float(last_proactive_ts) < th.min_interval_minutes * 60.0:
            return Decision(False, "两次主动间隔不足 2 小时")
    if last_activity_ts is None:
        return Decision(False, "无会话活动信号（不知道有没有人/会不会投递）")
    if float(now) - float(last_activity_ts) < th.idle_minutes * 60.0:
        return Decision(False, "会话刚开始/还在跑，未到空闲阈值")
    if last_user_message_ts is not None:
        if float(now) - float(last_user_message_ts) < th.recent_user_minutes * 60.0:
            return Decision(False, "用户最近刚说过话，不打断")
    return Decision(True, "ok")


# --------------------------------------------------------------------------- #
# JSONL 台账 + 状态归并
# --------------------------------------------------------------------------- #

def _iso(ts: float) -> str:
    return datetime.fromtimestamp(float(ts)).astimezone().isoformat(timespec="seconds")


def _parse_ts(value: Any) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value).timestamp()
    except ValueError:
        return None


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    out: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except Exception:  # noqa: BLE001
            continue
        if isinstance(obj, dict):
            out.append(obj)
    return out


def append_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    if not records:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


@dataclass
class GapState:
    gap_id: str
    candidate: dict[str, Any] = field(default_factory=dict)
    done: bool = False
    suppressed: bool = False
    delivered: list[dict[str, Any]] = field(default_factory=list)
    queued: list[dict[str, Any]] = field(default_factory=list)
    last_delivered_ts: float | None = None
    no_response_count: int = 0


def gap_state(records: list[dict[str, Any]], gap_id: str) -> GapState:
    """从追加式台账归并某 gap 的状态（只读、按行序）。"""
    st = GapState(gap_id=gap_id)
    for r in records:
        if str(r.get("gap_id") or "") != gap_id:
            continue
        ev = str(r.get("event") or "")
        if ev == "candidate":
            st.candidate = dict(r)
        elif ev == "done":
            st.done = True
            st.no_response_count = 0
        elif ev == "reopened":
            st.done = False
        elif ev == "queued":
            st.queued.append(r)
        elif ev == "delivered":
            st.delivered.append(r)
            st.no_response_count += 1
            ts = r.get("delivered_ts")
            if not isinstance(ts, (int, float)):
                ts = _parse_ts(r.get("delivered_at"))
            if isinstance(ts, (int, float)) and (
                st.last_delivered_ts is None or ts > st.last_delivered_ts
            ):
                st.last_delivered_ts = float(ts)
        elif ev == "feedback":
            val = str(r.get("value") or r.get("kind") or "").strip()
            if val in ("adopted", "responded", "talked", "accepted"):
                st.no_response_count = 0
            elif val in ("dismissed", "not_needed", "不用", "别做"):
                st.suppressed = True
                st.no_response_count = 0
            elif val == "done":
                st.done = True
                st.no_response_count = 0
            elif val == "reopened":
                st.done = False
                st.suppressed = False
    return st


def _delivered_queue_ids(records: list[dict[str, Any]]) -> set[str]:
    ids: set[str] = set()
    for r in records:
        if r.get("event") == "delivered" and r.get("queue_id"):
            ids.add(str(r["queue_id"]))
    return ids


def last_batch_ts_for_gap(records: list[dict[str, Any]], gap_id: str) -> float | None:
    """同类合并汇报时间：被代表条目带过的 gap 视为已汇报（复用 3 天冷却门）。"""
    latest: float | None = None
    for r in records:
        if r.get("event") != BATCH_EVENT or str(r.get("gap_id") or "") != gap_id:
            continue
        ts = r.get("at_ts")
        if not isinstance(ts, (int, float)):
            ts = _parse_ts(r.get("at"))
        if isinstance(ts, (int, float)) and (latest is None or float(ts) > latest):
            latest = float(ts)
    return latest


def _cooldown_ts(st: GapState, records: list[dict[str, Any]], gap_id: str) -> float | None:
    """本 gap 的最近汇报时间：自身 delivered 或同类合并汇报，取较晚者。"""
    ts = [t for t in (st.last_delivered_ts, last_batch_ts_for_gap(records, gap_id)) if t is not None]
    return max(ts) if ts else None


def commitment_can_deliver(candidate: dict[str, Any]) -> bool:
    """承诺类是否允许主动投递：台账须显式写明小桔能交付的 A 级产物类型。

    没有 deliverable 的承诺（绝大多数是「只有萧哥能拍板/无需小桔动手」）只记账、
    不主动说——设计 §4「置信不足就沉默」与反例①「只提醒，自己不动手」。
    """
    c = candidate.get("commitment") or {}
    return isinstance(c, dict) and str(c.get("deliverable") or "") in COMMITMENT_DELIVERABLES


def pending_queued_for_gap(
    records: list[dict[str, Any]], gap_id: str, now: float
) -> dict[str, Any] | None:
    delivered_ids = _delivered_queue_ids(records)
    for r in reversed(records):
        if r.get("gap_id") != gap_id or r.get("event") != "queued":
            continue
        qid = str(r.get("queue_id") or "")
        if qid and qid in delivered_ids:
            continue
        expire = r.get("expire_at")
        if isinstance(expire, (int, float)) and expire > now:
            return r
    return None


def count_today_usage(records: list[dict[str, Any]], now: float) -> int:
    """今日已实际送达 + 仍在 TTL 内待送达的条数（用于每日上限）。"""
    today = datetime.fromtimestamp(now).astimezone().strftime("%Y-%m-%d")
    delivered_ids = _delivered_queue_ids(records)
    n = 0
    for r in records:
        ev = r.get("event")
        if ev == "delivered":
            ts = r.get("delivered_ts")
            if not isinstance(ts, (int, float)):
                ts = _parse_ts(r.get("delivered_at"))
            if isinstance(ts, (int, float)):
                if datetime.fromtimestamp(ts).astimezone().strftime("%Y-%m-%d") == today:
                    n += 1
        elif ev == "queued":
            qid = str(r.get("queue_id") or "")
            if qid and qid in delivered_ids:
                continue
            expire = r.get("expire_at")
            qts = r.get("queued_ts")
            if not isinstance(qts, (int, float)):
                qts = _parse_ts(r.get("queued_at"))
            if isinstance(expire, (int, float)) and expire > now and isinstance(qts, (int, float)):
                if datetime.fromtimestamp(qts).astimezone().strftime("%Y-%m-%d") == today:
                    n += 1
    return n


def last_proactive_ts(records: list[dict[str, Any]], now: float) -> float | None:
    """最近一次主动（实际送达或仍在 TTL 内的排队）时间，用于最小间隔。"""
    latest: float | None = None
    delivered_ids = _delivered_queue_ids(records)
    for r in records:
        ev = r.get("event")
        ts: float | None = None
        if ev == "delivered":
            v = r.get("delivered_ts")
            ts = float(v) if isinstance(v, (int, float)) else _parse_ts(r.get("delivered_at"))
        elif ev == "queued":
            qid = str(r.get("queue_id") or "")
            if qid and qid in delivered_ids:
                continue
            expire = r.get("expire_at")
            if not (isinstance(expire, (int, float)) and expire > now):
                continue
            v = r.get("queued_ts")
            ts = float(v) if isinstance(v, (int, float)) else _parse_ts(r.get("queued_at"))
        if ts is not None and (latest is None or ts > latest):
            latest = ts
    return latest


# --------------------------------------------------------------------------- #
# 插件送达回执 → 台账 delivered 事件
# --------------------------------------------------------------------------- #

def receipts_to_delivered_events(
    records: list[dict[str, Any]],
    receipts_file: Path,
) -> list[dict[str, Any]]:
    """把插件写的 muse_gap 送达回执转成台账 delivered 事件（幂等）。"""
    existing_qids = _delivered_queue_ids(records)
    queued_by_qid = {
        str(r.get("queue_id")): r
        for r in records
        if r.get("event") == "queued" and r.get("queue_id")
    }
    new_events: list[dict[str, Any]] = []
    seen_new: set[str] = set()
    for rcpt in read_jsonl(receipts_file):
        if str(rcpt.get("kind") or "") != MUSE_KIND:
            continue
        gap_id = str(rcpt.get("gap_id") or "").strip()
        qid = str(rcpt.get("queue_id") or rcpt.get("id") or "").strip()
        if not gap_id or not qid:
            continue
        if qid in existing_qids or qid in seen_new:
            continue
        seen_new.add(qid)
        ts = _parse_ts(rcpt.get("delivered_at")) or time.time()
        q = queued_by_qid.get(qid, {})
        ev: dict[str, Any] = {
            "schema": GAP_SCHEMA,
            "event": "delivered",
            "gap_id": gap_id,
            "queue_id": qid,
            "receipt_id": str(rcpt.get("id") or ""),
            "delivered_at": rcpt.get("delivered_at") or _iso(ts),
            "delivered_ts": ts,
            "summary": str(rcpt.get("content") or q.get("summary") or ""),
            "title": q.get("title") or "",
            "check_id": q.get("check_id") or "",
        }
        if q.get("artifact_paths"):
            ev["artifact_paths"] = q.get("artifact_paths")
        new_events.append(ev)
    return new_events


# --------------------------------------------------------------------------- #
# 候选收集 + 关键词/已聊到判断
# --------------------------------------------------------------------------- #

def _candidate_from_commitment(c: dict[str, Any]) -> dict[str, Any]:
    cid = str(c.get("commitment_id") or "")
    return {
        "schema": GAP_SCHEMA,
        "event": "candidate",
        "gap_id": gap_id_of("commitment_open", cid, "commitment"),
        "check_id": "commitment_open",
        "target": cid,
        "missing_field": "commitment",
        "status": "candidate",
        "checked_at": c.get("created_at") or "",
        "title": str(c.get("object") or ""),
        "evidence": list(c.get("evidence") or []),
        "commitment_id": cid,
        "commitment": {
            "object": c.get("object") or "",
            "missing": c.get("missing") or "",
            "quote": c.get("quote") or "",
            "status": c.get("status") or "open",
            "source": c.get("source") or "",
            "deliverable": c.get("deliverable") or "",
        },
        "check_description": "对话承诺台账中仍 open 的未完成项",
    }


def collect_candidates(
    records: list[dict[str, Any]],
    commitments_path: Path,
) -> list[dict[str, Any]]:
    """合并产物缺口候选（E2 注册表）与承诺台账 open 项，按稳定顺序。"""
    product: list[dict[str, Any]] = []
    seen: set[str] = set()
    for r in records:
        if r.get("event") != "candidate":
            continue
        cid = str(r.get("check_id") or "")
        gid = str(r.get("gap_id") or "")
        if not gid or cid not in REGISTRY or cid == "commitment_shadow_extract":
            continue
        if gid in seen:
            continue
        seen.add(gid)
        product.append(dict(r))

    # 新文章在前：有 published_date 按日期降序；没有的保持原台账顺序
    product.sort(key=lambda r: str(r.get("published_date") or ""), reverse=True)

    commitments: list[dict[str, Any]] = []
    for c in read_jsonl(commitments_path):
        if str(c.get("status") or "") != "open":
            continue
        cand = _candidate_from_commitment(c)
        if cand["gap_id"] in seen:
            continue
        seen.add(cand["gap_id"])
        commitments.append(cand)
    # 承诺按 createdAt 倒序（新近的在前）
    commitments.sort(key=lambda r: str(r.get("checked_at") or ""), reverse=True)
    return product + commitments


def gap_keywords(candidate: dict[str, Any]) -> list[str]:
    """从标题/对象/URL slug 抽可直接字符串匹配的关键词（只用于「已聊到」抑制）。"""
    import re

    raw: list[str] = []
    title = str(candidate.get("title") or "")
    raw.append(title)
    target = str(candidate.get("target") or "")
    if target.startswith("http"):
        slug = target.rstrip("/").rsplit("/", 1)[-1]
        if slug:
            raw.append(slug)
    commitment = candidate.get("commitment") or {}
    if isinstance(commitment, dict):
        raw.append(str(commitment.get("object") or ""))
    tokens: list[str] = []
    for text in raw:
        cleaned = re.sub(r"[《》「」【】（）()\[\]<>]", " ", text)
        for tok in re.split(r"[，。！？：:；;、\s/|]+", cleaned):
            tok = tok.strip().lower()
            if len(tok) >= 4 and tok not in tokens:
                tokens.append(tok)
        # 英文 slug 也可整串匹配
        if re.fullmatch(r"[a-z0-9-]{6,}", cleaned.strip().lower()):
            tok = cleaned.strip().lower()
            if tok not in tokens:
                tokens.append(tok)
    return tokens


def gap_discussed_today(candidate: dict[str, Any], today_user_texts: list[str]) -> bool:
    if not today_user_texts:
        return False
    hay = "\n".join(str(t or "") for t in today_user_texts).lower()
    if not hay:
        return False
    for kw in gap_keywords(candidate):
        if kw and kw in hay:
            return True
    return False


# --------------------------------------------------------------------------- #
# 投递前复跑（产物检查 / 承诺证据）
# --------------------------------------------------------------------------- #

def _verify_commitment_evidence(ev: dict[str, Any]) -> tuple[bool, str]:
    kind = str(ev.get("kind") or "")
    quote = str(ev.get("quote") or "")
    if kind == "user_turn":
        sid = str(ev.get("session_id") or "")
        tid = str(ev.get("turn_id") or "")
        path_s = str(ev.get("session_path") or "")
        try:
            f = Path(path_s) if path_s and Path(path_s).is_file() else session_file_for(sid)
            turns = {t["turn_id"]: t for t in iter_user_turns(decode_session(f))}
        except Exception as e:  # noqa: BLE001
            return False, f"会话读取失败：{e}"
        t = turns.get(tid)
        if not t:
            return False, f"turn {tid} 不存在或不是用户原话"
        if norm_ws(quote) not in norm_ws(str(t.get("text") or "")):
            return False, f"quote 不是 turn {tid} 的用户原话子串"
        return True, ""
    if kind == "file_line":
        p = Path(str(ev.get("path") or ""))
        if not p.is_file():
            return False, f"证据文件不存在：{p}"
        qn = norm_ws(quote)
        if not qn:
            return False, "quote 为空"
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            if qn in norm_ws(line):
                return True, ""
        return False, f"quote 在文件中找不到：{p}"
    return False, f"未知证据类型：{kind!r}"


def reverify_gap(
    candidate: dict[str, Any],
    *,
    commitments: dict[str, dict[str, Any]] | None = None,
    fetch_fn: Callable[[str], tuple[int, str]] = fetch,
    status_fn: Callable[[str], int] = fetch_status,
) -> dict[str, Any]:
    """投递前复跑：产物缺口复跑注册表检查；承诺重校验 status+原话/文件证据。

    返回 ``{ok, resolved, reason, evidence}``；任何不确定 → ok=False（fail-closed）。
    """
    check_id = str(candidate.get("check_id") or "")
    if check_id in REGISTRY:
        return reverify_candidate(candidate, fetch_fn=fetch_fn, status_fn=status_fn)
    if check_id == "commitment_open":
        cid = str(candidate.get("commitment_id") or "")
        rec = (commitments or {}).get(cid)
        if not rec:
            # 调用方没传时现读台账
            for c in read_jsonl(commitments_ledger_path()):
                if str(c.get("commitment_id") or "") == cid:
                    rec = c
                    break
        if not rec:
            return {"ok": False, "reason": f"承诺 {cid} 不在台账"}
        if str(rec.get("status") or "") != "open":
            return {"ok": False, "resolved": True, "reason": "承诺已销账（非 open）"}
        evidence = rec.get("evidence") or []
        if not isinstance(evidence, list) or not evidence:
            return {"ok": False, "reason": "承诺缺少证据"}
        for ev in evidence:
            if not isinstance(ev, dict):
                return {"ok": False, "reason": "承诺证据结构异常"}
            ok, err = _verify_commitment_evidence(ev)
            if not ok:
                return {"ok": False, "reason": err}
        return {"ok": True, "reason": "承诺仍 open 且证据校验通过", "evidence": evidence}
    return {"ok": False, "reason": f"检查项未注册：{check_id!r}"}


# --------------------------------------------------------------------------- #
# 行动：A 级产物（配图 / 缺口备忘），只落本地副本
# --------------------------------------------------------------------------- #

@dataclass
class Artifact:
    markdown: str       # 要模型原样附带的一行（图片或文件链接）
    path: str           # 本地绝对路径
    summary: str        # 一句话汇报摘要
    label: str          # 人类可读产物名
    meta: dict[str, Any] = field(default_factory=dict)


def _safe_alt(s: str) -> str:
    return " ".join((s or "").replace("]", "）").replace("[", "（").split())[:60]


def _short_title(s: str, n: int = 30) -> str:
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _png_ok(path: Path) -> bool:
    try:
        with path.open("rb") as f:
            head = f.read(8)
        return len(head) == 8 and head.startswith(b"\x89PNG\r\n\x1a\n") and path.stat().st_size > 128
    except OSError:
        return False


def _build_article_cover(
    candidate: dict[str, Any],
    *,
    out_root: Path,
    generate_fn: Callable[..., dict[str, Any]] = generate_image,
    prompt_fn: Callable[[str, str], str] = build_cover_prompt,
) -> Artifact:
    gid = str(candidate.get("gap_id") or "")
    title = str(candidate.get("title") or "专栏文章")
    folder = out_root / gid
    folder.mkdir(parents=True, exist_ok=True)
    image_path = folder / "cover.png"
    meta_path = folder / "meta.json"
    prompt = prompt_fn(title, "行业监测")
    meta: dict[str, Any] = {}
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            meta = {}
    reused = (
        image_path.is_file()
        and _png_ok(image_path)
        and meta.get("prompt") == prompt
        and meta.get("model") == "qwen-image-3.0"
        and meta.get("size") == DEFAULT_SIZE
    )
    if not reused:
        result = generate_fn(prompt, image_path)
        meta = {
            "gap_id": gid,
            "check_id": candidate.get("check_id") or "",
            "target": candidate.get("target") or "",
            "title": title,
            "prompt": prompt,
            "model": result.get("model") or "qwen-image-3.0",
            "size": result.get("size") or DEFAULT_SIZE,
            "width": result.get("width"),
            "height": result.get("height"),
            "bytes": result.get("bytes") or image_path.stat().st_size,
            "generated_at": _iso(time.time()),
        }
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    abs_path = str(image_path.resolve())
    short = _short_title(title)
    return Artifact(
        markdown=f"![{_safe_alt(short)} 封面配图]({abs_path})",
        path=abs_path,
        summary=f"写作营「行业监测」专栏《{short}》还没配特色图，我照栏目调性做了一版封面配图发你",
        label="封面配图",
        meta={"gap_id": gid, "image_path": abs_path, **meta},
    )


def _build_commitment_notes(
    candidate: dict[str, Any],
    *,
    out_root: Path,
) -> Artifact:
    gid = str(candidate.get("gap_id") or "")
    c = candidate.get("commitment") or {}
    obj = str(c.get("object") or candidate.get("title") or "未完成事项")
    missing = str(c.get("missing") or "")
    quote = str(c.get("quote") or "")
    lines = [
        f"# 待补事项：{obj}",
        "",
        f"- 还缺什么：{missing}",
        "",
        "## 萧哥原话 / 依据",
        "",
    ]
    if quote:
        lines.append(f"> {quote}")
    for ev in candidate.get("evidence") or []:
        if not isinstance(ev, dict):
            continue
        if ev.get("kind") == "file_line":
            lines.append(f"- 文件依据：{ev.get('path')}:{ev.get('line')} —「{ev.get('quote')}」")
        elif ev.get("kind") == "user_turn":
            lines.append(f"- 对话原话：turn {ev.get('turn_id')} @ {ev.get('time')} —「{ev.get('quote')}」")
    lines += [
        "",
        "---",
        "这是小桔按承诺台账整理的一页缺口备忘，方便直接看/勾；不是催办，也还没动你的原稿。",
    ]
    folder = out_root / gid
    folder.mkdir(parents=True, exist_ok=True)
    note_path = folder / "commitment-notes.md"
    note_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    abs_path = str(note_path.resolve())
    short = _short_title(obj, 24)
    return Artifact(
        markdown=f"[缺口备忘 · {_safe_alt(short)}]({abs_path})",
        path=abs_path,
        summary=f"「{short}」这件你之前说过还没补，我把它整理成一页缺口备忘发你",
        label="缺口备忘",
        meta={"gap_id": gid, "note_path": abs_path, "object": obj},
    )


def build_artifact(
    candidate: dict[str, Any],
    *,
    out_root: Path | None = None,
    generate_fn: Callable[..., dict[str, Any]] = generate_image,
    prompt_fn: Callable[[str, str], str] = build_cover_prompt,
) -> Artifact:
    root = out_root or artifacts_root()
    check_id = str(candidate.get("check_id") or "")
    if check_id == "column_article_og_image_missing":
        return _build_article_cover(
            candidate, out_root=root, generate_fn=generate_fn, prompt_fn=prompt_fn
        )
    if check_id == "commitment_open":
        return _build_commitment_notes(candidate, out_root=root)
    raise ValueError(f"该检查项还没有 A 级产物生成器：{check_id!r}")


# --------------------------------------------------------------------------- #
# 消息上下文 + 队列项
# --------------------------------------------------------------------------- #

def _evidence_hint(candidate: dict[str, Any]) -> str:
    target = str(candidate.get("target") or "")
    check_id = str(candidate.get("check_id") or "")
    if check_id == "commitment_open":
        c = candidate.get("commitment") or {}
        return f"承诺台账 commitment_id={str(candidate.get('commitment_id') or '')}；原话：「{c.get('quote') or ''}」"
    ev = candidate.get("evidence") or []
    if isinstance(ev, list) and ev and isinstance(ev[0], dict):
        e = ev[0]
        return f"{target}（{e.get('selector') or ''} {e.get('observed') or ''}；源码 {e.get('source_hint') or ''}）".strip()
    return target


def build_delivery_context(
    candidate: dict[str, Any], artifact: Artifact, *, peer_count: int = 0
) -> str:
    title = str(candidate.get("title") or "")
    check_id = str(candidate.get("check_id") or "")
    if check_id == "column_article_og_image_missing":
        what = (
            f"写作营网站「行业监测」专栏文章《{title}》还没有设特色图"
            f"（文章页没有 og:image，twitter:card 是 summary）。这是刚用代码复跑确认过的缺口。"
        )
        source = str(candidate.get("target") or "")
    elif check_id == "commitment_open":
        c = candidate.get("commitment") or {}
        what = f"萧哥之前在对话里提过、还没补的事：「{c.get('object') or title}」——{c.get('missing') or ''}"
        source = _evidence_hint(candidate)
    else:
        what = f"写作营网站的一个缺口（{candidate.get('check_description') or check_id}）：{title}"
        source = _evidence_hint(candidate)

    lines = [
        "你现在想主动对萧哥说一件事，不是任务。",
        f"类型：muse_gap（缺口 = {what}）。",
        f"依据（能说清来源，别说空话「我记得」）：{source}",
        f"我已经做好并放在本地：{artifact.label}（A 级产物，没有改线上页面/原文件）。",
        "汇报要求：",
        "- 用一两句自然的话说清「缺什么 + 我已经做好并发你了 + 需要你定的（如有，不急）」，"
        "不列待办清单、不催促、不说教。",
        "- 必须把下面这一行原样放进你的回复里（保留完整的 markdown 符号和绝对路径），"
        "让萧哥在聊天里直接看到；不要只说文件路径让他自己找：",
        artifact.markdown,
        "- 不要调用工具，不要说「放在某目录」，不要声称已经改到线上或原文件。",
    ]
    if peer_count > 1:
        lines.insert(
            -1,
            f"- 同类缺口共 {peer_count} 篇（含这一篇），这次只做一版、只说这一篇；"
            "不要逐篇列举、不要承诺其余篇，末尾可自然带一句「同样情况的还有几篇」。",
        )
    return "\n".join(lines)


def build_queue_item(
    candidate: dict[str, Any],
    artifact: Artifact,
    *,
    now: float,
    queue_id: str,
    ttl_s: float = MUSE_QUEUE_TTL_S,
    peer_count: int = 0,
) -> dict[str, Any]:
    return {
        "created_at": now,
        "expire_at": now + ttl_s,
        "context": build_delivery_context(candidate, artifact, peer_count=peer_count),
        "text": dsh_queue.TRIGGER,
        "summary": artifact.summary[:120],
        "kind": MUSE_KIND,
        "confidence": 0.9,
        "evidence": _evidence_hint(candidate)[:200],
        "gap_id": str(candidate.get("gap_id") or ""),
        "queue_id": queue_id,
        "check_id": str(candidate.get("check_id") or ""),
        "title": str(candidate.get("title") or ""),
        "artifact_paths": [artifact.path],
    }


def enqueue_muse_item(
    item: dict[str, Any],
    *,
    queue_path: Path | None = None,
) -> bool:
    return dsh_queue.append_queue_item(item, queue_path=queue_path)


def queued_event(
    candidate: dict[str, Any],
    artifact: Artifact,
    *,
    now: float,
    queue_id: str,
    ttl_s: float = MUSE_QUEUE_TTL_S,
    peer_count: int = 0,
) -> dict[str, Any]:
    return {
        "schema": GAP_SCHEMA,
        "event": "queued",
        "gap_id": str(candidate.get("gap_id") or ""),
        "queue_id": queue_id,
        "check_id": str(candidate.get("check_id") or ""),
        "title": str(candidate.get("title") or ""),
        "queued_at": _iso(now),
        "queued_ts": now,
        "expire_at": now + ttl_s,
        "summary": artifact.summary,
        "artifact_paths": [artifact.path],
        "peer_count": peer_count,
    }


# --------------------------------------------------------------------------- #
# 主循环（一次只尝试投递一条）
# --------------------------------------------------------------------------- #

def collect_activity(now: float) -> dict[str, Any]:
    return collect_recent_activity(now=now, since_hours=24.0)


def run_once(
    *,
    now: float | None = None,
    dry_run: bool = False,
    gaps_path: Path | None = None,
    commitments_path: Path | None = None,
    receipts_file: Path | None = None,
    queue_path: Path | None = None,
    out_root: Path | None = None,
    thresholds: SpeakThresholds | None = None,
    activity_fn: Callable[[float], dict[str, Any]] = collect_activity,
    reverify_fn: Callable[..., dict[str, Any]] = reverify_gap,
    artifact_fn: Callable[..., Artifact] = build_artifact,
    generate_fn: Callable[..., dict[str, Any]] = generate_image,
    prompt_fn: Callable[[str, str], str] = build_cover_prompt,
    ttl_s: float = MUSE_QUEUE_TTL_S,
) -> dict[str, Any]:
    """跑一轮闭环。返回结构化结果（不打印、不抛业务异常）。

    status: ``queued`` / ``would_deliver`` / ``noop`` / ``error``。
    """
    now_ts = float(now) if now is not None else time.time()
    gp = Path(gaps_path) if gaps_path else gaps_ledger_path()
    cp = Path(commitments_path) if commitments_path else commitments_ledger_path()
    rp = Path(receipts_file) if receipts_file else receipts_path()
    qp = Path(queue_path) if queue_path else dsh_queue.default_queue_path()
    root = Path(out_root) if out_root else artifacts_root()

    try:
        records = read_jsonl(gp)

        # 1) 先吸收插件送达回执（真实送达才计 delivered；试点期保持台账准确）
        new_delivered = receipts_to_delivered_events(records, rp)
        if new_delivered and not dry_run:
            append_jsonl(gp, new_delivered)
        records = records + new_delivered

        candidates = collect_candidates(records, cp)
        activity = activity_fn(now_ts)
        today_count = count_today_usage(records, now_ts)
        last_pro = last_proactive_ts(records, now_ts)
        today_texts = list(activity.get("today_user_texts") or [])

        decisions: list[dict[str, Any]] = []
        eligible: list[dict[str, Any]] = []
        for cand in candidates:
            gid = str(cand.get("gap_id") or "")
            cid = str(cand.get("check_id") or "")
            st = gap_state(records, gid)
            if cid not in SUPPORTED_CHECKS:
                decisions.append({"gap_id": gid, "check_id": cid, "decision": "skip",
                                  "reason": f"检查项未支持：{cid}"})
                continue
            if cid == "commitment_open" and not commitment_can_deliver(cand):
                decisions.append({"gap_id": gid, "check_id": cid, "title": cand.get("title", ""),
                                  "decision": "skip",
                                  "reason": "承诺缺 deliverable 标记：只记账，不主动投递"})
                continue
            pending = pending_queued_for_gap(records, gid, now_ts)
            if pending:
                decisions.append({"gap_id": gid, "check_id": cid, "decision": "skip",
                                  "reason": "已有排队中的同缺口条目"})
                continue
            discussed = gap_discussed_today(cand, today_texts)
            dec = should_speak(
                now_ts,
                last_activity_ts=activity.get("last_activity_ts"),
                last_user_message_ts=activity.get("last_user_message_ts"),
                last_proactive_ts=last_pro,
                today_delivery_count=today_count,
                gap_last_delivered_ts=_cooldown_ts(st, records, gid),
                gap_no_response_count=st.no_response_count,
                gap_already_discussed_today=discussed,
                gap_done=st.done,
                gap_suppressed=st.suppressed,
                thresholds=thresholds,
            )
            decisions.append({"gap_id": gid, "check_id": cid, "title": cand.get("title", ""),
                              "decision": "eligible" if dec.allowed else "skip",
                              "reason": dec.reason})
            if dec.allowed:
                eligible.append(cand)

        # 同类聚合口径：优先让没当过代表的缺口（只有 batched、没有自身 delivered）
        # 当下一轮代表，冷却一过也别重复同一篇。
        eligible.sort(key=lambda c: gap_state(
            records, str(c.get("gap_id") or "")
        ).last_delivered_ts is not None)

        if not eligible:
            return {"ok": True, "status": "noop", "now": _iso(now_ts),
                    "today_count": today_count, "decisions": decisions}

        if dry_run:
            return {"ok": True, "status": "would_deliver", "now": _iso(now_ts),
                    "today_count": today_count, "candidate": eligible[0], "decisions": decisions}

        # 2) 逐条投递前复跑；resolved 的记 done 后继续下一条；其余失败跳过
        commitments_by_id = {
            str(c.get("commitment_id") or ""): c for c in read_jsonl(cp)
        }
        for cand in eligible:
            gid = str(cand.get("gap_id") or "")
            cid = str(cand.get("check_id") or "")
            rv = reverify_fn(cand, commitments=commitments_by_id)
            if rv.get("resolved"):
                ev = {
                    "schema": GAP_SCHEMA,
                    "event": "done",
                    "gap_id": gid,
                    "check_id": cid,
                    "at": _iso(now_ts),
                    "reason": rv.get("reason") or "复跑发现缺口已补上",
                }
                append_jsonl(gp, [ev])
                records.append(ev)
                decisions.append({"gap_id": gid, "check_id": cid, "decision": "done",
                                  "reason": ev["reason"]})
                continue
            if not rv.get("ok"):
                decisions.append({"gap_id": gid, "check_id": cid, "decision": "skip",
                                  "reason": f"复跑未通过：{rv.get('reason') or '未知'}"})
                continue

            # 3) A 级产物（已有有效产物则复用；生成失败 fail-closed）
            try:
                if cid == "column_article_og_image_missing":
                    artifact = artifact_fn(cand, out_root=root, generate_fn=generate_fn,
                                           prompt_fn=prompt_fn)
                else:
                    artifact = artifact_fn(cand, out_root=root)
            except Exception as e:  # noqa: BLE001
                decisions.append({"gap_id": gid, "check_id": cid, "decision": "skip",
                                  "reason": f"产物生成失败：{type(e).__name__}: {e}"})
                continue

            queue_id = f"muse:{gid}:{int(now_ts)}"
            peer_count = 1 + sum(
                1 for c in candidates
                if str(c.get("check_id") or "") == cid
                and str(c.get("gap_id") or "") not in ("", gid)
            )
            item = build_queue_item(cand, artifact, now=now_ts, queue_id=queue_id,
                                    ttl_s=ttl_s, peer_count=peer_count)
            if not enqueue_muse_item(item, queue_path=qp):
                decisions.append({"gap_id": gid, "check_id": cid, "decision": "skip",
                                  "reason": "写 DSH 队列失败"})
                continue
            ev = queued_event(cand, artifact, now=now_ts, queue_id=queue_id,
                              ttl_s=ttl_s, peer_count=peer_count)
            # 同类其余缺口随代表一起「已汇报」，写 batched 事件复用 3 天冷却，
            # 否则下一轮又会挑同类的另一篇，变成每天逐篇发封面。
            batch_events = []
            for c in candidates:
                pgid = str(c.get("gap_id") or "")
                if str(c.get("check_id") or "") != cid or not pgid or pgid == gid:
                    continue
                pst = gap_state(records, pgid)
                if pst.done or pst.suppressed:
                    continue
                batch_events.append({
                    "schema": GAP_SCHEMA,
                    "event": BATCH_EVENT,
                    "gap_id": pgid,
                    "check_id": cid,
                    "batch_queue_id": queue_id,
                    "at": _iso(now_ts),
                    "at_ts": now_ts,
                    "reason": f"同类缺口合并汇报（代表 {gid}），随同一 3 天冷却静默",
                })
            written = [ev] + batch_events
            append_jsonl(gp, written)
            records.extend(written)
            decisions.append({"gap_id": gid, "check_id": cid, "decision": "queued",
                              "reason": "已写入 DSH 队列，等待插件投递"})
            return {
                "ok": True,
                "status": "queued",
                "now": _iso(now_ts),
                "today_count": today_count,
                "gap_id": gid,
                "check_id": cid,
                "queue_id": queue_id,
                "peer_count": peer_count,
                "batched_gaps": [e["gap_id"] for e in batch_events],
                "artifact": {"path": artifact.path, "label": artifact.label,
                             "markdown": artifact.markdown, "summary": artifact.summary},
                "item": item,
                "decisions": decisions,
            }

        return {"ok": True, "status": "noop", "now": _iso(now_ts),
                "today_count": today_count, "decisions": decisions}
    except Exception as e:  # noqa: BLE001 — 慢循环失败不能拖垮调用方
        return {"ok": False, "status": "error", "error": f"{type(e).__name__}: {e}"}


# --------------------------------------------------------------------------- #
# 人工反馈/销账（首期不做自动反馈判别；手标即可）
# --------------------------------------------------------------------------- #

def append_feedback(
    gap_id: str,
    value: str,
    *,
    note: str = "",
    now: float | None = None,
    gaps_path: Path | None = None,
) -> dict[str, Any]:
    ts = float(now) if now is not None else time.time()
    rec = {
        "schema": GAP_SCHEMA,
        "event": "feedback",
        "gap_id": gap_id,
        "value": value,
        "note": note,
        "at": _iso(ts),
        "at_ts": ts,
    }
    append_jsonl(Path(gaps_path) if gaps_path else gaps_ledger_path(), [rec])
    return rec


def summarize_ledger(
    gaps_path: Path | None = None,
    commitments_path: Path | None = None,
) -> dict[str, Any]:
    """只读汇总：给 CLI list 和试点验收用。"""
    gp = Path(gaps_path) if gaps_path else gaps_ledger_path()
    cp = Path(commitments_path) if commitments_path else commitments_ledger_path()
    records = read_jsonl(gp)
    candidates = collect_candidates(records, cp)
    by_event: dict[str, int] = {}
    for r in records:
        ev = str(r.get("event") or "")
        by_event[ev] = by_event.get(ev, 0) + 1
    rows = []
    for cand in candidates:
        st = gap_state(records, str(cand.get("gap_id") or ""))
        rows.append({
            "gap_id": cand.get("gap_id"),
            "check_id": cand.get("check_id"),
            "title": cand.get("title"),
            "status": "done" if st.done else ("suppressed" if st.suppressed else "open"),
            "delivered": len(st.delivered),
            "no_response": st.no_response_count,
            "last_delivered_ts": st.last_delivered_ts,
        })
    return {"events": by_event, "candidates": rows}
