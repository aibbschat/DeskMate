#!/usr/bin/env python3
"""人物模型抽取（P1）：从 vault/life、loved_entries、memory_chunks、emotion_log、commitments 抽五类候选。

用法：
    python scripts/person_model_extract.py                  # 干跑：只打印统计，不写库
    python scripts/person_model_extract.py --write          # 落 profile_items（status='candidate'）
                                                            # + known_persons 标 source='real'
    python scripts/person_model_extract.py --write --sample 20
                                                            # 另写 20 条人工校准样本
    python scripts/person_model_extract.py --approve ID...  # 校准为对：candidate → active
    python scripts/person_model_extract.py --drop ID...     # 判错：candidate → retired

只读源文件；--write 只动 layer='person_model' 且 id 以 pm_ 开头的行，不碰已有画像。
"""

from __future__ import annotations

import argparse
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from deskmate.person.extract import extract_all  # noqa: E402
from deskmate.person.model import CATEGORIES  # noqa: E402
from deskmate.person.store import (  # noqa: E402
    known_person_sources,
    mark_real_persons,
    set_status,
    stage_entries,
)


def _default_base() -> Path:
    return Path("~/.deskmate").expanduser()


def write_sample(entries, out_path: Path, n: int, seed: int) -> Path:
    rng = random.Random(seed)
    picked = rng.sample(list(entries), min(n, len(entries)))
    lines = [
        f"# 人物模型校准样本（随机 {len(picked)} 条，seed={seed}）",
        "",
        "逐条判对 / 错。错的告诉我 id，我把它们标 retired（不进 active，不会被当成已知）。",
        "",
    ]
    for i, e in enumerate(picked, 1):
        ev = e.evidence[0]
        lines.append(f"{i}. `{e.id}`  [{CATEGORIES[e.category]}/{e.subtype}] {e.topic}")
        lines.append(f"   - 内容：{e.content}")
        lines.append(f"   - 出处：{ev.src} {ev.ref}")
        lines.append(f"   - 原文：{ev.quote[:220]}")
        lines.append("")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--deskmate-dir", default=None)
    ap.add_argument("--commitments", default=None)
    ap.add_argument("--write", action="store_true", help="写入 profile_items(candidate) 与 known_persons real 标记")
    ap.add_argument("--sample", type=int, default=0, help="另存 N 条随机校准样本")
    ap.add_argument("--seed", type=int, default=20261216)
    ap.add_argument("--sample-out", default=None)
    ap.add_argument("--approve", nargs="+", metavar="ID", default=[])
    ap.add_argument("--drop", nargs="+", metavar="ID", default=[])
    args = ap.parse_args()

    base = Path(args.deskmate_dir).expanduser() if args.deskmate_dir else _default_base()
    db = base / "deskmate.db"

    if args.approve or args.drop:
        n_a = set_status(db, args.approve, "active") if args.approve else 0
        n_d = set_status(db, args.drop, "retired") if args.drop else 0
        print(f"已校准：active +{n_a}，retired +{n_d}")
        return 0

    res = extract_all(deskmate_dir=base, commitments_path=args.commitments)
    counts = Counter(e.category for e in res.entries)
    print(f"抽取 {len(res.entries)} 条：")
    for cat, label in CATEGORIES.items():
        print(f"  {label} {cat:10s} {counts.get(cat, 0):3d}")
    print(f"现实人物 {len(res.real_person_names)} 个：{'、'.join(res.real_person_names)}")
    print(f"证据覆盖：{sum(1 for e in res.entries if e.evidence)}/{len(res.entries)}")

    if args.sample:
        out = Path(args.sample_out).expanduser() if args.sample_out else base / "person" / "review-20.md"
        p = write_sample(res.entries, out, args.sample, args.seed)
        print(f"校准样本：{p}（{args.sample} 条）")

    if not args.write:
        if not args.sample:
            print("（干跑，未写库；加 --write 落 profile_items）")
        return 0

    st = stage_entries(db, res.entries)
    mk = mark_real_persons(db, res.real_person_names)
    print(
        f"落库：profile_items 新增 {st['inserted']}、刷新 {st['updated']}"
        f"（保留人工裁定 {st['kept_decision']}）；"
        f"known_persons real 新增 {mk['inserted']}、改标 {mk['updated']}"
    )
    print(f"known_persons 来源分布：{known_person_sources(db)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
