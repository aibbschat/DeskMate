"""人物模型（P1）。

载重几块：
- `skeleton`：常驻上下文里那一小段「关于这个人」的事实，带源指纹与脱敏名单。
- `model`：五类条目（人/事/约/关/好）的数据结构 + evidence 硬约束。
- `extract`：从 vault / loved_entries / memory_chunks / emotion_log / commitments 抽候选。
- `store`：候选落 profile_items（candidate）；现实人物标进 known_persons.source='real'。
"""

from .extract import ExtractionResult, extract_all
from .model import (
    CATEGORIES,
    CATEGORY_ORDER,
    LAYER,
    Entry,
    Evidence,
    row_to_entry,
)
from .skeleton import (
    Skeleton,
    load,
    skeleton_path,
    source_fingerprint,
    vault_life_dir,
)

__all__ = [
    "CATEGORIES",
    "CATEGORY_ORDER",
    "LAYER",
    "Entry",
    "Evidence",
    "ExtractionResult",
    "Skeleton",
    "extract_all",
    "load",
    "row_to_entry",
    "skeleton_path",
    "source_fingerprint",
    "vault_life_dir",
]
