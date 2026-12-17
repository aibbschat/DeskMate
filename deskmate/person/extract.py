"""人物模型抽取：从已整理的生活层、日记、记忆块、承诺文件里抽出五类候选。

抽取纪律（为什么这么写）：

1. **每条都带 evidence，且 evidence 是源里的原话 / 原始行**。内容可以是我们括成
   一句话，出处必须能对回原文件行号或 DB 主键；源里找不到这一行，条目就不产生。
2. **只用确定性规则，不调 LLM**。抽取结果可复跑、可单测；少量错杀好过悄悄编造。
3. **person 类只收现实里的人**。书里的角色不进这一类（reality='real' 是硬约束，
   见 model.Entry.__post_init__）；现实/虚构的分区另写 known_persons.source='real'。
4. **不改真相源**：只读 vault / DB / commitments.json；候选的落库由 store.py 做。

五类来源：
    person        vault/life（03 重要他人、00 总览、01 早年）
    event         vault/life（02 当前主线、07 作品年表）+ loved_entries + commitments
    promise       commitments.json + vault/life（06 未竟）+ loved_entries + USER.md + vault 约定
    relation      vault/life（06 遗憾、04 决策）+ loved_entries（亲子/夫妻/小桔）+ emotion_log
    preference    vault/life（05 信念与底线、03 交友观/取名、02 志业）+ loved_entries + USER.md
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from .model import Entry, Evidence

DATE_RE = re.compile(r"(20\d{2}-\d{2}-\d{2})")

# 没有名字、只有身份称呼的现实人物：它们仍是 reality='real'，但不写进 known_persons
# （人名注册表只收「名字」，不把「妈妈」「爸爸」当专名收）。
GENERIC_PERSON_TOPICS = frozenset({"妈妈", "爸爸", "奶奶", "母亲", "父亲", "祖母"})


@dataclass
class VaultBullet:
    path: str
    line: int
    section: str
    text: str


@dataclass
class ExtractionResult:
    entries: list[Entry] = field(default_factory=list)

    @property
    def real_person_names(self) -> list[str]:
        names: set[str] = set()
        for e in self.entries:
            if e.category != "person" or e.reality != "real":
                continue
            topic = re.sub(r"（.*?）|\(.*?\)", "", e.topic).strip()
            if topic and topic not in GENERIC_PERSON_TOPICS:
                names.add(topic)
            for al in re.findall(r"（([^）]+)）", e.topic):
                if al and al not in GENERIC_PERSON_TOPICS:
                    names.add(al)
        return sorted(names)


def _clean(text: str) -> str:
    text = text.replace("**", "").replace("`", "")
    return re.sub(r"\s+", " ", text).strip()


def _snippet(content: str, anchor: str, width: int = 180) -> str:
    """从 chunk 正文里截取含 anchor 的一段（原样子串，方便对照）。"""
    i = content.find(anchor)
    if i < 0:
        return _clean(content)[:width]
    lo = max(0, i - width // 3)
    hi = min(len(content), i + len(anchor) + width)
    return content[lo:hi].strip()


def _date_in(text: str, default: str = "") -> str:
    m = DATE_RE.search(text)
    return m.group(1) if m else default


def _ev_vault(b: VaultBullet, date: str = "") -> Evidence:
    return Evidence(src="vault_life", ref=f"{b.path}:{b.line}", quote=b.text, date=date)


def parse_vault_life(deskmate_dir: Path) -> list[VaultBullet]:
    """解析 vault/life/*.md 的二级小节里的 `- ` 条目（跳过 front-matter）。"""
    life = Path(deskmate_dir) / "vault" / "life"
    out: list[VaultBullet] = []
    if not life.is_dir():
        return out
    for p in sorted(life.glob("*.md")):
        # 跳过备份（*.md 不会有，但保守）
        lines = p.read_text(encoding="utf-8").splitlines()
        in_fm = False
        seen_fm = False
        section = ""
        for i, raw in enumerate(lines, 1):
            stripped = raw.strip()
            if i == 1 and stripped == "---":
                in_fm, seen_fm = True, False
                continue
            if in_fm:
                if stripped == "---":
                    in_fm = False
                    seen_fm = True
                continue
            if stripped.startswith("## "):
                section = stripped[3:].strip()
                continue
            if stripped.startswith("- "):
                out.append(
                    VaultBullet(
                        path=f"vault/life/{p.name}",
                        line=i,
                        section=section,
                        text=_clean(stripped[2:]),
                    )
                )
            elif stripped.startswith("|"):
                # 表格行也收（07 作品年表用）：保留原始竖线结构供行解析。
                out.append(
                    VaultBullet(
                        path=f"vault/life/{p.name}",
                        line=i,
                        section=section,
                        text=stripped,
                    )
                )
    return out


def _find(bullets: list[VaultBullet], file_suffix: str, anchor: str) -> VaultBullet | None:
    for b in bullets:
        if b.path.endswith(file_suffix) and anchor in b.text:
            return b
    return None


# ---------------------------------------------------------------------------
# vault/life
# ---------------------------------------------------------------------------


def extract_from_vault(bullets: list[VaultBullet], *, completed_books: set[str] | None = None) -> list[Entry]:
    entries: list[Entry] = []

    def add(cat, topic, content, evs, **kw) -> Entry:
        e = Entry(category=cat, topic=topic, content=content, evidence=evs, **kw)
        entries.append(e)
        return e

    # ---- 人 ----
    b = _find(bullets, "03-重要他人.md", "老婆")
    if b:
        add(
            "person",
            "张丽莹",
            "张丽莹，妻子，湖南张家界人；两人在北京工作时结识，后来回家结婚；因她工作原因曾带孩子在张家界生活。",
            [_ev_vault(b)],
            subtype="妻子",
            reality="real",
            confidence=0.9,
        )
    b = _find(bullets, "03-重要他人.md", "大儿子")
    if b:
        add(
            "person",
            "尹逍",
            "尹逍，大儿子；三四岁时随母亲在张家界，是萧盛离开宁波去张家界的直接动因之一。",
            [_ev_vault(b)],
            subtype="长子",
            reality="real",
            confidence=0.9,
        )
    b = _find(bullets, "03-重要他人.md", "小儿子")
    if b:
        add(
            "person",
            "尹遥",
            "尹遥，小儿子。",
            [_ev_vault(b)],
            subtype="次子",
            reality="real",
            confidence=0.9,
        )
    b = _find(bullets, "03-重要他人.md", "妈妈")
    if b:
        add(
            "person",
            "妈妈",
            "妈妈，已因癌症去世；去世前萧盛留在宁波照顾她，仍觉得作为儿子陪伴不够，是心里过不去的一道坎。",
            [_ev_vault(b)],
            subtype="母亲（已故）",
            reality="real",
            confidence=0.9,
        )
    b = _find(bullets, "03-重要他人.md", "贵人（韩放）")
    if b:
        add(
            "person",
            "韩放",
            "韩放，写作路上的贵人：九一文学网认识的网友，做出版时把萧盛叫去北京进入出版圈，他一直记得这个名字。",
            [_ev_vault(b)],
            subtype="贵人",
            reality="real",
            confidence=0.9,
        )
    b = _find(bullets, "03-重要他人.md", "敬重的前辈作家")
    if b:
        for name in ("金庸", "梁羽生", "古龙"):
            if name in b.text:
                add(
                    "person",
                    name,
                    f"{name}，萧盛敬重的武侠小说前辈作家，对他影响很大。",
                    [_ev_vault(b)],
                    subtype="敬重的前辈作家",
                    reality="real",
                    confidence=0.85,
                )

    # 萧盛本人（身份段三条合一条）
    b_name = _find(bullets, "00-人生总览.md", "本名尹宣韩，笔名萧盛")
    b_origin = _find(bullets, "00-人生总览.md", "1977 年出生")
    b_job = _find(bullets, "00-人生总览.md", "中国写手之家网站创始人")
    if b_name:
        evs = [_ev_vault(x) for x in (b_name, b_origin, b_job) if x]
        add(
            "person",
            "萧盛（尹宣韩）",
            "萧盛，本名尹宣韩，1977 年生于浙江宁波，职业历史作家、中国写手之家网站创始人。",
            evs,
            subtype="本人",
            reality="real",
            confidence=0.95,
        )

    b = _find(bullets, "01-早年经历.md", "文学启蒙是我的奶奶")
    if b:
        add(
            "person",
            "奶奶",
            "奶奶（祖母）：虽不识字却一肚子民间故事，是萧盛的文学启蒙。",
            [_ev_vault(b)],
            subtype="文学启蒙",
            reality="real",
            confidence=0.85,
        )
    b = _find(bullets, "01-早年经历.md", "听爸爸讲")
    if b:
        add(
            "person",
            "爸爸",
            "爸爸（父亲）：萧盛稍大上小学时，听他讲《西游记》的故事，是文学启蒙之一。",
            [_ev_vault(b)],
            subtype="父亲",
            reality="real",
            confidence=0.85,
        )

    # ---- 事：当前主线 ----
    for anchor, topic, subtype, content in (
        (
            "职业历史作家，主攻历史小说",
            "职业主线",
            "当前事业",
            "当前主线：职业历史作家，主攻历史小说及相关图书（自《大秦宣太后：芈氏传奇》起）。",
        ),
        (
            "中国写手之家网站创始人",
            "中国写手之家",
            "网站",
            "中国写手之家网站创始人（发布约稿信息为主）；因纸媒没落，计划 2026 年关闭。",
        ),
        (
            "2024 年创办",
            "写作营",
            "平台",
            "2024 年创办「写作营」网站并开通公众号，以写作教学为主，想把热爱写作的人聚在一起。",
        ),
        (
            "三本小说的 AI 剧制作",
            "AI剧",
            "项目",
            "2026 年正在推进：三本小说的 AI 剧制作。",
        ),
    ):
        b = _find(bullets, "02-职业与事业.md", anchor)
        if b:
            add("event", topic, content, [_ev_vault(b)], subtype=subtype, confidence=0.85)

    # ---- 偏好 / 底线 ----
    vault_prefs = [
        ("02-职业与事业.md", "写作是志业，不是职业", "写作", "志业", "写作是志业，不是职业：宁弃名利场中物，甘为文学坛边草。"),
        ("03-重要他人.md", "两个儿子的名字", "孩子命名", "家庭偏好", "给两个儿子取名「逍」「遥」，希望他们将来能逍遥人间、自由自在。"),
        ("05-信念与底线.md", "历史小说创作的冲突取舍", "创作取舍", "写作风格", "历史小说创作的冲突取舍排序：表达的观点 > 故事好看 > 史料真实。"),
        ("05-信念与底线.md", "创作观念总纲", "创作总纲", "写作风格", "创作总纲：大事不虚，小事不拘。"),
        ("05-信念与底线.md", "座右铭：宁弃名利场中物", "座右铭", "信念", "座右铭：宁弃名利场中物，甘为文学坛边草——写作是志业，精神自主高于名利。"),
        ("05-信念与底线.md", "绝不为了爽感迎合", "读者", "底线", "绝不为了爽感去迎合读者。"),
        ("05-信念与底线.md", "结局不讨好", "结局", "写作风格", "小说结局不讨好：写得很现实、很残酷。"),
        ("05-信念与底线.md", "人得为自己的所作所为付出代价", "代价", "底线", "人得为自己的所作所为付出代价：中间的情节可以爽，最终必须现实、残酷、买单。"),
        ("05-信念与底线.md", "不写无代价的", "小人物", "底线", "不写无代价的「小人物撬动时代」：小人物可以搅动时代风云，但一定会付出代价。"),
        ("05-信念与底线.md", "写作的人抄袭别人的作品", "抄袭", "底线", "无法容忍抄袭：厌恶写作的人抄袭别人的作品，也不能容忍自己的作品被抄袭。"),
    ]
    for fs, anchor, topic, subtype, content in vault_prefs:
        b = _find(bullets, fs, anchor)
        if b:
            add("preference", topic, content, [_ev_vault(b)], subtype=subtype, confidence=0.85)
    b = _find(bullets, "05-信念与底线.md", "**虚伪**") or _find(bullets, "05-信念与底线.md", "虚伪")
    if b and b.text.strip("*") == "虚伪":
        add("preference", "厌恶", "厌恶虚伪。", [_ev_vault(b)], subtype="底线", confidence=0.85)

    # ---- 关系 ----
    b = _find(bullets, "06-遗憾与未竟.md", "妈妈的陪伴不够")
    if b:
        add(
            "relation",
            "母亲",
            "对母亲：妈妈因癌症去世时，他觉得自己在身边的陪伴不够，是心里过不去的一道坎。",
            [_ev_vault(b)],
            subtype="遗憾",
            confidence=0.85,
        )
    b = _find(bullets, "04-关键转折.md", "家庭在他的重大决策里权重极高")
    if b:
        add(
            "relation",
            "家庭",
            "家庭在重大决策里权重极高：想儿子可以是离开宁波出走的理由。",
            [_ev_vault(b)],
            subtype="决策权重",
            confidence=0.8,
        )
    b = _find(bullets, "03-重要他人.md", "交友观（只认一条）")
    if b:
        add(
            "relation",
            "朋友",
            "交友只认一条：是朋友就不谈身份地位；在他面前摆架子的官员，他不当朋友。",
            [_ev_vault(b)],
            subtype="交友观",
            confidence=0.85,
        )

    # ---- 约：长期未竟 ----
    b = _find(bullets, "06-遗憾与未竟.md", "写满三十本书")
    if b:
        add(
            "promise",
            "写作",
            "对自己的长期承诺：写满三十本书（还在路上）。",
            [_ev_vault(b)],
            subtype="长期承诺",
            confidence=0.8,
        )

    # ---- 事：作品年表里仍在途的书（+ 有承诺在身的已完稿书，记个完稿里程碑） ----
    entries.extend(_extract_ongoing_books(bullets, completed_books or set()))
    return entries


def _extract_ongoing_books(bullets: list[VaultBullet], completed_books: set[str]) -> list[Entry]:
    out: list[Entry] = []
    status_words = ("待完稿", "写作中", "改编中")
    for b in bullets:
        if not b.path.endswith("07-作品年表.md") or "|" not in b.text:
            continue
        cells = [c.strip() for c in b.text.strip("|").split("|")]
        if len(cells) < 4:
            continue
        status = cells[-1]
        finish = cells[3] if len(cells) >= 5 else ""
        title = cells[1]
        start = cells[2]
        m = re.search(r"《([^》]+)》", title)
        if not m:
            continue
        book = m.group(1)
        ongoing = any(w in status for w in status_words)
        # 已完稿的书平常不进「进行中的线」；但手上有承诺在身的（commitments），
        # 完稿本身是近期节点，记一条里程碑（如《夜不收》2026-12-7 完稿）。
        milestone = bool(completed_books) and "已完稿" in status and any(
            cb and cb in title for cb in completed_books
        )
        if not (ongoing or milestone):
            continue
        when = f"写完 {finish}" if finish and finish not in ("—", "-") else ""
        tail = f"开始写 {start}" + (f"，{when}" if when else "")
        out.append(
            Entry(
                category="event",
                topic=book,
                content=f"{title}：{status}；{tail}。",
                evidence=[_ev_vault(b)],
                subtype="在途作品" if ongoing else "完稿节点",
                confidence=0.8,
            )
        )
    return out


# ---------------------------------------------------------------------------
# loved_entries（萧盛自己写在小桔日记里的内容，53 条）
# ---------------------------------------------------------------------------

LOVED_SPECS: tuple[tuple[str, str, str, str, str, str], ...] = (
    # anchor, category, topic, subtype, content, valid_until(optional "")
    (
        "尹遥一直很依赖我",
        "relation",
        "尹遥",
        "亲子",
        "尹遥很依赖爸爸：好吃的会坚持让爸爸也吃，还会说「我爱爸爸」；萧盛很享受这份依赖。",
        "",
    ),
    (
        "尹逍进入了青春期",
        "relation",
        "尹逍",
        "亲子",
        "尹逍进入青春期后很少跟他交流、回家就关房门，他很失落；好在尹遥一直跟爸爸亲，让他感到幸福。",
        "",
    ),
    (
        "尹逍现在正在青春期",
        "relation",
        "尹逍",
        "亲子",
        "对尹逍的青春期又恨又无奈：怎么说都没用，想不通儿子到底在对抗什么。",
        "",
    ),
    (
        "更年期还是脾气变坏",
        "relation",
        "妻子",
        "夫妻",
        "觉得妻子脾气变坏、动辄炸毛，他慢慢学会沉默；连遇到难事也不跟她说，心冷了，只想把自己活好。",
        "",
    ),
    (
        "形同陌路",
        "relation",
        "妻子",
        "夫妻",
        "《夜不收》影视版权消息想跟妻子分享，她却像听一件不相干的事、还翻旧账吵架；他感到形同陌路。",
        "",
    ),
    (
        "给小桔加了情绪能力",
        "relation",
        "小桔",
        "伙伴",
        "希望小桔真正「活」起来、有自己的性格和情绪——哪怕有一天她骂他一顿，也是他预想得到的结果。",
        "",
    ),
    (
        "立了个戒律",
        "promise",
        "写作纪律",
        "自我戒律",
        "2026-09-24 上午给自己立戒律：总字数没到 10 万就不吃午饭；中午 12 点总字数达标，才去吃饭。",
        "2026-09-24",
    ),
    (
        "纪实类的历史书",
        "preference",
        "写作",
        "宣泄方式",
        "心情郁闷、看到不平又无法诉说时，会写纪实类历史书，把话借历史和人物说出来，当作发泄。",
        "",
    ),
    (
        "折腾影音设备",
        "preference",
        "兴趣爱好",
        "爱好",
        "写作之外的两大爱好：折腾影音设备看电影（下载原盘、把声音调大），以及做网站；现在又多了一个爱好——研究 Agent。",
        "",
    ),
    (
        "最好的排遣郁闷的方式便是写作",
        "preference",
        "写作",
        "情绪调节",
        "排遣郁闷最好的方式是写作：全身心投入自己构建的世界，就能忘掉现实中的烦恼。",
        "",
    ),
    (
        "两个儿子都上学去了",
        "event",
        "生活线",
        "日常",
        "2026-09-01 开学日，两个儿子都上学去了，他白天又可以安心写作。",
        "",
    ),
    (
        "影视公司昨天跟我要了版权",
        "event",
        "夜不收",
        "作品动态",
        "《夜不收》影视公司要版权改编 AI 剧；2026-10-29 日记里写当时书还没写完。",
        "",
    ),
)


def _connect_ro(db_path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def _safe_query(db_path: Path, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
    try:
        con = _connect_ro(db_path)
    except sqlite3.Error:
        return []
    try:
        return con.execute(sql, params).fetchall()
    except sqlite3.Error:
        return []
    finally:
        con.close()


def extract_from_loved(db_path: Path) -> list[Entry]:
    rows = _safe_query(db_path, "SELECT id, day, content FROM loved_entries ORDER BY id")
    out: list[Entry] = []
    for anchor, cat, topic, subtype, content, until in LOVED_SPECS:
        hit = next((r for r in rows if anchor in (r["content"] or "")), None)
        if not hit:
            continue
        day = str(hit["day"] or "")
        out.append(
            Entry(
                category=cat,
                topic=topic,
                content=content,
                evidence=[
                    Evidence(
                        src="loved_entries",
                        ref=f"loved_entries:id={hit['id']}",
                        quote=_clean(str(hit["content"])),
                        date=day,
                    )
                ],
                subtype=subtype,
                confidence=0.8,
                valid_from=day,
                valid_until=until,
            )
        )
    return out


# ---------------------------------------------------------------------------
# memory_chunks（USER.md 规则 / vault 里写下的约定）
# ---------------------------------------------------------------------------

# (anchor, category, topic, subtype, content, date_fallback)
CHUNK_SPECS: tuple[tuple[str, str, str, str, str, str], ...] = (
    (
        "萧盛承诺条件成熟时会为小桔制作物理身体",
        "promise",
        "小桔",
        "承诺",
        "萧盛承诺：等条件成熟时会为小桔制作物理身体（目前时机尚不成熟）。",
        "2026-11-05",
    ),
    (
        "小说正文亲手写，AI绝不代笔",
        "preference",
        "写作",
        "底线",
        "小说正文必须亲手写，AI 绝不代笔；AI 只能帮忙查资料、理思路。",
        "",
    ),
    (
        "不喜欢被顺着说",
        "preference",
        "沟通",
        "偏好",
        "不喜欢被顺着说；希望小桔指出不足，好的地方也要说。",
        "",
    ),
    (
        "喜欢雨天/阴天闷头码字",
        "preference",
        "写作",
        "偏好",
        "喜欢雨天、阴天闷头码字。",
        "",
    ),
    (
        "御姐音",
        "preference",
        "朗读",
        "偏好",
        "朗读喜欢用御姐音。",
        "",
    ),
    (
        "就此前悬置半年的「未来」承诺正式达成约定",
        "promise",
        "小桔",
        "约定",
        "2026-10-13 与小桔就此前悬置半年的「未来」承诺正式达成约定，双方留痕，约定生效。",
        "2026-10-13",
    ),
    (
        "小桔需自己记住并主动提出自己的问题",
        "promise",
        "小桔",
        "约定",
        "2026-10-13 与小桔约定：小桔要自己记住并主动提出自己的问题，不用等萧盛追问。",
        "2026-10-13",
    ),
    (
        "尹逍主动提出想和小桔聊聊",
        "relation",
        "尹逍",
        "亲子",
        "2026-10-14 尹逍主动提出想和小桔聊聊，萧盛答应安排在周六（10-17）；尹逍高三，平时只有周六休息。",
        "2026-10-14",
    ),
)


def extract_from_chunks(db_path: Path) -> list[Entry]:
    rows = _safe_query(
        db_path,
        "SELECT id, source_kind, source_path, section, content FROM memory_chunks",
    )
    out: list[Entry] = []
    for anchor, cat, topic, subtype, content, fallback_date in CHUNK_SPECS:
        hit = next((r for r in rows if anchor in (r["content"] or "")), None)
        if not hit:
            continue
        text = str(hit["content"] or "")
        date = _date_in(text, fallback_date)
        out.append(
            Entry(
                category=cat,
                topic=topic,
                content=content,
                evidence=[
                    Evidence(
                        src="memory_chunks",
                        ref=f"memory_chunks:{hit['id']}",
                        quote=_snippet(text, anchor),
                        date=date,
                    )
                ],
                subtype=subtype,
                confidence=0.8,
                valid_from=date,
            )
        )

    # 两条证据合成的「工作节奏」约定：工作日字数 + 周末不写陪孩子
    a1 = "4000-5000字"
    a2 = "周六周日不写作"
    r1 = next((r for r in rows if a1 in (r["content"] or "")), None)
    r2 = next((r for r in rows if a2 in (r["content"] or "")), None)
    if r1 and r2:
        evs = [
            Evidence(src="memory_chunks", ref=f"memory_chunks:{r1['id']}", quote=_snippet(str(r1["content"]), a1), date="2026-11-02"),
            Evidence(src="memory_chunks", ref=f"memory_chunks:{r2['id']}", quote=_snippet(str(r2["content"]), a2), date="2026-11-07"),
        ]
        out.append(
            Entry(
                category="promise",
                topic="工作节奏",
                content="周一到周五每天写 4000-5000 字，周六周日不写作、陪孩子。",
                evidence=evs,
                subtype="自我约定",
                confidence=0.85,
                valid_from="2026-11-02",
            )
        )
    return out


# ---------------------------------------------------------------------------
# emotion_log（关系与情绪轨迹里可核对的事实）
# ---------------------------------------------------------------------------


def extract_from_emotion_log(db_path: Path) -> list[Entry]:
    out: list[Entry] = []
    rows = _safe_query(
        db_path,
        "SELECT id, ts, object_ref, event_summary FROM emotion_log "
        "WHERE event_summary LIKE ? ORDER BY ts LIMIT 1",
        ("%没陪尹遥玩%",),
    )
    if rows:
        r = rows[0]
        day = str(r["ts"] or "")[:10]
        out.append(
            Entry(
                category="relation",
                topic="尹遥",
                content="2026-11-21 说没怎么陪尹遥玩，只玩「保卫萝卜」这类简单游戏，正好放空脑子。",
                evidence=[
                    Evidence(
                        src="emotion_log",
                        ref=f"emotion_log:{r['id']}",
                        quote=str(r["event_summary"] or ""),
                        date=day,
                    )
                ],
                subtype="亲子",
                confidence=0.75,
                valid_from=day,
            )
        )
    return out


# ---------------------------------------------------------------------------
# commitments.json
# ---------------------------------------------------------------------------


def extract_from_commitments(path: Path) -> list[Entry]:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    out: list[Entry] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        cid = str(item.get("id") or item.get("book") or "")
        book = str(item.get("book") or "书稿")
        what = str(item.get("what") or "做这件事")
        promised_at = str(item.get("promised_at") or "")
        due = str(item.get("due") or "")
        status = str(item.get("status") or "")
        quote = json.dumps(
            {k: item.get(k) for k in ("id", "book", "what", "promised_at", "due", "status") if k in item},
            ensure_ascii=False,
        )
        ev = Evidence(src="commitments", ref=f"commitments:{cid}", quote=quote, date=promised_at)
        status_label = {
            "not_started": "尚未开始",
            "in_progress": "进行中",
            "done": "已完成",
            "dropped": "已放弃",
        }.get(status, status)
        out.append(
            Entry(
                category="promise",
                topic=book,
                content=f"《{book}》：{promised_at} 说过要「{what}」，约在 {due}（{status_label}）。",
                evidence=[ev],
                subtype="承诺",
                confidence=0.9,
                valid_from=promised_at,
                valid_until=due,
            )
        )
        blocker = str(item.get("blocker") or "")
        reason_quote = str(item.get("reason_quote") or "")
        # 「当前还没动 / 卡在 N 条」只是 not_started 时成立的快照。一旦开始做
        # （in_progress）或已完结，再抽这条就是把旧账当成现状注入——萧哥 12-17
        # 校准时已作废过一条这类旧快照，这里从源头不再生成。
        if status == "not_started" and (blocker or reason_quote):
            parts = [f"《{book}》当前还没动"]
            if reason_quote:
                parts.append(f"他给的原因：「{reason_quote}」")
            if blocker:
                cnt = item.get("blocker_count")
                parts.append(f"卡在 {cnt or '几'} 条待他拍板，最便宜的一步是——{blocker}")
            out.append(
                Entry(
                    category="event",
                    topic=book,
                    content="；".join(parts) + "。",
                    evidence=[ev],
                    subtype="进行中",
                    confidence=0.85,
                    valid_from=promised_at,
                )
            )
    return out


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def default_commitments_path(deskmate_dir: Path) -> Path:
    return Path(deskmate_dir) / "writing" / "commitments.json"


def _commitment_books(path: Path) -> set[str]:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    if not isinstance(raw, list):
        return set()
    return {str(it.get("book") or "").strip() for it in raw if isinstance(it, dict)} - {""}


def extract_all(
    deskmate_dir: str | Path | None = None,
    commitments_path: str | Path | None = None,
) -> ExtractionResult:
    """跑全部抽取规则。只读，不写 DB / 文件。"""
    base = Path(deskmate_dir).expanduser() if deskmate_dir else Path("~/.deskmate").expanduser()
    db = base / "deskmate.db"
    comp = Path(commitments_path).expanduser() if commitments_path else default_commitments_path(base)
    bullets = parse_vault_life(base)
    entries: list[Entry] = []
    entries.extend(extract_from_vault(bullets, completed_books=_commitment_books(comp)))
    entries.extend(extract_from_loved(db))
    entries.extend(extract_from_chunks(db))
    entries.extend(extract_from_emotion_log(db))
    entries.extend(extract_from_commitments(comp))

    # 同 ID 去重（保留首条）
    seen: set[str] = set()
    uniq: list[Entry] = []
    for e in entries:
        if e.id in seen:
            continue
        seen.add(e.id)
        uniq.append(e)
    return ExtractionResult(entries=uniq)
