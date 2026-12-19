"""主动性最小闭环 v0.3.1（Muse）单测：门控、复跑、台账、队列、生图。"""

from __future__ import annotations

import json
import struct
from datetime import datetime
from pathlib import Path

import pytest

from deskmate.proactivity import gap_checks, imagegen, muse_loop


def _ts(y=2026, mo=12, d=19, h=14, mi=0, s=0) -> float:
    return datetime(y, mo, d, h, mi, s).timestamp()


def _article_candidate(url="https://www.xs91.com/column/jc/fanqie-pingfen-shengji",
                       title="番茄作品评分体系升级：12月17日起调整算法") -> dict:
    return {
        "schema": muse_loop.GAP_SCHEMA,
        "event": "candidate",
        "gap_id": gap_checks.gap_id_of("column_article_og_image_missing", url, "og:image"),
        "check_id": "column_article_og_image_missing",
        "target": url,
        "missing_field": "og:image",
        "status": "candidate",
        "shadow": True,
        "title": title,
        "evidence": [{"kind": "html_meta", "url": url, "selector": 'meta[property="og:image"]',
                      "observed": "absent", "twitter_card": "summary",
                      "source_hint": "xs-paid-column/includes/class-seo.php:86,98-101"}],
        "check_description": "专栏文章未设特色图",
    }


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")


def _read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


# --------------------------------------------------------------------------- #
# should_speak 纯函数
# --------------------------------------------------------------------------- #

def test_should_speak_allows_idle_afternoon():
    now = _ts(h=14)
    d = muse_loop.should_speak(
        now, last_activity_ts=now - 20 * 60, last_user_message_ts=now - 30 * 60,
        last_proactive_ts=now - 5 * 3600, today_delivery_count=0,
    )
    assert d.allowed and d.reason == "ok"


@pytest.mark.parametrize("hour,allowed", [(14, True), (7, False), (8, True), (22, True), (23, False), (0, False)])
def test_should_speak_quiet_hours(hour, allowed):
    now = _ts(h=hour)
    d = muse_loop.should_speak(
        now, last_activity_ts=now - 3600, last_user_message_ts=None,
        last_proactive_ts=None, today_delivery_count=0,
    )
    assert d.allowed is allowed


def test_should_speak_blocks_hot_session_and_recent_user():
    now = _ts()
    base = dict(last_activity_ts=now - 3600, last_user_message_ts=None,
                last_proactive_ts=None, today_delivery_count=0)
    d = muse_loop.should_speak(now, **{**base, "last_activity_ts": now - 5 * 60})
    assert not d.allowed and "空闲" in d.reason
    d = muse_loop.should_speak(now, **{**base, "last_user_message_ts": now - 5 * 60})
    assert not d.allowed and "刚说过话" in d.reason
    d = muse_loop.should_speak(now, **{**base, "last_activity_ts": None})
    assert not d.allowed and "无会话活动" in d.reason


def test_should_speak_blocks_interval_cap_cooldown_and_no_response():
    now = _ts()
    base = dict(last_activity_ts=now - 3600, last_user_message_ts=None,
                last_proactive_ts=None, today_delivery_count=0)
    assert not muse_loop.should_speak(now, **{**base, "last_proactive_ts": now - 3600}).allowed
    assert not muse_loop.should_speak(now, **{**base, "today_delivery_count": 2}).allowed
    d = muse_loop.should_speak(now, **{**base, "gap_last_delivered_ts": now - 2 * 86400})
    assert not d.allowed and "3 天冷却" in d.reason
    # 3 天后允许
    assert muse_loop.should_speak(now, **{**base, "gap_last_delivered_ts": now - 4 * 86400}).allowed
    d = muse_loop.should_speak(now, **{**base, "gap_no_response_count": 2})
    assert not d.allowed and "没回应" in d.reason
    d = muse_loop.should_speak(now, **{**base, "gap_already_discussed_today": True})
    assert not d.allowed and "已经聊到" in d.reason
    d = muse_loop.should_speak(now, **{**base, "gap_done": True})
    assert not d.allowed and "已补齐" in d.reason


# --------------------------------------------------------------------------- #
# 复跑核实（纯函数 + 注入 fetch）
# --------------------------------------------------------------------------- #

def test_reverify_reports_resolved_when_page_fixed():
    cand = _article_candidate()
    fixed_html = '<meta property="og:image" content="https://www.xs91.com/x.png">'
    col_html = ""
    rv = gap_checks.reverify_candidate(
        cand,
        fetch_fn=lambda url: (200, fixed_html) if url.startswith("https://www.xs91.com/column/jc/")
        else (200, col_html),
        status_fn=lambda url: 200,
    )
    assert rv["ok"] is False and rv.get("resolved") is True and "补上" in rv["reason"]


def test_reverify_still_missing():
    cand = _article_candidate()
    page = '<meta name="twitter:card" content="summary">'
    rv = gap_checks.reverify_candidate(
        cand,
        fetch_fn=lambda url: (200, page),
        status_fn=lambda url: 200,
    )
    assert rv["ok"] is True and "仍在" in rv["reason"]


def test_reverify_rejects_foreign_target_and_broken_page():
    cand = _article_candidate()
    cand["target"] = "https://evil.example/x"
    rv = gap_checks.reverify_candidate(cand, fetch_fn=lambda url: (200, "x"))
    assert not rv["ok"] and "目标不在允许站点" in rv["reason"]
    cand = _article_candidate()
    rv = gap_checks.reverify_candidate(cand, fetch_fn=lambda url: (500, ""))
    assert not rv["ok"] and "打不开" in rv["reason"]


# --------------------------------------------------------------------------- #
# 台账状态 / 回执
# --------------------------------------------------------------------------- #

def test_receipts_become_delivered_events_idempotently(tmp_path):
    gid = "g1"
    qid = "muse:g1:100"
    records = [{"event": "queued", "gap_id": gid, "queue_id": qid, "queued_ts": 100.0,
                "expire_at": 1000.0, "summary": "s", "title": "t", "check_id": "c",
                "artifact_paths": ["/tmp/a.png"]}]
    rp = tmp_path / "receipts.jsonl"
    _write_jsonl(rp, [{"id": "nudge:muse_gap:100", "kind": "muse_gap", "gap_id": gid,
                       "queue_id": qid, "delivered_at": "2026-12-19T14:00:00",
                       "content": "s"}])
    evs = muse_loop.receipts_to_delivered_events(records, rp)
    assert len(evs) == 1 and evs[0]["event"] == "delivered" and evs[0]["queue_id"] == qid
    records += evs
    assert muse_loop.receipts_to_delivered_events(records, rp) == []
    assert muse_loop.count_today_usage(records, now=_ts()) == 1


def test_no_response_count_and_suppression():
    records = [
        {"event": "candidate", "gap_id": "g1"},
        {"event": "delivered", "gap_id": "g1", "delivered_at": "2026-12-01T10:00:00"},
        {"event": "delivered", "gap_id": "g1", "delivered_at": "2026-12-05T10:00:00"},
    ]
    st = muse_loop.gap_state(records, "g1")
    assert st.no_response_count == 2
    records.append({"event": "feedback", "gap_id": "g1", "value": "adopted"})
    assert muse_loop.gap_state(records, "g1").no_response_count == 0
    records.append({"event": "feedback", "gap_id": "g1", "value": "dismissed"})
    assert muse_loop.gap_state(records, "g1").suppressed is True


# --------------------------------------------------------------------------- #
# run_once 全链路（假活动/假核实/假生图）
# --------------------------------------------------------------------------- #

def _patched_run(tmp_path, monkeypatch, *, now, gaps, commitments=None, receipts=None,
                 activity=None, reverify=None, artifact_fn=None, queue_name="q.jsonl"):
    gp = tmp_path / "proactive_gaps.jsonl"
    cp = tmp_path / "proactive_commitments.jsonl"
    rp = tmp_path / "proactive_muse_receipts.jsonl"
    qp = tmp_path / queue_name
    _write_jsonl(gp, gaps)
    if commitments is not None:
        _write_jsonl(cp, commitments)
    if receipts is not None:
        _write_jsonl(rp, receipts)
    calls = {"activity": 0, "reverify": 0, "artifact": 0}

    def activity_fn(ts):
        calls["activity"] += 1
        base = {"last_activity_ts": ts - 30 * 60, "last_user_message_ts": ts - 3600,
                "today_user_texts": [], "sessions_scanned": 1, "errors": 0}
        if activity:
            base.update(activity(ts))
        return base

    def reverify_fn(cand, commitments=None):
        calls["reverify"] += 1
        if reverify:
            return reverify(cand, commitments)
        return {"ok": True, "reason": "假核实通过"}

    def artifact(cand, *, out_root, **kwargs):
        calls["artifact"] += 1
        if artifact_fn:
            return artifact_fn(cand, out_root=out_root, **kwargs)
        p = Path(out_root) / str(cand["gap_id"]) / "cover.png"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 200)
        return muse_loop.Artifact(
            markdown=f"![封面]({p.resolve()})", path=str(p.resolve()),
            summary="封面做好了", label="封面配图",
        )

    res = muse_loop.run_once(
        now=now, gaps_path=gp, commitments_path=cp, receipts_file=rp, queue_path=qp,
        out_root=tmp_path / "artifacts", activity_fn=activity_fn, reverify_fn=reverify_fn,
        artifact_fn=artifact,
    )
    return res, gp, cp, rp, qp, calls


def test_run_once_delivers_one_then_respects_gates_and_receipts(tmp_path, monkeypatch):
    c1 = _article_candidate()
    c2 = _article_candidate("https://www.xs91.com/column/jc/other-article", "另一篇文章")
    now = _ts(h=14)
    res, gp, cp, rp, qp, calls = _patched_run(tmp_path, monkeypatch, now=now, gaps=[c1, c2])
    assert res["status"] == "queued" and res["gap_id"] == c1["gap_id"]
    assert calls["reverify"] == 1 and calls["artifact"] == 1
    q = _read_jsonl(qp)
    assert len(q) == 1
    item = q[0]
    assert item["kind"] == "muse_gap" and item["gap_id"] == c1["gap_id"]
    assert item["context"].count("![") == 1 and str(tmp_path / "artifacts") in item["context"]
    assert "不是任务" in item["text"]
    # 台账追加 queued + 同类 batched（不是 delivered，也不写 proactive_ledger）
    evs = _read_jsonl(gp)
    assert any(e["event"] == "queued" and e["gap_id"] == c1["gap_id"] for e in evs)
    assert any(e["event"] == "batched" and e["gap_id"] == c2["gap_id"] for e in evs)

    # 10 分钟后：同缺口仍在排队 → 不重复；且最小间隔未到
    res2, *_ = _patched_run(tmp_path, monkeypatch, now=now + 600, gaps=evs)
    assert res2["status"] == "noop"
    assert any("排队中" in d["reason"] or "2 小时" in d["reason"] for d in res2["decisions"])

    # 模拟插件真送达写回执；3 小时后同类另一篇仍在 batched 的 3 天冷却里 → 不逐篇投
    qid = item["queue_id"]
    receipts = [{"id": "nudge:muse_gap:x", "kind": "muse_gap", "gap_id": c1["gap_id"],
                 "queue_id": qid, "delivered_at": datetime.fromtimestamp(now + 60).isoformat(),
                 "content": "封面做好了"}]
    res3, gp, cp, rp, qp, _ = _patched_run(
        tmp_path, monkeypatch, now=now + 3 * 3600, gaps=evs, receipts=receipts,
        queue_name="q2.jsonl",
    )
    assert res3["status"] == "noop"
    evs3 = _read_jsonl(gp)
    assert any(e["event"] == "delivered" and e["gap_id"] == c1["gap_id"] for e in evs3)
    assert any("3 天冷却" in d["reason"] for d in res3["decisions"])


def test_run_once_marks_done_when_reverify_resolved(tmp_path, monkeypatch):
    c1 = _article_candidate()
    now = _ts()
    res, gp, *_ = _patched_run(
        tmp_path, monkeypatch, now=now, gaps=[c1],
        reverify=lambda cand, cm: {"ok": False, "resolved": True, "reason": "缺口已补上"},
    )
    # 只剩一条，resolved 后没有可投递 → noop，但台账里写了 done
    assert res["status"] == "noop"
    evs = _read_jsonl(gp)
    assert any(e["event"] == "done" and e["gap_id"] == c1["gap_id"] for e in evs)
    assert any(d["decision"] == "done" for d in res["decisions"])


def test_run_once_dry_run_does_not_write_or_generate(tmp_path, monkeypatch):
    c1 = _article_candidate()
    now = _ts()
    gp = tmp_path / "gaps.jsonl"
    cp = tmp_path / "commitments.jsonl"
    qp = tmp_path / "q.jsonl"
    _write_jsonl(gp, [c1])
    res = muse_loop.run_once(
        now=now, dry_run=True, gaps_path=gp, commitments_path=cp,
        receipts_file=tmp_path / "r.jsonl", queue_path=qp,
        activity_fn=lambda ts: {"last_activity_ts": ts - 3600, "last_user_message_ts": None,
                                "today_user_texts": []},
        reverify_fn=lambda *a, **k: pytest.fail("dry-run 不应复跑外网"),
        artifact_fn=lambda *a, **k: pytest.fail("dry-run 不应生图"),
    )
    assert res["status"] == "would_deliver"
    assert len(_read_jsonl(gp)) == 1 and not qp.exists()


def test_gap_discussed_today_matches_title_keyword():
    cand = _article_candidate(title="番茄作品评分体系升级：12月17日起调整算法")
    assert muse_loop.gap_discussed_today(cand, ["番茄作品评分体系升级，你看怎么样"]) is True
    assert muse_loop.gap_discussed_today(cand, ["今天天气不错"]) is False


def test_commitment_candidate_artifact_and_reverify(tmp_path):
    cp = tmp_path / "commitments.jsonl"
    _write_jsonl(cp, [{
        "commitment_id": "c1", "object": "《京报笔谈：锦州之围》", "missing": "暂不动笔",
        "status": "open", "quote": "《京报笔谈：锦州之围》现在不动笔", "source": "user_quote",
        "evidence": [{"kind": "file_line", "path": str(cp), "quote": "现在不动笔"}],
    }])
    cands = muse_loop.collect_candidates([], cp)
    assert len(cands) == 1 and cands[0]["check_id"] == "commitment_open"
    art = muse_loop._build_commitment_notes(cands[0], out_root=tmp_path / "artifacts")
    assert Path(art.path).is_file() and "[缺口备忘" in art.markdown
    rv = muse_loop.reverify_gap(cands[0], commitments={"c1": json.loads(cp.read_text().splitlines()[0])})
    assert rv["ok"] is True
    rec = json.loads(cp.read_text().splitlines()[0])
    rec["status"] = "done"
    rv = muse_loop.reverify_gap(cands[0], commitments={"c1": rec})
    assert rv["ok"] is False and rv.get("resolved") is True


# --------------------------------------------------------------------------- #
# 生图通道（mock HTTP）
# --------------------------------------------------------------------------- #

def test_imagegen_url_and_payload():
    url = imagegen._generation_url("https://dashscope.aliyuncs.com/compatible-mode/v1")
    assert url == "https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"
    with pytest.raises(imagegen.ImageGenError):
        imagegen._generation_url("https://evil.example/v1")
    p = imagegen.build_payload("画一张封面")
    assert p["model"] == "qwen-image-3.0"
    assert p["parameters"]["size"] == "1024*1024"
    assert p["parameters"]["n"] == 1
    assert p["parameters"]["watermark"] is False
    assert p["parameters"]["prompt_extend"] is False
    assert "文字" in p["parameters"]["negative_prompt"]
    assert "negative_prompt" not in imagegen.build_payload("x", negative_prompt="")["parameters"]
    prompt = imagegen.build_cover_prompt("番茄作品评分体系升级：12月17日起调整算法", "行业监测")
    assert "番茄作品" not in prompt and "行业监测" not in prompt
    assert "纯抽象" in prompt and "不要出现任何文字" in prompt


def _fake_png(width=1024, height=1024) -> bytes:
    # 合法 PNG 头（magic + IHDR + 宽高），后补字节过长度门槛；只验证格式不渲染像素。
    ihdr = struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", width, height) + b"\x08\x02\x00\x00\x00"
    return b"\x89PNG\r\n\x1a\n" + ihdr + b"0" * 300


def test_generate_image_writes_png_atomically(tmp_path):
    calls = {}
    png = _fake_png(1024, 1024)

    def post(url, headers, payload, timeout):
        calls["post"] = (url, headers["Authorization"], payload)
        return {"output": {"choices": [{"message": {"content": [
            {"type": "image", "image": "https://oss.example/x.png"}]}}]}}

    def get(url, timeout):
        calls["get"] = url
        return png, 200

    dest = tmp_path / "cover.png"
    res = imagegen.generate_image(
        "prompt", dest,
        profile_getter=lambda: {"api_key": "sk-test", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1"},
        post_json=post, get_bytes=get,
    )
    assert dest.read_bytes() == png and res["bytes"] == len(png)
    assert (res["width"], res["height"]) == (1024, 1024)
    assert res["size"] == "1024*1024"
    assert calls["post"][0].startswith("https://dashscope.aliyuncs.com/api/v1/")
    assert calls["post"][1] == "Bearer sk-test"
    assert calls["get"] == "https://oss.example/x.png"


def test_generate_image_rejects_non_png():
    with pytest.raises(imagegen.ImageGenError):
        imagegen.generate_image(
            "p", "/tmp/never-written.png",
            profile_getter=lambda: {"api_key": "k", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1"},
            post_json=lambda *a: {"output": {"choices": [{"message": {"content": [
                {"type": "image", "image": "https://oss.example/x.png"}]}}]}},
            get_bytes=lambda *a: (b"<html>not image</html>" * 20, 200),
        )


# --------------------------------------------------------------------------- #
# 同类聚合 + 承诺类 fail-closed（2026-12-19 云端试点后加）
# --------------------------------------------------------------------------- #

def test_run_once_batches_same_check_id_and_prefers_unreported(tmp_path, monkeypatch):
    c1 = _article_candidate()
    c2 = _article_candidate("https://www.xs91.com/column/jc/other-article", "另一篇文章")
    c3 = _article_candidate("https://www.xs91.com/column/jc/third-article", "第三篇")
    now = _ts(h=14)
    res, gp, cp, rp, qp, calls = _patched_run(
        tmp_path, monkeypatch, now=now, gaps=[c1, c2, c3]
    )
    assert res["status"] == "queued" and res["gap_id"] == c1["gap_id"]
    assert res["peer_count"] == 3
    assert res["batched_gaps"] == [c2["gap_id"], c3["gap_id"]]
    assert calls["reverify"] == 1 and calls["artifact"] == 1
    item = _read_jsonl(qp)[0]
    assert "同类缺口共 3 篇" in item["context"]
    evs = _read_jsonl(gp)
    assert len([e for e in evs if e["event"] == "batched"]) == 2
    assert [e for e in evs if e["event"] == "queued"][0]["peer_count"] == 3

    # 4 天后冷却过期：优先挑还没汇报过的 c2，不重复 c1
    receipts = [{"id": "nudge:muse_gap:x", "kind": "muse_gap", "gap_id": c1["gap_id"],
                 "queue_id": item["queue_id"],
                 "delivered_at": datetime.fromtimestamp(now + 60).isoformat(),
                 "content": "封面做好了"}]
    res2, *_ = _patched_run(
        tmp_path, monkeypatch, now=now + 4 * 86400, gaps=evs, receipts=receipts,
        queue_name="q2.jsonl",
    )
    assert res2["status"] == "queued" and res2["gap_id"] == c2["gap_id"]
    assert res2["peer_count"] == 3


def test_daily_cap_still_enforced_after_batching(tmp_path, monkeypatch):
    """同一天两条不同缺口都已送达时，第三条应被 daily_cap 拦下。"""
    c1 = _article_candidate()
    c2 = _article_candidate("https://www.xs91.com/column/jc/other-article", "另一篇文章")
    now = _ts(h=10)
    c3 = _article_candidate("https://www.xs91.com/column/jc/third-article", "第三篇")
    delivered = [
        {"event": "candidate", **{k: v for k, v in c1.items() if k != "event"}},
        {"event": "candidate", **{k: v for k, v in c3.items() if k != "event"}},
        {"event": "delivered", "gap_id": c1["gap_id"], "check_id": c1["check_id"],
         "delivered_ts": now - 3600, "queue_id": "muse:x:1"},
        {"event": "delivered", "gap_id": c2["gap_id"], "check_id": c2["check_id"],
         "delivered_ts": now - 1800, "queue_id": "muse:x:2"},
    ]
    res, *_ = _patched_run(tmp_path, monkeypatch, now=now + 4000, gaps=delivered)
    assert res["status"] == "noop"
    assert any("上限" in d["reason"] for d in res["decisions"])


def test_commitment_gap_requires_explicit_deliverable(tmp_path, monkeypatch):
    cp = tmp_path / "commitments.jsonl"
    rec = {
        "commitment_id": "c1", "object": "《京报笔谈：锦州之围》", "missing": "暂不动笔",
        "status": "open", "quote": "《京报笔谈：锦州之围》现在不动笔", "source": "user_quote",
        "evidence": [{"kind": "file_line", "path": str(cp), "quote": "现在不动笔"}],
    }
    _write_jsonl(cp, [rec])
    cand = muse_loop.collect_candidates([], cp)[0]
    assert not muse_loop.commitment_can_deliver(cand)

    res, *_ = _patched_run(tmp_path, monkeypatch, now=_ts(h=14), gaps=[], commitments=[rec])
    assert res["status"] == "noop"
    assert any("deliverable" in d["reason"] for d in res["decisions"])

    rec2 = {**rec, "deliverable": "notes"}
    _write_jsonl(cp, [rec2])
    cand2 = muse_loop.collect_candidates([], cp)[0]
    assert muse_loop.commitment_can_deliver(cand2)
    assert cand2["commitment"]["deliverable"] == "notes"
