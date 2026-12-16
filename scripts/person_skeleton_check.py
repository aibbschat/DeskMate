#!/usr/bin/env python3
"""人物骨架体检：能不能安全地每轮塞进 prompt。

    python scripts/person_skeleton_check.py            # 检查，有问题退出码 1
    python scripts/person_skeleton_check.py --stamp    # 复核后重算指纹（改了源/骨架才用）
    python scripts/person_skeleton_check.py --show     # 打印将要注入的那段

四查：源文件在不在、指纹对不对（过时）、脱敏名单有没有漏进正文、字数超没超。
只读，不调 LLM，不写真相源。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from deskmate.person import load, skeleton_path, source_fingerprint, vault_life_dir  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--deskmate-dir", default=None, help="默认 ~/.deskmate")
    ap.add_argument("--stamp", action="store_true", help="把当前源指纹写回骨架")
    ap.add_argument("--show", action="store_true", help="打印注入文本")
    ap.add_argument("--render", action="store_true", help="把注入文本写到 skeleton.rendered.txt（插件读这个）")
    args = ap.parse_args()

    sk = load(args.deskmate_dir)
    print(f"骨架文件：{sk.path}")
    if not sk.body.strip():
        print("✗ 读不到正文。先建 ~/.deskmate/person/skeleton.md")
        return 1

    print(f"策略：{sk.policy}（骨架常驻，姓名与细节走按需查询）")
    print(f"源文件：{len(sk.sources)} 个 → {', '.join(sk.sources)}")
    print(f"字数：{len(sk.body)} / {sk.max_chars}")
    print(f"脱敏名单：{'、'.join(sk.redact)}")

    if args.stamp:
        path = skeleton_path(args.deskmate_dir)
        text = path.read_text(encoding="utf-8")
        actual = source_fingerprint(vault_life_dir(args.deskmate_dir), sk.sources)
        # 只替换 fingerprint 那一行，其余原样保留。
        lines = []
        for line in text.splitlines():
            lines.append(f"fingerprint: {actual}" if line.startswith("fingerprint:") else line)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"✓ 指纹已更新为 {actual}")
        sk = load(args.deskmate_dir)

    warn = sk.warnings()
    if warn:
        for w in warn:
            print(f"✗ {w}")
    else:
        print("✓ 源一致、无泄漏、未超长")

    if args.render:
        path = skeleton_path(args.deskmate_dir)
        out = path.with_suffix(".rendered.txt")
        tmp = out.with_suffix(".tmp")
        tmp.write_text(sk.render() + "\n", encoding="utf-8")
        tmp.replace(out)
        # 脱敏名单同步成机器可读小文件：插件只读它来过滤人物模型摘要，
        # 不在 JS 里重写脱敏规则（单一源仍是 skeleton.md 的 redact 段）。
        import json as _json

        redact_out = path.with_name("redact.json")
        redact_tmp = redact_out.with_suffix(".tmp")
        redact_tmp.write_text(_json.dumps(sk.redact, ensure_ascii=False), encoding="utf-8")
        redact_tmp.replace(redact_out)
        print(f"✓ 已渲染 → {out}（{len(sk.render())} 字）；脱敏名单 {len(sk.redact)} 个 → {redact_out.name}")

    if args.show:
        print("\n" + "─" * 60)
        print(sk.render())
        print("─" * 60)

    return 0 if not warn else 1


if __name__ == "__main__":
    sys.exit(main())
