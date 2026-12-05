"""意志肌肉的纯核心：给定状态快照 + will 信号快照 → 确定输出。

为什么要单独一层：``GrowthEngine`` 的 ``modulate_*`` 原来把「读盘 / fail-open /
kill switch」和「一个确定公式」揉在一起，公式无法单测，改系数只能靠集成测试碰运气。
这里只放**纯函数**（无 IO、无全局状态、无 import 副作用），IO 外壳留在 engine。

不变量：对这些函数的输入→输出必须与拆分前的 engine 行为逐位一致；
golden case 见 ``tests/test_growth_modulation_golden.py``。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

# ---------------------------------------------------------------------------
# 系数（与 engine 共享同一份定义；engine 从这里 import 以保持单一源）
# ---------------------------------------------------------------------------

MATCH_PROFICIENCY_WEIGHT = 0.4  # (proficiency - 0.5) * WEIGHT → [-0.2, +0.2]
EMPATHY_BUDGET_MIN = 0.9
EMPATHY_BUDGET_MAX = 1.3
TRUST_THRESHOLD_SPAN = 0.08


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


# ---------------------------------------------------------------------------
# 快照
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WillSignals:
    """will digest 的纯数据快照（由 IO 外壳填充；默认=不可用）。"""

    available: bool = False
    open_gap_count: int = 0
    stance_count: int = 0
    has_value_signal: bool = False
    recent_emotion: str = ""
    stances: Sequence[str] = field(default_factory=tuple)


@dataclass(frozen=True)
class WillThresholds:
    """will_settings.thresholds 的纯数据快照。"""

    cognitive_threshold_delta_neg: float = 0.0
    cognitive_threshold_delta_pos: float = 0.0
    memory_budget_ratio: float = 1.0
    emotional_proactive_frequency_max: float = 1.0
    tone_prompt_max_len: int = 0


STRESSED_EMOTIONS = ("压力大", "低落", "忙碌")


# ---------------------------------------------------------------------------
# 五个纯函数（与 engine 原公式一一对应）
# ---------------------------------------------------------------------------


def skill_ranking(match_score: float, proficiency: float) -> float:
    """熟练度对匹配分加权（±20%）。"""
    return match_score * (1.0 + (proficiency - 0.5) * MATCH_PROFICIENCY_WEIGHT)


def proactive_threshold(
    base_threshold: float,
    trust: float,
    trust_controls: bool,
    signals: WillSignals,
    thresholds: WillThresholds,
) -> float:
    """proactive 置信度阈值：信任感 + 认知把握度。

    只关 trust 那一项时不能短路意志层（2026-09-22 修过的语义）。
    """
    offset = (trust - 0.5) * (2 * TRUST_THRESHOLD_SPAN) if trust_controls else 0.0
    result = base_threshold - offset
    if signals.available:
        if signals.open_gap_count > 0:
            result += thresholds.cognitive_threshold_delta_neg
        if signals.stance_count >= 3:
            result -= thresholds.cognitive_threshold_delta_pos
    return clamp(result, 0.0, 1.0)


def memory_budget(
    base_budget: int,
    empathy: float,
    signals: WillSignals,
    thresholds: WillThresholds,
) -> int:
    """记忆注入预算：默契度 0-100 → 倍率 [0.9, 1.3]；有价值观信号再 ×ratio。"""
    ratio = EMPATHY_BUDGET_MIN + (empathy / 100.0) * (EMPATHY_BUDGET_MAX - EMPATHY_BUDGET_MIN)
    result = int(base_budget * ratio)
    if signals.available and signals.has_value_signal:
        result = int(result * thresholds.memory_budget_ratio)
    return result


def proactive_frequency(
    base_interval_sec: float,
    vitality: float,
    signals: WillSignals,
    thresholds: WillThresholds,
) -> float:
    """proactive 心跳间隔：活力低 → 拉长；今日压力/低落/忙碌 → 再拉长。"""
    ratio = 1.6 - (vitality / 100.0) * 0.75
    result = base_interval_sec * ratio
    if signals.available and signals.recent_emotion in STRESSED_EMOTIONS:
        result *= thresholds.emotional_proactive_frequency_max
    return result


def tone_prompt(
    intimacy: float,
    stage_name: str,
    signals: WillSignals,
    thresholds: WillThresholds,
) -> str:
    """关系真实状态（只给事实，不给表达方式）。亲密度 < 10 → 空串。"""
    if intimacy < 10:
        return ""
    base = f"关系状态：亲密度 {int(intimacy)}（{stage_name}）。"
    if signals.available and len(signals.stances) >= 2:
        snippet = "；".join(signals.stances[:2])
        max_len = int(thresholds.tone_prompt_max_len)
        if max_len and len(snippet) > max_len:
            snippet = snippet[:max_len] + "…"
        if snippet:
            base = base + f" 他表达过：{snippet}。"
    return base
