// 承诺提醒的四层与三条纪律。纯函数 + 临时文件，不需要真 DSH 运行时。

import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, utimesSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import {
  buildContext,
  buildNudgeItem,
  evaluateItem,
  localDay,
  renderBackground,
  renderBlock,
} from "../index.js";

const NOW = Date.parse("2026-12-16T10:00:00+08:00"); // 周三
const TODAY = "2026-12-16";

function commitment(over = {}) {
  return {
    id: "yebushou-revise",
    book: "夜不收",
    what: "自己通读一遍统一修改",
    promised_at: "2026-12-07",
    due: "2026-12-20",
    remind_from: "2026-12-15",
    status: "not_started",
    reason_quote: "稿子不动，修改推到下周（孩子上学、感冒好了再动）",
    reason_source: "待读清单 2026-12-12 抬头",
    blocker_count: 11,
    blocker: "方也行的伤补在哪：2922 还是 2982",
    don_t_mix: "《国子监秘闻录》是另一件事，别一起问",
    ...over,
  };
}

test("localDay 用本地日历日，不是 UTC（否则会错一天）", () => {
  // 本地 00:30 在 UTC 是前一天。用 toISOString 会得到 12-15。
  const ms = Date.parse("2026-12-16T00:30:00+08:00");
  assert.equal(localDay(ms), "2026-12-16");
});

test("该提：到点提醒了、稿子没动", () => {
  const ev = evaluateItem(commitment(), NOW, "2026-12-07");
  assert.equal(ev.shouldNudge, true);
  assert.equal(ev.untouched, true);
  assert.equal(ev.daysLeft, 4); // 距 12-20 还有 4 天
  assert.equal(ev.today, TODAY);
});

test("不该提：还没到提醒日（提前唠叨）", () => {
  const ev = evaluateItem(commitment({ remind_from: "2026-12-19" }), NOW, "2026-12-07");
  assert.equal(ev.shouldNudge, false);
});

test("不该提：他已经动过手（正稿晚于承诺日）", () => {
  const ev = evaluateItem(commitment(), NOW, "2026-12-15");
  assert.equal(ev.untouched, false);
  assert.equal(ev.shouldNudge, false);
});

test("不该提：承诺已完成 / 已作废", () => {
  for (const status of ["done", "dismissed", "dropped"]) {
    const ev = evaluateItem(commitment({ status }), NOW, "2026-12-07");
    assert.equal(ev.shouldNudge, false, status);
  }
});

test("过期了也照提，只是天数变负", () => {
  const ev = evaluateItem(commitment({ due: "2026-12-10" }), NOW, "2026-12-07");
  assert.equal(ev.daysLeft, -6);
  assert.equal(ev.shouldNudge, true);
});

test("没设 due 不会瞎算天数", () => {
  const ev = evaluateItem(commitment({ due: "" }), NOW, "2026-12-07");
  assert.equal(ev.daysLeft, null);
});

test("四层都进提示：承诺/事实/原因/卡点", () => {
  const item = commitment();
  const ev = evaluateItem(item, NOW, "2026-12-07");
  const block = renderBlock(item, ev);

  assert.match(block, /《夜不收》/);
  assert.match(block, /2026-12-07/); // 承诺
  assert.match(block, /2026-12-20/); // 约的时间
  assert.match(block, /正稿最后一次改动是 2026-12-07/); // 事实
  assert.match(block, /孩子上学、感冒好了再动/); // 原因（他原话）
  assert.match(block, /11 条/); // 卡点
  assert.match(block, /2922/);
  assert.match(block, /国子监秘闻录/); // 反例纪律
});

test("没有 reason_quote 就不编原因", () => {
  const item = commitment({ reason_quote: "" });
  const ev = evaluateItem(item, NOW, "2026-12-07");
  const block = renderBlock(item, ev);
  assert.doesNotMatch(block, /为什么没动/);
});

test("renderBlock 有长度上限", () => {
  const item = commitment({ blocker: "长".repeat(2000) });
  const ev = evaluateItem(item, NOW, "2026-12-07");
  const block = renderBlock(item, ev, { maxChars: 200 });
  assert.ok(block.length <= 201, `got ${block.length}`);
});

test("buildContext：读文件、只列该提的", () => {
  const dir = mkdtempSync(join(tmpdir(), "xj-writing-"));
  const manifest = join(dir, "书.docx");
  writeFileSync(manifest, "x");
  // 正稿最后修改日 = 承诺日，视为没动
  utimesSync(manifest, new Date("2026-12-07T17:08:00+08:00"), new Date("2026-12-07T17:08:00+08:00"));

  const path = join(dir, "commitments.json");
  writeFileSync(
    path,
    JSON.stringify([commitment({ manifest }), commitment({ id: "done-one", status: "done" })]),
    "utf8",
  );

  const ctx = buildContext({ commitmentsPath: path }, NOW);

  // 普通轮：只给背景 + 「他没问就别提」，不再每一轮都复述提醒话术
  assert.match(ctx, /背景，不是提醒/);
  assert.match(ctx, /没问起这篇稿子，就不要主动提/);
  assert.doesNotMatch(ctx, /你手上有件没动的事/);
  assert.doesNotMatch(ctx, /只提这一件/);
  assert.match(ctx, /夜不收/);
  // 事实仍要在：他若问起进度/原因，不调工具也答得出
  assert.match(ctx, /2026-12-20/);
  assert.match(ctx, /正稿最后一次改动是 2026-12-07/);
  assert.match(ctx, /孩子上学、感冒好了再动/);
  assert.match(ctx, /2922/);
  assert.equal((ctx.match(/《夜不收》/g) || []).length, 1, "done 那条不该出现");
});

test("renderBackground 没有提醒语气，四层事实都在", () => {
  const item = commitment();
  const ev = evaluateItem(item, NOW, "2026-12-07");
  const bg = renderBackground(item, ev);
  assert.match(bg, /《夜不收》/);
  assert.match(bg, /2026-12-20/);
  assert.match(bg, /正稿最后一次改动是 2026-12-07/);
  assert.match(bg, /孩子上学、感冒好了再动/);
  assert.match(bg, /11 条/);
  assert.doesNotMatch(bg, /只提这一件/);
  assert.doesNotMatch(bg, /别一起问/);
});

test("独立主动轮仍然带四层提醒，并显式压过「别主动提」那句", () => {
  const item = commitment();
  const ev = evaluateItem(item, NOW, "2026-12-07");
  const nudge = buildNudgeItem(item, ev, NOW);
  assert.match(nudge.context, /这一轮就是主动开口的时机/);
  assert.match(nudge.context, /不适用于这一轮/);
  assert.match(nudge.context, /不要再反问/);
  assert.match(nudge.context, /只提这一件/);
});

test("buildContext：文件不存在 → 空字符串，不抛", () => {
  assert.equal(buildContext({ commitmentsPath: "/nope/none.json" }), "");
});

test("buildNudgeItem：给队列用，带 12 小时时效", () => {
  const item = commitment();
  const ev = evaluateItem(item, NOW, "2026-12-07");
  const nudge = buildNudgeItem(item, ev, NOW);

  assert.equal(nudge.kind, "commitment_nudge");
  assert.equal(nudge.expire_at - nudge.created_at, 12 * 3600);
  assert.match(nudge.text, /不是任务/); // 触发语必须带这句
  assert.match(nudge.context, /孩子上学/);
  assert.ok(nudge.summary.length <= 120);
});

test("他说「我没改」时要把原因说回去，而不是反问", () => {
  const item = commitment({ reason: "孩子上学、感冒没好透，你 12-12 自己说推到这周" });
  const ev = evaluateItem(item, NOW, "2026-12-07");
  const block = renderBlock(item, ev);
  assert.match(block, /我没改/);
  assert.match(block, /反问/);
  assert.match(block, /孩子上学、感冒没好透/);
});
