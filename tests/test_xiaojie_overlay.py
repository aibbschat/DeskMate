"""P2 人格收口：overlay 单一源与 --check 闸门。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import gen_xiaojie_dsh_overlay as gen  # noqa: E402
from deskmate.persona import XIAOJU_SYSTEM  # noqa: E402


def _overlay(session: str = "ses_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"):
    return gen.build_overlay(
        "opencode-go",
        "minimax-m3.1-flash",
        "https://opencode.ai/inference/go/openai/v1",
        {"User-Agent": "xiaoju/1.0", "x-opencode-session": session},
        gen.resolve_persona(),
    )


def test_persona_comes_from_persona_py_only():
    assert gen.resolve_persona() == XIAOJU_SYSTEM.strip()
    text = gen.render_overlay_text(_overlay())
    assert "你是小桔" in text
    assert "personaSuffix" in text  # 直接启动时压住宿主「二蛋」的声明


def test_check_overlay_missing_file_fails(tmp_path):
    ok, msg = gen.check_overlay(tmp_path / "nope.yml", "expected")
    assert not ok
    assert "不存在" in msg


def test_check_overlay_detects_persona_drift(tmp_path):
    good = gen.render_overlay_text(_overlay())
    f = tmp_path / "generated.yml"
    f.write_text(good.replace("你是小桔", "你是二蛋"), encoding="utf-8")
    ok, msg = gen.check_overlay(f, good)
    assert not ok
    assert "不一致" in msg and "你是小桔" in msg


def test_reuse_session_header_keeps_rerun_text_stable():
    old_overlay = _overlay("ses_11111111111111111111111111111111")
    old_text = gen.render_overlay_text(old_overlay)
    new_overlay = _overlay("ses_22222222222222222222222222222222")
    stabilized = gen.reuse_session_header(new_overlay, old_text)
    assert gen.render_overlay_text(stabilized) == old_text


def test_check_overlay_passes_on_stable_rerun(tmp_path):
    old_text = gen.render_overlay_text(_overlay("ses_11111111111111111111111111111111"))
    f = tmp_path / "generated.yml"
    f.write_text(old_text, encoding="utf-8")
    new_overlay = _overlay("ses_99999999999999999999999999999999")
    stabilized = gen.reuse_session_header(new_overlay, old_text)
    ok, msg = gen.check_overlay(f, gen.render_overlay_text(stabilized))
    assert ok, msg
