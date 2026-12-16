#!/usr/bin/env python3
"""人物模型探针：她现在认为「关于萧盛这个人」知道什么，一眼看完。

    python scripts/person_model_probe.py                  # 全列（候选 / 已校准 / 已判错都标出）
    python scripts/person_model_probe.py --active-only    # 只看校准过的（真正在用的）
    python scripts/person_model_probe.py --category 约     # 按中文类名筛
    python scripts/person_model_probe.py --check          # P1 退出判据的机器检查（只读，可进 CI）
    python scripts/person_model_probe.py --json           # 机器可读

只读：不调 LLM，不写库。
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from deskmate.person.model import CATEGORIES, CATEGORY_ORDER, LAYER, Entry  # noqa: E402
from deskmate.person.store import (  # noqa: E402
    known_person_sources,
    list_entries,
    real_person_names,
)

LABEL_TO_CAT = {v: k for k, v in CATEGORIES.items()}
STATUS_BADGE = {"candidate": "候选", "active": "已校准", "retired": "已判错"}


def _db(base: Path) -> Path:
    return base / "deskmate.db"


def probe(base: Path, *, status: str | None = None, category: str | None = None) -> dict:
    db = _db(base)
    entries = list_entries(db, status=status, category=category)
    return {"entries": entries, "known_persons": known_person_sources(db), "real_persons": real_person_names(db)}


def check(base: Path) -> tuple[bool, list[str], list[str]]:
    """返回 (是否全过, 通过项, 失败项)。只做能机械断定的不变量。"""
    db = _db(base)
    ok: list[str] = []
    bad: list[str] = []
    entries = list_entries(db)
    conn = sqlite3.connect(str(db))
    try:
        raw_n = conn.execute(
            "SELECT COUNT(*) FROM profile_items WHERE layer=?", (LAYER,)
        ).fetchone()[0]
    finally:
        conn.close()

    if raw_n != len(entries):
        bad.append(f"有 {raw_n - len(entries)} 条无法解析（缺 evidence 或 person 未标 reality）")
    else:
        ok.append(f"{len(entries)} 条均可解析")

    for cat in CATEGORY_ORDER:
        its = [e for e in entries if e.category == cat]
        if len(its) >= 5:
            ok.append(f"{CATEGORIES[cat]}({cat}) {len(its)} 条")
        else:
            bad.append(f"{CATEGORIES[cat]}({cat}) 只有 {len(its)} 条，少于 5")

    no_ev = [e.id for e in entries if not e.evidence]
    if no_ev:
        bad.append(f"缺证据的条目：{', '.join(no_ev[:5])}")
    else:
        ok.append("每条都有 evidence")

    bad_reality = [e.id for e in entries if e.category == "person" and e.reality != "real"]
    if bad_reality:
        bad.append(f"person 类混入非现实人物：{', '.join(bad_reality[:5])}")
    else:
        ok.append("person 类全部为现实人物（reality=real）")

    sources = known_person_sources(db)
    real = real_person_names(db)
    if len(real) >= 8:
        ok.append(f"known_persons 现实人物 {len(real)} 个（source=real）")
    else:
        bad.append(f"known_persons 只有 {len(real)} 个现实人物，少于 8")
    if sources.get("seed", 0) > 0:
        ok.append(f"书稿角色保留在 source=seed（{sources.get('seed', 0)} 个），未混进现实区")
    else:
        bad.append("known_persons 没有 source=seed 的书稿角色——现实/虚构分区不成立")

    n_active = sum(1 for e in entries if e.status == "active")
    if n_active == 0:
        ok.append("人工校准待做：active=0，全部仍是 candidate（不会进入注入）")
    else:
        ok.append(f"已校准 active {n_active} 条")
    return not bad, ok, bad


def render(data: dict, *, show_evidence: bool) -> str:
    lines: list[str] = ["人物模型：她现在认为「关于萧盛这个人」知道什么", ""]
    by_cat: dict[str, list[Entry]] = {}
    for e in data["entries"]:
        by_cat.setdefault(e.category, []).append(e)
    for cat in CATEGORY_ORDER:
        its = by_cat.get(cat, [])
        if not its:
            continue
        badge_counts = {}
        for e in its:
            badge_counts[e.status] = badge_counts.get(e.status, 0) + 1
        lines.append(f"【{CATEGORIES[cat]} · {cat}】{len(its)} 条  " + " / ".join(
            f"{STATUS_BADGE.get(k, k)} {v}" for k, v in badge_counts.items()
        ))
        for e in its:
            badge = STATUS_BADGE.get(e.status, e.status)
            lines.append(f"  [{badge}] {e.topic}（{e.subtype}）：{e.content}")
            if show_evidence and e.evidence:
                ev = e.evidence[0]
                lines.append(f"        出处 {ev.ref}  ← {ev.quote[:110]}")
        lines.append("")

    kp = data["known_persons"]
    lines.append("—— 汇总 ——")
    lines.append(f"条目 {len(data['entries'])} 条；evidence 覆盖 {sum(1 for e in data['entries'] if e.evidence)}/{len(data['entries'])}")
    lines.append("known_persons 来源：" + "，".join(f"{k}={v}" for k, v in sorted(kp.items())))
    lines.append("现实人物（source=real）：" + "、".join(data["real_persons"]))
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--deskmate-dir", default=None)
    ap.add_argument("--category", default=None, help="中文类名（人/事/约/关/好）或英文（person/...）")
    ap.add_argument("--active-only", action="store_true")
    ap.add_argument("--status", default=None, choices=["candidate", "active", "retired"])
    ap.add_argument("--no-evidence", action="store_true", help="不展开出处行")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    base = Path(args.deskmate_dir).expanduser() if args.deskmate_dir else Path("~/.deskmate").expanduser()

    if args.check:
        passed, ok, bad = check(base)
        for line in ok:
            print(f"  ✓ {line}")
        for line in bad:
            print(f"  ✗ {line}")
        print(f"结果：{'通过' if passed else '未通过'}")
        return 0 if passed else 1

    cat = None
    if args.category:
        cat = args.category if args.category in CATEGORIES else LABEL_TO_CAT.get(args.category)
        if not cat:
            print(f"未知类别：{args.category}（可用：人/事/约/关/好 或 {', '.join(CATEGORY_ORDER)}）", file=sys.stderr)
            return 2
    status = "active" if args.active_only else args.status
    data = probe(base, status=status, category=cat)
    if args.json:
        print(json.dumps({
            "entries": [
                {
                    "id": e.id, "category": e.category, "topic": e.topic, "subtype": e.subtype,
                    "content": e.content, "status": e.status, "confidence": e.confidence,
                    "valid_from": e.valid_from, "valid_until": e.valid_until,
                    "evidence": [ev.to_dict() for ev in e.evidence],
                }
                for e in data["entries"]
            ],
            "known_persons_sources": data["known_persons"],
            "real_persons": data["real_persons"],
        }, ensure_ascii=False, indent=2))
    else:
        print(render(data, show_evidence=not args.no_evidence))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
