import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import test from "node:test";

import { apply, buildContext } from "../index.js";

/** 造一个最小 deskmate home：growth blob + 一篇日记。 */
function makeHome({ growth = true, diary = true } = {}) {
  const home = mkdtempSync(join(tmpdir(), "xj-recall-"));
  if (growth) {
    const db = new DatabaseSync(join(home, "deskmate.db"));
    db.exec("create table json_blobs (key text primary key, data text not null, updated_at text not null)");
    db.prepare("insert into json_blobs (key, data, updated_at) values (?,?,?)").run(
      "growth",
      JSON.stringify({ level: 7, intimacy: 42, trust: 3, mood: 66, vitality: 90, total_chats: 11, memories_learned: 22 }),
      "2026-01-01T00:00:00+00:00",
    );
    db.close();
  }
  if (diary) {
    mkdirSync(join(home, "diary"), { recursive: true });
    const today = new Date().toISOString().slice(0, 10);
    writeFileSync(
      join(home, "diary", `${today}.md`),
      `# ${today} · 小桔的日记\n\n## 09:39 <!--xj:x-->\n今天在读一本关于参数规模的书。\n`,
      "utf8",
    );
  }
  return home;
}

test("把 growth 和日记注入为「已加载的记忆」", () => {
  const text = buildContext({ home: makeHome(), sentinelValue: "XJ-TEST01" });
  assert.match(text, /成长等级 Lv\.7/);
  assert.match(text, /亲密度 42/);
  assert.match(text, /信任度 3/);
  assert.match(text, /11 次/);
  assert.match(text, /22 条/);
  assert.match(text, /参数规模/);
  assert.match(text, /XJ-TEST01/);
  // 明确告诉模型「不用再调工具查」，这是零往返的关键措辞。
  assert.match(text, /不需要调用任何工具/);
});

test("记忆全空时返回空串，不污染 prompt", () => {
  assert.equal(buildContext({ home: makeHome({ growth: false, diary: false }) }), "");
});

test("includeDiary:false 时只注入关系状态", () => {
  const text = buildContext({ home: makeHome(), includeDiary: false });
  assert.match(text, /Lv\.7/);
  assert.ok(!text.includes("参数规模"));
});

test("插件的注册走 ctx.effect，可随卸载撤销", () => {
  const registered = [];
  const cleaned = [];
  const ctx = {
    effect(fn, label) {
      registered.push(fn());
      cleaned.push(label);
    },
    systemPrompt: {
      context(spec) {
        return { spec };
      },
    },
  };
  apply(ctx, { home: makeHome(), sentinelValue: "XJ-TEST02" });
  assert.equal(registered.length, 1);
  assert.equal(registered[0].spec.name, "xiaojie:memory-context");
  assert.equal(registered[0].spec.required, true);
  assert.match(registered[0].spec.text(), /XJ-TEST02/);
  assert.deepEqual(cleaned, ["xiaojie-recall.context()"]);
});
