"""P5 人的触发源：日子 / 关系 / 旧事 + B1 任务配额。

为什么单独一块：原来的主动推理只盯「桌面 + 写稿进度 + 待办」，judge 能看到的
全是「该干活了」。这里从人这一侧补三类候选（只给线索，让 judge 自己决定说不说）：

- 日子：`~/.deskmate/person/dates.json` 里的生日 / 纪念日（未来 N 天或今天）。
  支持农历条目（`lunar_month`/`lunar_day`，可选 `lunar_leap`）：每年换算成当年公历，
  解决「农历生日每年公历日期不同」；农历库缺失时农历条目跳过、公历条目照常（fail-open）。
- 关系：现实人物里久未提到的人（从 memory_chunks / loved_entries / emotion_log
  找最近一次被提到；脱敏名单里的姓名用角色称呼代替，不把姓名再送出去）
- 旧事：悬着的 active intents + 旧 loved_entries（按天轮换一条）

B1 的机械实现也在这一块：
- `classify_kind`：把 suggestion_type 分 task / human / other
- `task_daily_cap_reason`：任务类建议每天至多 N 条（默认 1），超额在 tick 里拦掉，
  让非任务类（日子/关系/旧事/关怀/自我表达）有机会进入每日额度。

只读 DB / 文件；不调 LLM、不写任何状态。
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DATE_RE = re.compile(r"20\d{2}-\d{2}-\d{2}")


def _load_lunar_converter():
    """农历→公历转换器（懒加载）。缺库/任何异常都返回 None —— 农历条目跳过、
    公历条目照常，绝不因可选依赖拖垮整个触发源（云端没装 zhdate 也不崩）。"""
    try:
        from zhdate import ZhDate

        return ZhDate
    except Exception:  # noqa: BLE001 — 可选依赖，缺失即降级
        return None


_lunar_converter = _load_lunar_converter()


def lunar_birthday_gregorian(
    lunar_month: int,
    lunar_day: int,
    today: _dt.date,
    *,
    lunar_leap: bool = False,
) -> _dt.date | None:
    """农历生日在 today 当年或次年的公历日期；换算失败/缺库返回 None。

    农历每年对应的公历日期不同，所以按「今天之后最近一次」算（当年已过就顺延次年）。
    zhdate 已与 lunardate 交叉核验（1977–2027 四个生日 + 反向换算全一致）。
    """
    conv = _lunar_converter
    if conv is None:
        return None
    for year in (today.year, today.year + 1):
        try:
            d = conv(year, int(lunar_month), int(lunar_day), leap_month=bool(lunar_leap)).to_datetime().date()
        except Exception:  # noqa: BLE001 — 该年无此闰月/非法日期，试下一年
            continue
        if d >= today:
            return d
    return None

# 任务类（「该干活了」）：B1 里要 ≤50% 的那一侧
TASK_KINDS = frozenset({
    "plot_contradiction",
    "character_inconsistency",
    "timeline_error",
    "missing_foreshadow",
    "writing_stall",
    "chapter_updated",
    "writing_review",
    "research_gap",
    "task_reminder",
    "task_result",
    "task_anomaly",
    # xiaojie-writing 直投队列的到期承诺提醒（「《夜不收》你说了这周要改」）：
    # 它催的是未动工的稿子，B1 里算任务侧。
    "commitment_nudge",
})
HUMAN_KINDS = frozenset({
    "date_reminder",
    "relationship_recall",
    "old_story_recall",
    "emotional_care",
    "self_expression",
})
# 行为遥测，不是主动建议（不参与 B1/配额）。
TELEMETRY_KINDS = frozenset({"task_result", "task_anomaly", "memory_write_error"})
# xiaojie-proactive 投递 commitment_nudge 后追加的送达回执（一行一条 JSON）。
NUDGE_RECEIPTS_FILE = "proactive_nudge_receipts.jsonl"
SELF_NAMES = frozenset({"萧盛", "尹宣韩"})
# 公共人物（敬重的前辈作家）不做「久未联系」提醒。
PUBLIC_AUTHOR_NAMES = frozenset({"金庸", "梁羽生", "古龙"})


@dataclass
class TriggerItem:
    kind: str  # date | relation | old_story
    line: str
    evidence: str
    days: int | None = None


@dataclass
class HumanTriggers:
    dates: list[TriggerItem] = field(default_factory=list)
    relations: list[TriggerItem] = field(default_factory=list)
    old_stories: list[TriggerItem] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.dates) + len(self.relations) + len(self.old_stories)


def _local_now(now: _dt.datetime | float | int | None = None) -> _dt.datetime:
    if now is None:
        return _dt.datetime.now()
    if isinstance(now, (int, float)):
        return _dt.datetime.fromtimestamp(float(now))
    return now


def _connect(db: Path) -> sqlite3.Connection | None:
    if not db.is_file():
        return None
    try:
        return sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    except sqlite3.Error:
        return None


def _date_from_path(text: str) -> str:
    m = DATE_RE.search(text or "")
    return m.group(0) if m else ""


def _parse_day(s: str) -> _dt.date | None:
    try:
        return _dt.date.fromisoformat(str(s)[:10])
    except Exception:
        return None


def _mask_names(text: str, redact: list[str], aliases: dict[str, str]) -> str:
    out = str(text or "")
    for name in sorted(redact, key=len, reverse=True):
        if name and name in out:
            out = out.replace(name, aliases.get(name, "某人"))
    return out


def _load_redact(base: Path) -> list[str]:
    try:
        raw = json.loads((base / "person" / "redact.json").read_text(encoding="utf-8"))
        return [x for x in raw if isinstance(x, str) and x]
    except Exception:
        return []


def _person_aliases(base: Path) -> dict[str, str]:
    """known_persons 真名 → 人物模型里的角色称呼（妻子/长子/贵人…）。"""
    aliases: dict[str, str] = {}
    con = _connect(base / "deskmate.db")
    if con is None:
        return aliases
    try:
        for topic, category in con.execute(
            "SELECT topic, category FROM profile_items "
            "WHERE layer = 'person_model' AND dimension = 'person'"
        ):
            if topic and category:
                # topic 可能是「萧盛（尹宣韩）」这类复合名
                for nm in [topic] + re.findall(r"（([^）]+)）", topic):
                    nm = nm.strip()
                    if nm:
                        aliases.setdefault(nm, category)
    except sqlite3.Error:
        pass
    finally:
        con.close()
    return aliases


def collect_dates(base: Path, now: _dt.datetime, lookahead_days: int = 3) -> list[TriggerItem]:
    """生日 / 纪念日：读 person/dates.json。

    三种条目：
    - {label, date:"MM-DD"} / {label, month, day}：公历固定日期
    - {label, lunar_month, lunar_day, lunar_leap?}：农历，每年换算成公历
    label 一律过脱敏（真名不进 judge 上下文）。农历库缺失时农历条目跳过。
    """
    p = base / "person" / "dates.json"
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(raw, list):
        return []
    today = now.date()
    redact = _load_redact(base)
    aliases = _person_aliases(base)
    out: list[TriggerItem] = []
    for it in raw:
        if not isinstance(it, dict):
            continue
        label = str(it.get("label") or it.get("name") or "").strip()
        if not label:
            continue
        label = _mask_names(label, redact, aliases)
        kind = str(it.get("kind") or "日子")

        # 农历分支：每年换算，命中窗口内才输出；缺库/换算失败静默跳过
        if it.get("lunar_month") and it.get("lunar_day"):
            if _lunar_converter is None:
                continue
            try:
                lm, ld = int(it["lunar_month"]), int(it["lunar_day"])
                leap = bool(it.get("lunar_leap", False))
            except (TypeError, ValueError):
                continue
            solar = lunar_birthday_gregorian(lm, ld, today, lunar_leap=leap)
            if solar is None:
                continue
            delta = (solar - today).days
            if 0 <= delta <= lookahead_days:
                when = "今天" if delta == 0 else ("明天" if delta == 1 else f"{delta} 天后")
                lunar_txt = f"农历{'闰' if leap else ''}{lm}月{ld}日"
                out.append(
                    TriggerItem(
                        kind="date",
                        line=f"{label}（{kind}，{when}；{solar.isoformat()}，{lunar_txt}）",
                        evidence=f"person/dates.json#{label}",
                        days=delta,
                    )
                )
            continue

        mm, dd = None, None
        date_s = str(it.get("date") or "").strip()
        m = re.match(r"^(?:\d{4}-)?(\d{1,2})-(\d{1,2})$", date_s)
        if m:
            mm, dd = int(m.group(1)), int(m.group(2))
        elif it.get("month") and it.get("day"):
            try:
                mm, dd = int(it["month"]), int(it["day"])
            except (TypeError, ValueError):
                mm = dd = None
        if not mm or not dd:
            continue
        try:
            this_year = _dt.date(today.year, mm, dd)
        except ValueError:
            continue
        nxt = this_year if this_year >= today else _dt.date(today.year + 1, mm, dd)
        delta = (nxt - today).days
        if 0 <= delta <= lookahead_days:
            when = "今天" if delta == 0 else ("明天" if delta == 1 else f"{delta} 天后")
            out.append(
                TriggerItem(
                    kind="date",
                    line=f"{label}（{kind}，{when}；{mm:02d}-{dd:02d}）",
                    evidence=f"person/dates.json#{label}",
                    days=delta,
                )
            )
    out.sort(key=lambda x: (x.days or 0, x.line))
    return out


def collect_relations(
    base: Path,
    now: _dt.datetime,
    min_idle_days: int = 14,
) -> list[TriggerItem]:
    """久未提到的现实人物：只出现角色称呼（脱敏名单里的姓名不送出去）。"""
    db = base / "deskmate.db"
    con = _connect(db)
    if con is None:
        return []
    today = now.date()
    redact = _load_redact(base)
    aliases = _person_aliases(base)
    out: list[TriggerItem] = []
    try:
        names = [
            r[0]
            for r in con.execute(
                "SELECT name FROM known_persons WHERE source = 'real' ORDER BY name"
            )
        ]
        for name in names:
            if not name or name in SELF_NAMES or name in PUBLIC_AUTHOR_NAMES:
                continue
            latest: tuple[_dt.date, str] | None = None
            try:
                for cid, path, sec in con.execute(
                    "SELECT id, source_path, section FROM memory_chunks WHERE content LIKE ?",
                    (f"%{name}%",),
                ):
                    ds = _date_from_path(str(path)) or _date_from_path(str(sec))
                    d = _parse_day(ds) if ds else None
                    if d and d <= today and (latest is None or d > latest[0]):
                        latest = (d, f"memory_chunks:{cid}")
            except sqlite3.Error:
                pass
            try:
                for lid, day in con.execute(
                    "SELECT id, day FROM loved_entries WHERE content LIKE ?", (f"%{name}%",)
                ):
                    d = _parse_day(day)
                    if d and d <= today and (latest is None or d > latest[0]):
                        latest = (d, f"loved_entries:{lid}")
            except sqlite3.Error:
                pass
            try:
                for eid, ts in con.execute(
                    "SELECT id, ts FROM emotion_log WHERE object_ref = ? OR event_summary LIKE ?",
                    (name, f"%{name}%"),
                ):
                    d = _parse_day(ts)
                    if d and d <= today and (latest is None or d > latest[0]):
                        latest = (d, f"emotion_log:{eid}")
            except sqlite3.Error:
                pass
            alias = aliases.get(name, "某人") if name in redact else name
            if latest is None:
                # 只活在档案里的关系（如韩放）：不编「上次」，说清没有近期提到
                out.append(
                    TriggerItem(
                        kind="relation",
                        line=f"{alias}（档案里记得；近期记忆与日记里没再被提到）",
                        evidence="known_persons:source=real",
                        days=None,
                    )
                )
                continue
            idle = (today - latest[0]).days
            if idle >= min_idle_days:
                out.append(
                    TriggerItem(
                        kind="relation",
                        line=f"{alias}（上次被提到 {latest[0].isoformat()}，已 {idle} 天）",
                        evidence=latest[1],
                        days=idle,
                    )
                )
    finally:
        con.close()
    out.sort(key=lambda x: (-(x.days or 9999), x.line))
    return out


def collect_old_stories(
    base: Path,
    now: _dt.datetime,
    *,
    intent_min_age_days: int = 3,
    loved_min_age_days: int = 14,
    max_intents: int = 2,
) -> list[TriggerItem]:
    """悬着的旧事：active 且放了几天的 intents + 每日轮换的一条旧 loved_entry。"""
    db = base / "deskmate.db"
    con = _connect(db)
    if con is None:
        return []
    today = now.date()
    redact = _load_redact(base)
    aliases = _person_aliases(base)
    out: list[TriggerItem] = []
    try:
        try:
            rows = con.execute(
                "SELECT id, ts, goal FROM intents WHERE status = 'active' ORDER BY ts ASC"
            ).fetchall()
        except sqlite3.Error:
            rows = []
        intent_items: list[TriggerItem] = []
        for iid, ts, goal in rows:
            d = _parse_day(ts)
            if not d:
                continue
            age = (today - d).days
            if age < intent_min_age_days:
                continue
            goal_txt = _mask_names(re.sub(r"\s+", " ", str(goal or "")).strip(), redact, aliases)
            if not goal_txt:
                continue
            intent_items.append(
                TriggerItem(
                    kind="old_story",
                    line=f"悬着的旧意图（{age} 天）：{goal_txt[:80]}",
                    evidence=f"intents:{iid}",
                    days=age,
                )
            )
        # 优先拿最近还挂着但已放了几天的（不翻两个月前的旧账）
        intent_items.sort(key=lambda x: (x.days or 0))
        out.extend(intent_items[:max_intents])

        try:
            loved = con.execute(
                "SELECT id, day, content FROM loved_entries ORDER BY id ASC"
            ).fetchall()
        except sqlite3.Error:
            loved = []
        eligible = []
        for lid, day, content in loved:
            d = _parse_day(day)
            if not d or (today - d).days < loved_min_age_days:
                continue
            txt = _mask_names(re.sub(r"\s+", " ", str(content or "")), redact, aliases)
            txt = re.sub(r"🩷\s*萧盛的日记：", "", txt)
            txt = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", txt)
            txt = re.sub(r"\(emote:[^)]*\)", "", txt).strip()
            if txt:
                eligible.append((lid, d, txt))
        if eligible:
            ordinal = today.toordinal()
            lid, d, txt = eligible[ordinal % len(eligible)]
            out.append(
                TriggerItem(
                    kind="old_story",
                    line=f"旧日记（{d.isoformat()}，{(today - d).days} 天前）：{txt[:90]}",
                    evidence=f"loved_entries:id={lid}",
                    days=(today - d).days,
                )
            )
    finally:
        con.close()
    return out


def build_human_triggers(
    base_dir: str | Path | None,
    now: _dt.datetime | float | int | None = None,
    *,
    lookahead_days: int = 3,
    relation_idle_days: int = 14,
) -> HumanTriggers:
    base = Path(base_dir).expanduser() if base_dir else Path("~/.deskmate").expanduser()
    dt = _local_now(now)
    return HumanTriggers(
        dates=collect_dates(base, dt, lookahead_days),
        relations=collect_relations(base, dt, relation_idle_days),
        old_stories=collect_old_stories(base, dt),
    )


def format_human_triggers(triggers: HumanTriggers) -> str:
    """给 judge 的一段；空则返回空串（不占上下文）。"""
    sections: list[str] = []
    for title, items in (
        ("日子", triggers.dates),
        ("关系（久未提到的人）", triggers.relations),
        ("旧事", triggers.old_stories),
    ):
        if items:
            sections.append(f"### {title}\n" + "\n".join(f"- {it.line}（依据 {it.evidence}）" for it in items))
    if not sections:
        return ""
    return (
        "## 人的触发源（不是任务、不是催稿；有值得说的挑一件，没话说就不说）\n\n"
        + "\n\n".join(sections)
    )


# ---------------------------------------------------------------------------
# B1 机械实现：任务类降权（每日额度 + 日报统计）
# ---------------------------------------------------------------------------


def classify_kind(kind: str) -> str:
    k = str(kind or "").strip()
    if k in TASK_KINDS:
        return "task"
    if k in HUMAN_KINDS:
        return "human"
    return "other"


def _day_str(now: _dt.datetime) -> str:
    return now.date().isoformat()


def _ledger_delivered_rows(base: Path, day: str) -> list[dict]:
    """台账里今天真正送达的主动建议行（只认 delivered_at，不认 pending 判定行）。

    用 PRAGMA 兼容只带最小列的单测库（没有 evidence/status/created_at 时给空串）。
    """
    con = _connect(base / "deskmate.db")
    if con is None:
        return []
    try:
        cols = {row[1] for row in con.execute("PRAGMA table_info(proactive_ledger)")}
        if "delivered_at" not in cols:
            return []
        wanted = [
            "id", "source", "kind", "content", "evidence",
            "status", "created_at", "delivered_at",
        ]
        exprs = [c if c in cols else f"'' AS {c}" for c in wanted]
        try:
            rows = con.execute(
                f"SELECT {', '.join(exprs)} FROM proactive_ledger "
                "WHERE substr(delivered_at, 1, 10) = ? ORDER BY delivered_at",
                (day,),
            ).fetchall()
        except sqlite3.Error:
            return []
        return [dict(zip(wanted, r)) for r in rows]
    except sqlite3.Error:
        return []
    finally:
        con.close()


def _nudge_receipt_rows(base: Path, day: str) -> list[dict]:
    """读 xiaojie-proactive 投递 commitment_nudge 后的送达回执（JSONL，坏行跳过）。"""
    path = base / NUDGE_RECEIPTS_FILE
    if not path.is_file():
        return []
    out: list[dict] = []
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:  # noqa: BLE001 — 坏行不阻断日报
            continue
        if not isinstance(obj, dict):
            continue
        ts = str(obj.get("delivered_at") or obj.get("created_at") or obj.get("day") or "")
        if ts[:10] != day:
            continue
        kind = str(obj.get("kind") or "").strip()
        if not kind:
            continue
        out.append({
            "id": str(obj.get("id") or f"nudge:{kind}:{ts}"),
            "source": str(obj.get("source") or "xiaojie-proactive"),
            "kind": kind,
            "content": str(obj.get("content") or obj.get("summary") or ""),
            "evidence": str(obj.get("evidence") or "writing/commitments.json"),
            "status": "delivered",
            "created_at": ts,
            "delivered_at": str(obj.get("delivered_at") or ts),
        })
    return out


def today_delivered_suggestions(
    base_dir: str | Path | None,
    now: _dt.datetime | float | int | None = None,
) -> list[dict]:
    """今天真正送达的主动建议（B1 与每日配额的唯一口径，只读）。

    与 12-17 前的区别（事故复盘后修正）：
      - 只数 delivered_at 当天的送达行；`cloud_audit` 的 pending 判定行不算。
        以前同一条建议会同时落 pending 判定行 + delivered 送达凭证，B1 和配额
        都被双算，Day 1 起配额 3 条实际最多只说出 2 条。
      - 同 (kind, 正文) 去重（措辞一致只算一条）。
      - xiaojie-writing 的 commitment_nudge 直投队列、不进台账；这里并入
        xiaojie-proactive 写下的送达回执（NUDGE_RECEIPTS_FILE），单列可见。
    """
    base = Path(base_dir).expanduser() if base_dir else Path("~/.deskmate").expanduser()
    day = _day_str(_local_now(now))
    rows = _ledger_delivered_rows(base, day) + _nudge_receipt_rows(base, day)
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for r in rows:
        kind = str(r.get("kind") or "").strip()
        if not kind or kind in TELEMETRY_KINDS:
            continue
        content = str(r.get("content") or "")
        norm = " ".join(content.split())
        key = (kind, norm or f"empty:{len(out)}")
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "id": str(r.get("id") or ""),
            "source": str(r.get("source") or ""),
            "kind": kind,
            "content": content,
            "evidence": str(r.get("evidence") or ""),
            "status": str(r.get("status") or "delivered"),
            "created_at": str(r.get("created_at") or ""),
            "delivered_at": str(r.get("delivered_at") or ""),
        })
    out.sort(key=lambda r: (r["delivered_at"], r["kind"]))
    return out


def today_suggestion_kind_counts(
    base_dir: str | Path | None,
    now: _dt.datetime | float | int | None = None,
) -> dict[str, int]:
    """今天真正送达的主动建议按原始 kind 计数（只读，去重）。"""
    out: dict[str, int] = {}
    for row in today_delivered_suggestions(base_dir, now):
        kind = row["kind"]
        out[kind] = out.get(kind, 0) + 1
    return out


def today_suggestion_counts(
    base_dir: str | Path | None,
    now: _dt.datetime | float | int | None = None,
) -> dict[str, int]:
    """今天真正送达的主动建议按 task/human/other 计数（只读）。"""
    counts = {"task": 0, "human": 0, "other": 0}
    for kind, n in today_suggestion_kind_counts(base_dir, now).items():
        counts[classify_kind(kind)] += int(n)
    return counts


def _env_int(name: str, default: int) -> int:
    try:
        return max(0, int(os.environ.get(name, str(default))))
    except (TypeError, ValueError):
        return default


def proactive_daily_cap_reason(
    base_dir: str | Path | None,
    suggestion_type: str,
    now: _dt.datetime | float | int | None = None,
) -> str:
    """人的触发源 / self_expression 的每日配额（2026-12-17 修昨晚刷屏）。

    昨晚 21–22 点同一份「人触发源」被 judge 每 tick 反复挑中，旧 disturb 只按精确
    suggestion_key 冷却，只要措辞变一下就全放行（实测 1 小时 30+ 条）。这里按台账
    做硬配额：
    - 同 kind（date/relationship/old_story）每日 1 条、三者合计 2 条
    - self_expression 每日 1 条
    - 所有主动建议每日总额 3 条（对齐原 DAILY_DELIVERY_CAP）
    """
    kind = str(suggestion_type or "").strip()
    counts = today_suggestion_kind_counts(base_dir, now)
    total = sum(counts.values())
    global_cap = _env_int("DESKMATE_PROACTIVE_DAILY_CAP", 3)
    if global_cap and total >= global_cap:
        return f"P5 配额：今日主动建议已达总额 {global_cap} 条（已 {total}），不顺延刷屏"
    if kind in ("date_reminder", "relationship_recall", "old_story_recall"):
        per_kind = _env_int("DESKMATE_HUMAN_KIND_DAILY_CAP", 1)
        human_total_cap = _env_int("DESKMATE_HUMAN_DAILY_CAP", 2)
        human_total = sum(v for k, v in counts.items() if k in ("date_reminder", "relationship_recall", "old_story_recall"))
        if per_kind and counts.get(kind, 0) >= per_kind:
            return f"P5 配额：{kind} 今日已提 {counts.get(kind, 0)} 次（同 kind 上限 {per_kind}）"
        if human_total_cap and human_total >= human_total_cap:
            return f"P5 配额：人的触发源今日已达 {human_total_cap} 条（已 {human_total}），明天再说"
    if kind == "self_expression":
        cap = _env_int("DESKMATE_SELF_EXPRESSION_DAILY_CAP", 1)
        if cap and counts.get("self_expression", 0) >= cap:
            return f"P5 配额：self_expression 今日已提 {counts.get('self_expression', 0)} 次（上限 {cap}），不重复同一心情"
    return ""


def task_daily_cap_reason(
    base_dir: str | Path | None,
    suggestion_type: str,
    now: _dt.datetime | float | int | None = None,
) -> str:
    """任务类每日额度闸：超额返回拒绝理由，可放行返回空串。"""
    if classify_kind(suggestion_type) != "task":
        return ""
    try:
        cap = int(os.environ.get("DESKMATE_TASK_DAILY_CAP", "1"))
    except (TypeError, ValueError):
        cap = 1
    if cap < 0:
        cap = 0
    counts = today_suggestion_counts(base_dir, now)
    if counts["task"] >= cap:
        return (
            f"B1 配额：今日任务类建议已达上限 {cap}（已发 {counts['task']}），"
            "让位给日子/关系/旧事/关怀"
        )
    return ""
