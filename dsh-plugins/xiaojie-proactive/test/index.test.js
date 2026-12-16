// selectFresh 的三条纪律：过期不投、一次只投一条、坏行丢弃。
// 纯函数，不需要真 DSH 运行时。

import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { pruneStale, selectFresh } from "../index.js";

const NOW = 1_700_000_000_000; // ms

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
