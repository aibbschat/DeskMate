import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import test from "node:test";

import { apply, buildContext, clearCache, renderPersonModel, skeletonPathFor } from "../index.js";

/** 造一个最小 deskmate home：growth blob + 日记 + 人物模型条目。 */
function makeHome({ growth = true, diary = true, skeleton = "", model = [], redact = [] } = {}) {
  const home = mkdtempSync(join(tmpdir(), "xj-recall-"));
  if (growth || model.length) {
    const db = new DatabaseSync(join(home, "deskmate.db"));
    if (growth) {
      db.exec("create table json_blobs (key text primary key, data text not null, updated_at text not null)");
      db.prepare("insert into json_blobs (key, data, updated_at) values (?,?,?)").run(
        "growth",
        JSON.stringify({ level: 7, intimacy: 42, trust: 3, mood: 66, vitality: 90, total_chats: 11, memories_learned: 22 }),
        "2026-01-01T00:00:00+00:00",
      );
    }
    if (model.length) {
      db.exec(
        "create table profile_items (id text primary key, layer text, dimension text, topic text, " +
          "content text, status text, confidence real)",
      );
      const ins = db.prepare(
        "insert into profile_items (id, layer, dimension, topic, content, status, confidence) values (?,?,?,?,?,?,?)",
      );
      model.forEach((m, i) =>
        ins.run(m.id || `pm_${i}`, "person_model", m.dimension, m.topic, m.content, m.status || "active", 0.85),
      );
    }
    db.close();
  }
  if (redact.length) {
    mkdirSync(join(home, "person"), { recursive: true });
    writeFileSync(join(home, "person", "redact.json"), JSON.stringify(redact), "utf8");
  }
  if (skeleton) {
    // 骨架是 Python 侧渲染好的成品；插件只读，不在这里做脱敏。
    mkdirSync(join(home, "person"), { recursive: true });
    writeFileSync(join(home, "person", "skeleton.rendered.txt"), skeleton, "utf8");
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

test("人物骨架进上下文，逐字带过来", () => {
  const body = "## 关于萧盛（你一直记得的，不用查）\n\n萧盛有两个孩子，都在上学。";
  const text = buildContext({ home: makeHome({ skeleton: body }) });
  assert.match(text, /关于萧盛/);
  assert.match(text, /两个孩子，都在上学/);
});

test("骨架缺文件时静默跳过，不抛也不编", () => {
  const text = buildContext({ home: makeHome({ growth: false, diary: false }) });
  assert.equal(text, "");
});

test("骨架超长时截断并加省略号，不无限撑大 prompt", () => {
  const long = "长".repeat(3000);
  const text = buildContext({ home: makeHome({ skeleton: long }), skeletonChars: 100 });
  assert.match(text, /长{100}…/);
});

test("骨架路径跟着 home 走，不读真实 ~/.deskmate", () => {
  const home = makeHome();
  assert.equal(skeletonPathFor(home), join(home, "person", "skeleton.rendered.txt"));
});

// ---------------------------------------------------------------------------
// P4 记忆常驻化
// ---------------------------------------------------------------------------

const MODEL_ROWS = [
  { id: "pm_person_a", dimension: "person", topic: "妈妈", content: "妈妈，已因癌症去世；心里过不去的一道坎。" },
  { id: "pm_event_b", dimension: "event", topic: "夜不收：绝命救援", content: "《夜不收：绝命救援》：已完稿；开始写 2024-03，写完 2026-12-7。" },
  { id: "pm_candidate_c", dimension: "event", topic: "国子监秘闻录", content: "《国子监秘闻录》：写作中。", status: "candidate" },
  { id: "pm_retired_d", dimension: "relation", topic: "妻子", content: "形同陌路。", status: "retired" },
];

test("人物模型摘要：只进 active，不进 candidate / retired", () => {
  clearCache();
  const text = buildContext({ home: makeHome({ model: MODEL_ROWS }) });
  assert.match(text, /人物模型（已校准）/);
  assert.match(text, /妈妈/);
  assert.match(text, /夜不收：绝命救援·已完稿/);
  assert.ok(!text.includes("国子监秘闻录"));
  assert.ok(!text.includes("形同陌路"));
});

test("总预算 ≤1,200 字符：日记再长也不撑爆，摘要仍在", () => {
  clearCache();
  const home = makeHome({ model: MODEL_ROWS });
  writeFileSync(join(home, "diary", `${new Date().toISOString().slice(0, 10)}.md`), "# t\n\n" + "日".repeat(5000) + "\n", "utf8");
  const text = buildContext({ home });
  assert.ok(text.length <= 1200, `got ${text.length}`);
  assert.match(text, /人物模型（已校准）/);
});

test("脱敏名单里的姓名所在条目整条不进常驻摘要（姓名走按需查）", () => {
  clearCache();
  const rows = [
    { id: "p1", dimension: "person", topic: "韩放", content: "韩放，写作路上的贵人。" },
    { id: "r1", dimension: "relation", topic: "尹逍", content: "尹逍进入青春期后很少交流。" },
    { id: "r2", dimension: "relation", topic: "朋友", content: "交友只认一条：是朋友就不谈身份地位。" },
  ];
  const text = buildContext({ home: makeHome({ model: rows, redact: ["韩放", "尹逍"] }) });
  assert.ok(!text.includes("韩放"));
  assert.ok(!text.includes("尹逍"));
  assert.match(text, /朋友/);
});

test("反证实验：删掉一条 active 人物条目，下一轮立即不再出现（缓存失效）", () => {
  clearCache();
  const rows = [
    { id: "pm_event_b", dimension: "event", topic: "京报笔谈：锦州之围", content: "《京报笔谈：锦州之围》：待完稿；开始写 2026-04。" },
    { id: "pm_event_c", dimension: "event", topic: "写作营", content: "2024 年创办「写作营」网站。" },
  ];
  const home = makeHome({ model: rows });
  const first = buildContext({ home });
  assert.match(first, /京报笔谈/);
  const db = new DatabaseSync(join(home, "deskmate.db"));
  db.prepare("delete from profile_items where id = ?").run("pm_event_b");
  db.close();
  const second = buildContext({ home });
  assert.ok(!second.includes("京报笔谈"));
  assert.match(second, /写作营/);
});

test("反证实验：删掉日记后下一轮不再出现该内容", () => {
  clearCache();
  const home = makeHome();
  const first = buildContext({ home });
  assert.match(first, /参数规模/);
  writeFileSync(join(home, "diary", `${new Date().toISOString().slice(0, 10)}.md`), "# 空\n\n", "utf8");
  const second = buildContext({ home });
  assert.ok(!second.includes("参数规模"));
});

test("renderPersonModel 纯函数：空行返回空串；超长硬截断", () => {
  assert.equal(renderPersonModel([], 100, []), "");
  const rows = Array.from({ length: 20 }, (_, i) => ({
    dimension: "preference",
    topic: `主题${i}`,
    content: "很长的偏好说明很长的偏好说明很长的偏好说明",
  }));
  assert.ok(renderPersonModel(rows, 80, []).length <= 80);
});
