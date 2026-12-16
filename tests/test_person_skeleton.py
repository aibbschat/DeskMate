"""人物骨架（P1 策略 B）：常驻的那段「关于这个人」，以及它的三条纪律。

测的是行为，不是措辞：
- 骨架缺文件 = 没有，不抛、不编；
- 源文件变了 = 过时，必须自己说出来；
- 脱敏名单漏进正文 = 失败（隐私不能每轮出网）。
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from deskmate.person import load, skeleton_path, source_fingerprint, vault_life_dir


def _write_tree(
    tmp_path: Path,
    *,
    body: str,
    redact=("张三",),
    sources=("03-重要他人.md",),
    min_chars: int = 1,
    max_chars: int = 1200,
) -> Path:
    """造一个最小 .deskmate：vault/life 源 + person/skeleton.md。

    阈值由调用方给定：每条测试只想验一件事，不该被别条的下限判据牵连。
    """
    deskmate = tmp_path / ".deskmate"
    life = deskmate / "vault" / "life"
    life.mkdir(parents=True)
    for name in sources:
        (life / name).write_text(f"# {name}\n原始内容\n", encoding="utf-8")

    person = deskmate / "person"
    person.mkdir(parents=True)
    fp = source_fingerprint(life, list(sources))
    red = "\n".join(f"  - {n}" for n in redact)
    src = "\n".join(f"  - {n}" for n in sources)
    (person / "skeleton.md").write_text(
        f"---\npolicy: B\nsources:\n{src}\nredact:\n{red}\nfingerprint: {fp}\n"
        f"max_chars: {max_chars}\nmin_chars: {min_chars}\n---\n\n{body}\n",
        encoding="utf-8",
    )
    return deskmate


def test_missing_file_is_empty_not_error(tmp_path):
    sk = load(tmp_path)
    assert sk.body == ""
    assert sk.problems  # 说得出哪里缺
    assert sk.render() == ""


def test_clean_skeleton_renders_with_readonly_hint(tmp_path):
    d = _write_tree(tmp_path, body="他有三个孩子，都在上学。")
    sk = load(d)
    assert sk.ok
    text = sk.render()
    assert "关于萧盛" in text
    assert "三个孩子" in text
    # 必须告诉模型「细节去哪查、且只读」——否则她会去 grep 文件系统
    assert "memory_search" in text
    assert "vault_read" in text
    assert "只读" in text


def test_redacted_name_in_body_fails(tmp_path):
    d = _write_tree(tmp_path, body="他爱人叫张三，在张家界。")
    sk = load(d)
    assert sk.leaks == ["张三"]
    assert not sk.ok
    assert "张三" in sk.render()  # 正文照给，但警告一起带上


def test_source_change_marks_stale(tmp_path):
    d = _write_tree(tmp_path, body="他有三个孩子。")
    assert load(d).ok
    (d / "vault" / "life" / "03-重要他人.md").write_text("# 改过了\n", encoding="utf-8")
    sk = load(d)
    assert sk.stale
    assert any("过时" in w for w in sk.warnings())
    assert "注意" in sk.render()


def test_over_length_is_reported(tmp_path):
    d = _write_tree(tmp_path, body="长" * 2000)
    sk = load(d)
    assert any("超过上限" in w for w in sk.warnings())


def test_sparse_body_is_reported(tmp_path):
    # 默认下限只在真实文件里生效；这里显式给 300，模拟「被截断的骨架」。
    d = _write_tree(tmp_path, body="只有一句话。", min_chars=300)
    sk = load(d)
    assert any("太短" in w for w in sk.warnings())
    assert any("像是被截断" in w for w in sk.warnings())


def test_vault_life_dir_defaults_to_deskmate_root():
    p = vault_life_dir()
    assert p.name == "life"
    assert p.parent.name == "vault"


def test_skeleton_path_under_person_dir(tmp_path):
    assert skeleton_path(tmp_path).name == "skeleton.md"
    assert skeleton_path(tmp_path).parent.name == "person"
