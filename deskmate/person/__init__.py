"""人物模型（P1）。

`skeleton`：常驻上下文里那一小段「关于这个人」的事实，带源指纹与脱敏名单。
载体无关：只读 `vault/life/`，不依赖 DSH 或 coworker。
"""

from .skeleton import (
    Skeleton,
    load,
    skeleton_path,
    source_fingerprint,
    vault_life_dir,
)

__all__ = [
    "Skeleton",
    "load",
    "skeleton_path",
    "source_fingerprint",
    "vault_life_dir",
]
