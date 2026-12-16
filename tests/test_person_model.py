"""人物模型（P1 五类）的抽取、落库与分区不变量。

全部在临时目录造一份最小 .deskmate（vault 文本 + sqlite + commitments.json），
不读生产库、不调 LLM。
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest

from deskmate.person.extract import extract_all
from deskmate.person.model import CATEGORIES, LAYER, Entry, Evidence
from deskmate.person.store import (
    list_entries,
    mark_real_persons,
    known_person_sources,
    real_person_names,
    set_status,
    stage_entries,
    summary,
)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import person_model_probe as probe_mod  # noqa: E402


def _ev() -> Evidence:
    return Evidence(src="test", ref="test:1", quote="原话")


def _write_sql(db: Path) -> None:
    con = sqlite3.connect(str(db))
    con.executescript(
        """
        CREATE TABLE profile_items (
            id TEXT PRIMARY KEY,
            layer TEXT NOT NULL DEFAULT 'cognitive',
            dimension TEXT NOT NULL,
            topic TEXT DEFAULT '',
            content TEXT DEFAULT '',
            category TEXT DEFAULT '',
            status TEXT DEFAULT 'active',
            confidence REAL DEFAULT 0.5,
            extra_json TEXT DEFAULT '{}',
            first_extracted TEXT,
            last_updated TEXT,
            valid_from TEXT,
            valid_until TEXT
        );
        CREATE TABLE known_persons (
            name TEXT PRIMARY KEY,
            aliases TEXT DEFAULT '',
            source TEXT DEFAULT 'seed',
            status TEXT DEFAULT 'active',
            seen_count INTEGER DEFAULT 0,
            created_at TEXT DEFAULT ''
        );
        CREATE TABLE loved_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            day TEXT, content TEXT
        );
        CREATE TABLE memory_chunks (
            id TEXT PRIMARY KEY,
            source_kind TEXT, source_path TEXT, section TEXT, content TEXT
        );
        CREATE TABLE emotion_log (
            id TEXT PRIMARY KEY,
            ts TEXT, object_ref TEXT, event_summary TEXT
        );
        """
    )
    con.commit()
    con.close()


def _make_base(tmp_path: Path) -> Path:
    base = tmp_path / ".deskmate"
    life = base / "vault" / "life"
    life.mkdir(parents=True)
    (base / "writing").mkdir(parents=True)
    _write_sql(base / "deskmate.db")

    (life / "00-人生总览.md").write_text(
        "---\ntype: x\n---\n\n# 00\n\n"
        "- 本名尹宣韩，笔名萧盛\n"
        "- 浙江省宁波市人，1977 年出生\n"
        "- 现为中国写手之家网站创始人、职业历史作家\n",
        encoding="utf-8",
    )
    (life / "01-早年经历.md").write_text(
        "# 01\n\n"
        "- 文学启蒙是我的奶奶：奶奶虽不识字，却一肚子民间故事\n"
        "- 稍大上小学时，听爸爸讲《西游记》的故事\n",
        encoding="utf-8",
    )
    (life / "02-职业与事业.md").write_text(
        "# 02\n\n## 正在做的事（当前主线）\n"
        "- 职业历史作家，主攻历史小说及相关图书（自《大秦宣太后：芈氏传奇》起）\n"
        "- 中国写手之家网站创始人；因纸媒没落，计划 2026 年关闭\n"
        "- 2024 年创办「写作营」网站，同步开通公众号，以写作教学为主\n"
        "- 2026 年正在推进：三本小说的 AI 剧制作\n"
        "- 写作是志业，不是职业：宁弃名利场中物，甘为文学坛边草\n",
        encoding="utf-8",
    )
    (life / "03-重要他人.md").write_text(
        "# 03\n\n## 家人\n"
        "- **老婆**：张丽莹（湖南张家界人；在北京工作时结识）\n"
        "- **大儿子**：尹逍（三四岁时随母在张家界）\n"
        "- **小儿子**：尹遥\n"
        "- **妈妈**（已故）：得癌症走的，陪伴不够\n"
        "- **两个儿子的名字**：\"逍\"、\"遥\"，希望他们将来能逍遥人间，自由自在\n\n"
        "## 挚友与伙伴\n"
        "- **交友观（只认一条）**：是朋友就不谈身份地位\n\n"
        "## 影响过我的师长/榜样/贵人\n"
        "- **贵人（韩放）**：九一文学网认识的网友，把萧盛叫去北京进入出版圈\n"
        "- **敬重的前辈作家**：以武侠小说作家为主——金庸、梁羽生、古龙，对我影响特别大\n",
        encoding="utf-8",
    )
    (life / "04-关键转折.md").write_text(
        "# 04\n\n- 家庭在他的重大决策里权重极高：想儿子可以是出走的理由\n",
        encoding="utf-8",
    )
    (life / "05-信念与底线.md").write_text(
        "# 05\n\n"
        "- **历史小说创作的冲突取舍**：表达的观点 > 故事好看 > 史料真实\n"
        "- **创作观念总纲**：大事不虚，小事不拘\n"
        "- 座右铭：宁弃名利场中物，甘为文学坛边草\n"
        "- **绝不为了爽感迎合**：不会为了爽感去迎合读者\n"
        "- **结局不讨好**：我的小说结局都不是读者想要的\n"
        "- **人得为自己的所作所为付出代价**：最终必须现实、残酷、买单\n"
        "- **不写无代价的\"小人物撬动时代\"**：一定会付出代价\n"
        "- **虚伪**\n"
        "- 写作的人抄袭别人的作品——尤其无法容忍自己的作品被抄袭\n",
        encoding="utf-8",
    )
    (life / "06-遗憾与未竟.md").write_text(
        "# 06\n\n"
        "- **妈妈的陪伴不够**：心里过不去的一道坎\n"
        "- 写满三十本书（还在路上）\n",
        encoding="utf-8",
    )
    (life / "07-作品年表.md").write_text(
        "# 07\n\n| # | 作品 | 开始写 | 写完 | 备注 |\n|---|---|---|---|---|\n"
        "| 16 | 《夜不收：绝命救援》 | 2024-03 | 2026-12-7 | 已完稿 |\n"
        "| 20 | 《国子监秘闻录》 | 2026-07 | 写作中 | 写作中（最后修改 2026-09-01） |\n"
        "| 19 | 《大明提塘官》 | 2025-06 | 2026-06 | 已完稿，影视改编中 |\n"
        "| 18 | 《明朝简史》 | 2024-12 | 2026-03 | 已完稿 |\n",
        encoding="utf-8",
    )

    (base / "writing" / "commitments.json").write_text(
        json.dumps(
            [
                {
                    "id": "yebushou-revise",
                    "book": "夜不收",
                    "what": "自己通读一遍统一修改",
                    "promised_at": "2026-12-07",
                    "due": "2026-12-20",
                    "status": "not_started",
                    "reason_quote": "稿子不动，修改推到下周（孩子上学、感冒好了再动）",
                    "blocker_count": 11,
                    "blocker": "方也行的伤补在哪：2922 还是 2982",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    con = sqlite3.connect(str(base / "deskmate.db"))
    con.executemany(
        "INSERT INTO loved_entries (id, day, content) VALUES (?,?,?)",
        [
            (9, "2026-09-04", "尹遥一直很依赖我，好吃的坚持让爸爸也吃，说：我爱爸爸！"),
            (13, "2026-09-05", "尹逍进入了青春期，他不怎么跟我交流了。幸好尹遥一直跟爸爸亲。"),
            (23, "2026-09-24", "今天上午给自己立了个戒律，如果总字数没到 10 万，就不吃午饭。"),
            (15, "2026-09-05", "我除了写作之外，还有两个爱好，一是折腾影音设备，二是做网站。"),
            (4, "2026-09-01", "两个儿子都上学去了，我又可以安安心心地写作啦"),
        ],
    )
    con.executemany(
        "INSERT INTO memory_chunks (id, source_kind, source_path, section, content) VALUES (?,?,?,?,?)",
        [
            ("c1", "user", "USER.md", "x", "2026-11-05: 萧盛承诺条件成熟时会为小桔制作物理身体，并明确目前时机尚不成熟。"),
            ("c2", "user", "USER.md", "x", "2026-11-02: 萧盛明确写作量指标（4000-5000字）仅限周一到周五，周末不写（陪孩子）。"),
            ("c3", "user", "USER.md", "x", "2026-11-07: 萧盛定下规矩：周六周日不写作，陪孩子。"),
            ("c4", "vault", "vault/knowledge/x.md", "", "2026-10-13: 萧盛与小桔就此前悬置半年的「未来」承诺正式达成约定，双方留痕，约定生效。"),
            ("c5", "user", "USER.md", "x", "小说正文亲手写，AI绝不代笔。"),
            ("c6", "user", "USER.md", "x", "2026-11-02: 不喜欢被顺着说，希望小桔指出不足。"),
            ("c7", "user", "USER.md", "x", "喜欢雨天/阴天闷头码字。"),
            ("c8", "user", "USER.md", "x", "2026-11-11: 萧盛要求以后用御姐音念。"),
        ],
    )
    con.execute(
        "INSERT INTO emotion_log (id, ts, object_ref, event_summary) VALUES (?,?,?,?)",
        ("e1", "2026-11-21T21:37:42", "萧盛", "他说没陪尹遥玩，只玩保卫萝卜这类简单游戏，说正好放空脑子。"),
    )
    con.executemany(
        "INSERT INTO known_persons (name, source, status) VALUES (?,?,?)",
        [("尹逍", "seed", "active"), ("古龙", "seed", "active"), ("汪成儒", "seed", "active")],
    )
    con.commit()
    con.close()
    return base


# ---------------------------------------------------------------------------
# 数据模型与抽取
# ---------------------------------------------------------------------------


def test_entry_requires_evidence():
    with pytest.raises(ValueError):
        Entry(category="event", topic="t", content="c", evidence=[])


def test_person_entry_must_be_real():
    with pytest.raises(ValueError):
        Entry(category="person", topic="方也行", content="小说人物", evidence=[_ev()], reality="")
    with pytest.raises(ValueError):
        Entry(category="person", topic="方也行", content="小说人物", evidence=[_ev()], reality="fiction")
    e = Entry(category="person", topic="张丽莹", content="妻子", evidence=[_ev()], reality="real")
    assert e.reality == "real"


def test_extract_all_covers_five_categories_with_evidence(tmp_path):
    base = _make_base(tmp_path)
    res = extract_all(deskmate_dir=base)
    counts = {c: sum(1 for e in res.entries if e.category == c) for c in CATEGORIES}
    assert all(n >= 5 for n in counts.values()), counts
    assert all(e.evidence for e in res.entries)
    assert all(e.category != "person" or e.reality == "real" for e in res.entries)


def test_extract_people_and_known_names(tmp_path):
    base = _make_base(tmp_path)
    res = extract_all(deskmate_dir=base)
    people = {e.topic for e in res.entries if e.category == "person"}
    assert {"张丽莹", "尹逍", "尹遥", "韩放", "金庸", "梁羽生", "古龙"} <= people
    assert "方也行" not in people  # 小说角色不能进 person 类
    assert set(res.real_person_names) >= {"张丽莹", "尹逍", "尹遥", "韩放", "金庸", "梁羽生", "古龙", "萧盛", "尹宣韩"}
    assert "妈妈" not in res.real_person_names  # 称呼不是专名


def test_extract_reads_work_table_and_commitments(tmp_path):
    base = _make_base(tmp_path)
    res = extract_all(deskmate_dir=base)
    events = [e for e in res.entries if e.category == "event"]
    topics = {e.topic for e in events}
    assert "夜不收：绝命救援" in topics and "国子监秘闻录" in topics
    night = next(e for e in events if e.topic == "夜不收：绝命救援")
    assert "已完稿" in night.content and "写完 2026-12-7" in night.content
    assert "待完稿" not in night.content and "统一修改" not in night.content
    assert "明朝简史" not in topics  # 已完稿且无承诺在身，不是进行中的线
    assert any("夜不收" == e.topic and "11 条" in e.content for e in events)
    promises = [e for e in res.entries if e.category == "promise"]
    assert any(e.topic == "夜不收" and "2026-12-20" in e.content for e in promises)
    assert any(e.topic == "工作节奏" and len(e.evidence) == 2 for e in promises)


def test_extract_uses_emotion_log(tmp_path):
    base = _make_base(tmp_path)
    res = extract_all(deskmate_dir=base)
    evs = [e for e in res.entries if any(x.src == "emotion_log" for x in e.evidence)]
    assert len(evs) == 1
    assert evs[0].category == "relation"
    assert "尹遥" in evs[0].topic


# ---------------------------------------------------------------------------
# 落库与人工校准
# ---------------------------------------------------------------------------


def test_stage_is_idempotent_and_keeps_decisions(tmp_path):
    base = _make_base(tmp_path)
    db = base / "deskmate.db"
    res = extract_all(deskmate_dir=base)
    first = stage_entries(db, res.entries)
    assert first["inserted"] == len(res.entries)
    rows = list_entries(db)
    assert len(rows) == len(res.entries)
    assert all(e.status == "candidate" for e in rows)

    target = rows[0].id
    assert set_status(db, [target], "active") == 1
    assert set_status(db, [rows[1].id], "retired") == 1
    second = stage_entries(db, res.entries)
    assert second["inserted"] == 0
    assert second["kept_decision"] == 2
    after = {e.id: e.status for e in list_entries(db)}
    assert after[target] == "active"
    assert after[rows[1].id] == "retired"
    # 不影响原有画像：layer 不是 person_model 的照旧
    con = sqlite3.connect(str(db))
    con.execute(
        "INSERT INTO profile_items (id, layer, dimension, topic, content, status) "
        "VALUES ('stance_x', 'cognitive', 'stance', 't', 'c', 'active')"
    )
    con.commit()
    con.close()
    assert len(list_entries(db)) == len(res.entries)


def test_mark_real_persons_keeps_fiction_separate(tmp_path):
    base = _make_base(tmp_path)
    db = base / "deskmate.db"
    res = extract_all(deskmate_dir=base)
    mk = mark_real_persons(db, res.real_person_names)
    assert mk["inserted"] >= 1 and mk["updated"] >= 2
    sources = known_person_sources(db)
    real = set(real_person_names(db))
    assert {"尹逍", "古龙", "张丽莹", "韩放"} <= real
    assert "汪成儒" not in real  # seed 书稿角色保持 seed
    assert sources["seed"] == 1  # 汪成儒 还在（尹逍/古龙改标为 real）
    # 幂等
    again = mark_real_persons(db, res.real_person_names)
    assert again["inserted"] == 0 and again["updated"] == 0


def test_summary_counts_evidence(tmp_path):
    base = _make_base(tmp_path)
    db = base / "deskmate.db"
    res = extract_all(deskmate_dir=base)
    stage_entries(db, res.entries)
    s = summary(db)
    assert s["total"] == len(res.entries)
    assert s["with_evidence"] == len(res.entries)
    assert all(s["counts"][c]["candidate"] >= 5 for c in CATEGORIES)


# ---------------------------------------------------------------------------
# 探针检查
# ---------------------------------------------------------------------------


def test_probe_check_fails_before_staging(tmp_path):
    base = _make_base(tmp_path)
    passed, _ok, bad = probe_mod.check(base)
    assert not passed
    assert any("无法解析" in b or "只有 0 条" in b or "现实人物" in b for b in bad)


def test_probe_check_passes_after_staging(tmp_path):
    base = _make_base(tmp_path)
    db = base / "deskmate.db"
    res = extract_all(deskmate_dir=base)
    stage_entries(db, res.entries)
    mark_real_persons(db, res.real_person_names)
    passed, ok, bad = probe_mod.check(base)
    assert passed, bad
    assert any("全部仍是 candidate" in o for o in ok)  # 未校准状态要明示
