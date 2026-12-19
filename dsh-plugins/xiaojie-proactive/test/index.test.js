// selectFresh 的三条纪律：过期不投、一次只投一条、坏行丢弃。
// 纯函数，不需要真 DSH 运行时。

import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { mergeFresh, pruneStale, selectFresh, writeQueue } from "../index.js";
import { buildNudgeReceipt, recordNudgeReceipt } from "../index.js";
import { filterUndelivered, readDeliveredIds, receiptKey } from "../index.js";

const NOW = 1_700_000_000_000; // ms

// 插件重载/DSH 重启后 offset 归零，TTL 内那条会被重读；回执是唯一持久事实。
test("已送达的队列项不会被重复投递", () => {
  const dir = mkdtempSync(join(tmpdir(), "xj-receipts-"));
  const p = join(dir, "muse_receipts.jsonl");
  const fresh = item({ kind: "muse_gap", created_at: NOW / 1000,
                       queue_id: "muse:g1:1", expire_at: NOW / 1000 + 60 });
  const rcpt = buildNudgeReceipt(fresh, "一句话", NOW);
  assert.equal(receiptKey(fresh), rcpt.id);
  writeFileSync(p, JSON.stringify(rcpt) + "\n", "utf8");
  const ids = readDeliveredIds([p]);
  assert.equal(ids.size, 1);
  assert.equal(filterUndelivered([fresh], ids).length, 0);
  // 另一条（不同 created_at）照常可投
  const other = item({ kind: "muse_gap", created_at: NOW / 1000 + 1,
                       queue_id: "muse:g2:2", expire_at: NOW / 1000 + 60 });
  assert.equal(filterUndelivered([fresh, other], ids).length, 1);
});

function item(over = {}) {
  return { text: "[PROACTIVE] 说一句", summary: "一句话", ...over };
}

test("新鲜的一条会被投递", () => {
  const r = selectFresh([item({ expire_at: NOW / 1000 + 60 })], NOW);
  assert.equal(r.deliver.summary, "一句话");
  assert.equal(r.stale, 0);
  assert.equal(r.backlog, 0);
});

test("过期的不投", () => {
  const r = selectFresh([item({ expire_at: NOW / 1000 - 1 })], NOW);
  assert.equal(r.deliver, null);
  assert.equal(r.stale, 1);
});

test("同时两条新鲜：只投最新一条，其余记积压", () => {
  const r = selectFresh(
    [
      item({ summary: "旧的", expire_at: NOW / 1000 + 60 }),
      item({ summary: "新的", expire_at: NOW / 1000 + 60 }),
    ],
    NOW,
  );
  assert.equal(r.deliver.summary, "新的");
  assert.equal(r.backlog, 1);
});

test("过期的排在后面也不影响新鲜的那条", () => {
  const r = selectFresh(
    [
      item({ summary: "活的", expire_at: NOW / 1000 + 60 }),
      item({ summary: "死的", expire_at: NOW / 1000 - 60 }),
    ],
    NOW,
  );
  assert.equal(r.deliver.summary, "活的");
  assert.equal(r.stale, 1);
  assert.equal(r.backlog, 0);
});

test("缺 expire_at 视为不过期（手写调试项不必带时间戳）", () => {
  const r = selectFresh([item()], NOW);
  assert.ok(r.deliver);
});

test("没有 text 的丢掉，不占投递名额", () => {
  const r = selectFresh(
    [item({ text: "   " }), item({ summary: "真的", expire_at: NOW / 1000 + 60 })],
    NOW,
  );
  assert.equal(r.deliver.summary, "真的");
  assert.equal(r.invalid, 1);
});

test("全是过期项时返回 null，不抛", () => {
  const r = selectFresh([item({ expire_at: 1 }), item({ expire_at: 2 })], NOW);
  assert.equal(r.deliver, null);
  assert.equal(r.stale, 2);
});

test("空数组", () => {
  const r = selectFresh([], NOW);
  assert.equal(r.deliver, null);
  assert.equal(r.stale + r.backlog + r.invalid, 0);
});

test("commitment_nudge 送达回执：本地时间戳、只给 nudge 落盘", () => {
  const nowMs = new Date(2026, 11, 17, 8, 11, 5).getTime(); // 本地时间，不依赖时区
  const nudge = {
    kind: "commitment_nudge",
    summary: "《夜不收》你说了这周要改，还一条没动",
  };
  const receipt = buildNudgeReceipt(nudge, nudge.summary, nowMs);
  assert.equal(receipt.delivered_at, "2026-12-17T08:11:05");
  assert.equal(receipt.kind, "commitment_nudge");
  assert.equal(receipt.evidence, "writing/commitments.json");
  assert.equal(receipt.content, nudge.summary);

  const dir = mkdtempSync(join(tmpdir(), "proactive-receipt-"));
  const path = join(dir, "proactive_nudge_receipts.jsonl");
  // 非 nudge 不写回执（它们走台账 delivered 凭证）
  assert.equal(recordNudgeReceipt(path, { kind: "self_expression" }, "x", nowMs), null);
  assert.throws(() => readFileSync(path, "utf8"));
  // nudge 写一行可被 Python 侧解析的 JSONL
  const saved = recordNudgeReceipt(path, nudge, nudge.summary, nowMs);
  assert.ok(saved);
  const lines = readFileSync(path, "utf8").trim().split("\n");
  assert.equal(lines.length, 1);
  const parsed = JSON.parse(lines[0]);
  assert.equal(parsed.kind, "commitment_nudge");
  assert.equal(parsed.delivered_at, "2026-12-17T08:11:05");
});

test("muse_gap 送达回执：带 gap_id/queue_id，与 nudge 分流", () => {
  const nowMs = new Date(2026, 11, 19, 14, 0, 0).getTime();
  const item = {
    kind: "muse_gap", gap_id: "g-abc", queue_id: "muse:g-abc:1",
    evidence: "https://www.xs91.com/column/jc/x", summary: "专栏配图还空着",
  };
  const receipt = buildNudgeReceipt(item, item.summary, nowMs);
  assert.equal(receipt.kind, "muse_gap");
  assert.equal(receipt.gap_id, "g-abc");
  assert.equal(receipt.queue_id, "muse:g-abc:1");
  const dir = mkdtempSync(join(tmpdir(), "proactive-muse-receipt-"));
  const saved = recordNudgeReceipt(join(dir, "muse.jsonl"), item, item.summary, nowMs);
  assert.ok(saved);
});

// -- pruneStale：没有 session 时不让文件无限长 ---------------------------------

test("pruneStale 摘掉过期项、保留 TTL 内的", () => {
  const dir = mkdtempSync(join(tmpdir(), "xj-proactive-"));
  const q = join(dir, "q.jsonl");
  writeFileSync(
    q,
    [
      JSON.stringify(item({ summary: "活的", expire_at: NOW / 1000 + 60 })),
      JSON.stringify(item({ summary: "死的", expire_at: NOW / 1000 - 60 })),
    ].join("\n") + "\n",
    "utf8",
  );

  const r = pruneStale(q, NOW);

  assert.equal(r.dropped, 1);
  assert.equal(r.kept, 1);
  assert.equal(r.bytes, Buffer.byteLength(readFileSync(q, "utf8"), "utf8"));
  assert.ok(readFileSync(q, "utf8").includes("活的"));
  assert.ok(!readFileSync(q, "utf8").includes("死的"));
});

test("pruneStale 全过期时把文件清空", () => {
  const dir = mkdtempSync(join(tmpdir(), "xj-proactive-"));
  const q = join(dir, "q.jsonl");
  writeFileSync(q, JSON.stringify(item({ expire_at: 1 })) + "\n", "utf8");

  const r = pruneStale(q, NOW);

  assert.equal(r.kept, 0);
  assert.equal(r.bytes, 0);
  assert.equal(readFileSync(q, "utf8"), "");
});

test("pruneStale 没有可丢的就不重写文件", () => {
  const dir = mkdtempSync(join(tmpdir(), "xj-proactive-"));
  const q = join(dir, "q.jsonl");
  const body = JSON.stringify(item({ expire_at: NOW / 1000 + 60 })) + "\n";
  writeFileSync(q, body, "utf8");

  const r = pruneStale(q, NOW);

  assert.equal(r.dropped, 0);
  assert.equal(readFileSync(q, "utf8"), body);
});

test("pruneStale 顺手清掉坏行", () => {
  const dir = mkdtempSync(join(tmpdir(), "xj-proactive-"));
  const q = join(dir, "q.jsonl");
  writeFileSync(q, "{不是 JSON}\n" + JSON.stringify(item({ expire_at: NOW / 1000 + 60 })) + "\n", "utf8");

  const r = pruneStale(q, NOW);

  assert.equal(r.dropped, 1);
  assert.equal(r.kept, 1);
});

test("只给 created_at 的条目按默认 TTL 算过期（防止历史条目被倒出来）", () => {
  const r = selectFresh([item({ created_at: NOW / 1000 - 4000 })], NOW, { ttlS: 900 });
  assert.equal(r.deliver, null);
  assert.equal(r.stale, 1);
});

test("created_at 新鲜、缺 expire_at 的照常投", () => {
  const r = selectFresh([item({ created_at: NOW / 1000 - 30 })], NOW, { ttlS: 900 });
  assert.ok(r.deliver);
});

// -- P5 无人值守：没有 session 时攒着，回来合并成一条 -------------------------

test("mergeFresh：多条攒着的建议揉成一条（不列清单）", () => {
  const a = item({ summary: "旧事A", context: "要点A", text: "[PROACTIVE] 说一句", kind: "relationship_recall" });
  const b = item({ summary: "旧事B", context: "要点B", text: "[PROACTIVE] 说一句", kind: "old_story_recall" });
  const merged = mergeFresh([a, b]);
  assert.equal(merged.merged_count, 2);
  assert.match(merged.context, /攒下了 2 件/);
  assert.match(merged.context, /只挑最近\/最值得的一件先说/);
  assert.match(merged.context, /别列清单/);
  assert.match(merged.context, /要点A/);
  assert.match(merged.context, /要点B/);
  assert.equal(merged.kind, "old_story_recall"); // 取最新一条的元信息
});

test("mergeFresh：单条原样返回，空数组返回 null", () => {
  const a = item({ summary: "单条" });
  assert.equal(mergeFresh([a]), a);
  assert.equal(mergeFresh([]), null);
});

test("selectFresh 返回全部 fresh；writeQueue 只留攒着的条目", () => {
  const dir = mkdtempSync(join(tmpdir(), "xj-proactive-"));
  const q = join(dir, "q.jsonl");
  const r = selectFresh(
    [item({ summary: "A", expire_at: NOW / 1000 + 60 }), item({ summary: "B", expire_at: NOW / 1000 + 60 })],
    NOW,
    { max: 2 },
  );
  assert.equal(r.fresh.length, 2);
  assert.equal(r.backlog, 0);
  writeQueue(q, r.fresh);
  const text = readFileSync(q, "utf8");
  assert.ok(text.includes("A") && text.includes("B"));
  writeQueue(q, []);
  assert.equal(readFileSync(q, "utf8"), "");
});
