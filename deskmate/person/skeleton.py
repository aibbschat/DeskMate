"""人物骨架：常驻上下文里那一小段「关于萧盛这个人」的事实。

为什么单独一块：`vault/life/` 有 7 个文件、18 个块，全塞进每轮提示既贵也没必要；
不问全量、只问骨架又答不出「我家老大读几年级」。策略 B 是折中：

- **骨架常驻**（本模块）：结构、角色、人生主干、信念。不含姓名与敏感细节。
- **细节按需**（`memory_search` / `vault_read`）：姓名、疾病、遗憾的具体表述。

三条纪律，代码里写死：

1. **骨架是摘要，不是知识源**。它每条都能追到 `sources` 里的文件；
   `fingerprint` 对不上就说明源变了、骨架可能过时，`load()` 会带出警告。
2. **redact 名单不得出现在正文**。写入端和检查端都验，不让隐私漏进每轮 prompt。
3. **不改真相源**。本模块只读 `vault/life/`，从不写。

零宿主依赖：只要 Python 标准库。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_DIR = "~/.deskmate/person"
SKELETON_NAME = "skeleton.md"
DEFAULT_MAX_CHARS = 1200
# 下限比上限重要：一个只剩两行字的骨架不是「精简」，是悄悄失忆——
# 模型会以为自己知道这个人，实际每轮都在编。宁可报警。
DEFAULT_MIN_CHARS = 300


@dataclass
class Skeleton:
    body: str
    policy: str = "B"
    sources: list[str] = field(default_factory=list)
    redact: list[str] = field(default_factory=list)
    fingerprint: str = ""
    actual_fingerprint: str = ""
    max_chars: int = DEFAULT_MAX_CHARS
    min_chars: int = DEFAULT_MIN_CHARS
    path: Path | None = None
    problems: list[str] = field(default_factory=list)

    @property
    def stale(self) -> bool:
        return bool(self.fingerprint) and bool(self.actual_fingerprint) and self.fingerprint != self.actual_fingerprint

    @property
    def leaks(self) -> list[str]:
        return [n for n in self.redact if n and n in self.body]

    @property
    def ok(self) -> bool:
        return not self.problems and not self.stale and not self.leaks

    def warnings(self) -> list[str]:
        out = list(self.problems)
        if self.stale:
            out.append("骨架与 vault/life 源文件不一致（可能已过时，需复核后重算 fingerprint）")
        if self.leaks:
            out.append(f"正文里出现了不该常驻的名字：{'、'.join(self.leaks)}")
        if len(self.body) > self.max_chars:
            out.append(f"骨架 {len(self.body)} 字，超过上限 {self.max_chars}")
        if self.body.strip() and len(self.body.strip()) < self.min_chars:
            out.append(f"骨架太短：只有 {len(self.body.strip())} 字，低于下限 {self.min_chars}——像是被截断了")
        return out

    def render(self) -> str:
        """给 prompt 用的一段。有问题时也返回正文，但把警告一起带上——沉默比过时更危险。"""
        if not self.body.strip():
            return ""
        warn = self.warnings()
        head = "## 关于萧盛（你一直记得的，不用查）\n"
        tail = (
            "\n（姓名与更细的往事需要时用 memory_search / vault_read 查，不要翻文件系统猜；"
            "这两样只读，除非萧盛明确让你写，否则不要动 vault。）"
        )
        if warn:
            head += "\n> 注意：" + "；".join(warn) + "\n"
        return f"{head}\n{self.body.strip()}\n{tail}"


def deskmate_root(base_dir: str | Path | None = None) -> Path:
    """`base_dir` 一律指 `.deskmate` 根。传 `person` 目录也认（手误容忍）。

    默认值唯一一处，`skeleton_path` 与 `vault_life_dir` 都从这里出发，
    避免「骨架找得到、源找不到」这种一半对的错。
    """
    root = Path(base_dir).expanduser() if base_dir else Path(DEFAULT_DIR).expanduser().parent
    if root.name == "person":
        root = root.parent
    return root


def skeleton_path(base_dir: str | Path | None = None) -> Path:
    return deskmate_root(base_dir) / "person" / SKELETON_NAME


def vault_life_dir(base_dir: str | Path | None = None) -> Path:
    """骨架的源目录：`<root>/vault/life`。"""
    return deskmate_root(base_dir) / "vault" / "life"


def _split_front_matter(text: str) -> tuple[dict, str]:
    """只解析本文件用到的几种写法：`key: value`、`key:` 后跟 `- item`、`#` 注释。

    不引 PyYAML：这是我们自己写的文件，形状固定，多一个依赖不值得。
    """
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    head, body = text[3:end], text[end + 4 :]
    data: dict = {}
    current: str | None = None
    for raw in head.splitlines():
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith(("  - ", "- ")):
            if current:
                data.setdefault(current, []).append(line.split("- ", 1)[1].strip())
            continue
        if ":" in line:
            key, val = line.split(":", 1)
            key, val = key.strip(), val.strip()
            if not val:
                current = key
                data[key] = []
            else:
                current = None
                data[key] = val
    return data, body


def source_fingerprint(base_dir: str | Path, sources: list[str]) -> str:
    """源目录（vault/life）里被引用的那些文件的联合摘要。缺文件也算差异，不静默跳过。"""
    root = Path(base_dir).expanduser()
    h = hashlib.sha256()
    for name in sources:
        p = root / name
        h.update(name.encode("utf-8"))
        try:
            h.update(p.read_bytes())
        except OSError:
            h.update(b"<missing>")
    return h.hexdigest()[:16]


def load(base_dir: str | Path | None = None) -> Skeleton:
    """读骨架。缺文件不是异常——返回空骨架，调用方当作「没有」处理（fail-open）。"""
    path = skeleton_path(base_dir)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return Skeleton(body="", path=path, problems=[f"找不到 {path}"])

    meta, body = _split_front_matter(text)
    sources = meta.get("sources") or []
    redact = meta.get("redact") or []
    try:
        max_chars = int(meta.get("max_chars") or DEFAULT_MAX_CHARS)
    except (TypeError, ValueError):
        max_chars = DEFAULT_MAX_CHARS
    try:
        min_chars = int(meta.get("min_chars") or DEFAULT_MIN_CHARS)
    except (TypeError, ValueError):
        min_chars = DEFAULT_MIN_CHARS

    vault_life = vault_life_dir(path.parent.parent)
    return Skeleton(
        body=body,
        policy=str(meta.get("policy") or "B"),
        sources=list(sources),
        redact=list(redact),
        fingerprint=str(meta.get("fingerprint") or ""),
        actual_fingerprint=source_fingerprint(vault_life, list(sources)) if sources else "",
        max_chars=max_chars,
        min_chars=min_chars,
        path=path,
    )
