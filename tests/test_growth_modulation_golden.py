"""意志肌肉纯核心 golden：输入快照 → 确定输出（不碰盘、不碰环境）。"""

from __future__ import annotations

import pytest

from deskmate.growth import modulation as m


def test_skill_ranking_weights_by_proficiency():
    assert m.skill_ranking(10.0, 0.5) == pytest.approx(10.0)
    assert m.skill_ranking(10.0, 1.0) == pytest.approx(12.0)
    assert m.skill_ranking(10.0, 0.0) == pytest.approx(8.0)


def test_proactive_threshold_trust_only():
    th = m.WillThresholds()
    # 信任 0.5 → 无偏移
    assert m.proactive_threshold(0.5, 0.5, True, m.WillSignals(), th) == pytest.approx(0.5)
    # 信任 1.0 → 阈值 -0.08
    assert m.proactive_threshold(0.5, 1.0, True, m.WillSignals(), th) == pytest.approx(0.42)
    # 信任 0 → +0.08
    assert m.proactive_threshold(0.5, 0.0, True, m.WillSignals(), th) == pytest.approx(0.58)
    # 关掉 trust 调制 → 回到 base
    assert m.proactive_threshold(0.5, 1.0, False, m.WillSignals(), th) == pytest.approx(0.5)


def test_proactive_threshold_will_layer_is_not_short_circuited_by_trust_switch():
    th = m.WillThresholds(cognitive_threshold_delta_neg=0.05, cognitive_threshold_delta_pos=0.04)
    gap = m.WillSignals(available=True, open_gap_count=1)
    assert m.proactive_threshold(0.5, 1.0, False, gap, th) == pytest.approx(0.55)

    stances = m.WillSignals(available=True, stance_count=3)
    assert m.proactive_threshold(0.5, 1.0, False, stances, th) == pytest.approx(0.46)

    both = m.WillSignals(available=True, open_gap_count=2, stance_count=3)
    assert m.proactive_threshold(0.5, 1.0, False, both, th) == pytest.approx(0.51)


def test_proactive_threshold_clamps():
    th = m.WillThresholds(cognitive_threshold_delta_neg=5.0)
    gap = m.WillSignals(available=True, open_gap_count=1)
    assert m.proactive_threshold(0.5, 0.5, True, gap, th) == 1.0


def test_memory_budget_empathy_ratio():
    th = m.WillThresholds()
    assert m.memory_budget(1000, 0, m.WillSignals(), th) == 900
    assert m.memory_budget(1000, 50, m.WillSignals(), th) == 1100
    assert m.memory_budget(1000, 100, m.WillSignals(), th) == 1300


def test_memory_budget_value_signal_multiplies():
    th = m.WillThresholds(memory_budget_ratio=1.1)
    sig = m.WillSignals(available=True, has_value_signal=True)
    assert m.memory_budget(1000, 0, sig, th) == 990
    # 不可用时不乘
    assert m.memory_budget(1000, 0, m.WillSignals(has_value_signal=True), th) == 900


def test_proactive_frequency_vitality_curve():
    th = m.WillThresholds()
    assert m.proactive_frequency(100.0, 100, m.WillSignals(), th) == pytest.approx(85.0)
    assert m.proactive_frequency(100.0, 0, m.WillSignals(), th) == pytest.approx(160.0)
    assert m.proactive_frequency(100.0, 60, m.WillSignals(), th) == pytest.approx(115.0)


def test_proactive_frequency_stressed_emotion():
    th = m.WillThresholds(emotional_proactive_frequency_max=1.4)
    stressed = m.WillSignals(available=True, recent_emotion="压力大")
    assert m.proactive_frequency(100.0, 60, stressed, th) == pytest.approx(161.0)

    happy = m.WillSignals(available=True, recent_emotion="开心")
    assert m.proactive_frequency(100.0, 60, happy, th) == pytest.approx(115.0)

    # 不可用时不看情绪
    unavailable = m.WillSignals(available=False, recent_emotion="压力大")
    assert m.proactive_frequency(100.0, 60, unavailable, th) == pytest.approx(115.0)


def test_tone_prompt_threshold_and_facts():
    th = m.WillThresholds(tone_prompt_max_len=100)
    assert m.tone_prompt(9, "初识", m.WillSignals(), th) == ""
    assert m.tone_prompt(10, "初识", m.WillSignals(), th) == "关系状态：亲密度 10（初识）。"


def test_tone_prompt_stances():
    th = m.WillThresholds(tone_prompt_max_len=100)
    sig = m.WillSignals(available=True, stances=("喜欢短句", "讨厌客套", "第三句"))
    out = m.tone_prompt(50, "默契", sig, th)
    assert out == "关系状态：亲密度 50（默契）。 他表达过：喜欢短句；讨厌客套。"

    # 只有一条立场 → 不追加
    one = m.WillSignals(available=True, stances=("喜欢短句",))
    assert m.tone_prompt(50, "默契", one, th) == "关系状态：亲密度 50（默契）。"


def test_tone_prompt_truncates_snippet():
    th = m.WillThresholds(tone_prompt_max_len=3)
    sig = m.WillSignals(available=True, stances=("一二三四五", "六七八九十"))
    out = m.tone_prompt(50, "默契", sig, th)
    assert out == "关系状态：亲密度 50（默契）。 他表达过：一二三…。"


def test_engine_shell_matches_pure_core_without_will(tmp_path, monkeypatch):
    """IO 外壳（will 关闭/空画像）必须与纯核心逐值一致。"""
    monkeypatch.setenv("DESKMATE_DIR", str(tmp_path))
    from deskmate.growth.engine import GrowthEngine

    e = GrowthEngine(base_dir=str(tmp_path))
    e.state.trust = 0.8
    e.state.empathy = 40
    e.state.vitality = 30
    e.state.intimacy = 55
    e.state.bond_depth = 120

    th = m.WillThresholds()
    sig = m.WillSignals()
    assert e.modulate_proactive_threshold(0.5) == pytest.approx(
        m.proactive_threshold(0.5, 0.8, e.state.trust_controls_proactive, sig, th)
    )
    assert e.modulate_memory_budget(1000) == m.memory_budget(1000, 40, sig, th)
    assert e.modulate_proactive_frequency(100.0) == pytest.approx(
        m.proactive_frequency(100.0, 30, sig, th)
    )
    _, stage = e.bond_stage_from_depth(120)
    assert e.modulate_tone_prompt() == m.tone_prompt(55, stage, sig, th)
    assert e.modulate_skill_ranking(10.0, "不存在的技能") == pytest.approx(
        m.skill_ranking(10.0, 0.0)
    )  # 未知技能熟练度 0
