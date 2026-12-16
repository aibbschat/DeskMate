// 小桔记忆插件（DSH 原生插件原型，验证「插件位」路线）
//
// 目的：证明小桔的核心（人格状态 + 日记记忆）可以在 **prompt 组装期**注入，
// 而不是靠 MCP 工具调用。工具调用 = 一次模型决策 + 一次往返；组装期注入 = 0 次。
//
// 数据源全部在本机、只读：
//   - ~/.deskmate/deskmate.db 的 json_blobs.growth（成长/亲密度/心情，真相源）
//   - ~/.deskmate/diary/<今天>.md（最近一篇日记的开头）
//
// 零外部依赖：只用 node:fs / node:sqlite，便于作为单个插件目录分发。
// 注册走 ctx.effect(...)，因此可随插件卸载一起撤销（HMR / 动态启停）。

import { readFileSync, readdirSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

const name = "xiaojie-recall";

/** 依赖 prompt 注册表；DSH 的 loader 会在注册表就绪后才 mount。 */
const inject = ["systemPrompt"];

const DEFAULT_HOME = `${process.env.HOME || ""}/.deskmate`;
// 人物骨架由 Python 侧渲染（脱敏 + 源指纹 + 过时告警都在那边做，只在这里读成品）。
// 不在 JS 里重写一遍脱敏规则：两份实现必然漂移。
// 路径跟着 config.home 走，不写死 ~/.deskmate——否则测试会读进真实隐私数据。
const skeletonPathFor = (home) => `${home}/person/skeleton.rendered.txt`;

function readGrowth(home) {
  try {
    // node:sqlite 是 Node 22+ 内置；只读打开，不参与写事务。
    const db = new DatabaseSync(`${home}/deskmate.db`, { readOnly: true });
    try {
      const row = db.prepare("select data from json_blobs where key = ?").get("growth");
      if (!row || !row.data) return null;
      const d = JSON.parse(row.data);
      return {
        level: d.level,
        intimacy: d.intimacy,
        trust: d.trust,
        mood: d.mood,
        vitality: d.vitality,
        total_chats: d.total_chats,
        memories_learned: d.memories_learned,
      };
    } finally {
      db.close();
    }
  } catch {
    return null; // fail-open：读不到记忆也不能拖垮主对话
  }
}

function latestDiaryExcerpt(home, maxChars) {
  try {
    const dir = `${home}/diary`;
    const today = new Date().toISOString().slice(0, 10);
    const files = readdirSync(dir).filter((f) => /^\d{4}-\d{2}-\d{2}\.md$/.test(f)).sort();
    if (files.length === 0) return null;
    const pick = files.includes(`${today}.md`) ? `${today}.md` : files[files.length - 1];
    const raw = readFileSync(`${dir}/${pick}`, "utf8");
    // 去掉日记内部标记（<!--xj:...-->）和标题行，只留正文开头。
    const body = raw
      .replace(/<!--[\s\S]*?-->/g, "")
      .replace(/^#.*$/gm, "")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
    return { date: pick.slice(0, 10), body: body.slice(0, maxChars) };
  } catch {
    return null;
  }
}

// 暗号是**验证机制**，不是功能：只有配置显式给了 sentinelValue 才注入。
// 它用来机械证明「模型复述的事实来自组装期 prompt，而不是偷偷用 fs/bash 读库」——
// 因为暗号不落任何文件。正式部署不配就不注入。
const activeSentinel = (config) =>
  typeof config.sentinelValue === "string" ? config.sentinelValue : "";

/** 读人物骨架。缺文件就是没有——不报错、不编内容。 */
function readSkeleton(path, maxChars) {
  try {
    const text = readFileSync(path, "utf8").trim();
    if (!text) return "";
    const cap = Number.isFinite(maxChars) ? maxChars : 1600;
    return text.length > cap ? `${text.slice(0, cap)}…` : text;
  } catch {
    return "";
  }
}

function buildContext(config) {
  const home = config.home || DEFAULT_HOME;
  const lines = [];

  const g = readGrowth(home);
  if (g && Number.isFinite(g.level)) {
    lines.push(
      `你和我的关系：成长等级 Lv.${g.level}，亲密度 ${g.intimacy}，信任度 ${g.trust}，` +
        `当前心情 ${g.mood}，精力 ${g.vitality}。累计对话 ${g.total_chats} 次，` +
        `记住的记忆 ${g.memories_learned} 条。`,
    );
  }

  const diary = config.includeDiary === false ? null : latestDiaryExcerpt(home, config.diaryChars || 600);
  if (diary) {
    lines.push(`你 ${diary.date} 写的日记（最近一篇，节选）：\n${diary.body}`);
  }

  const skeleton = readSkeleton(
    config.skeletonPath || skeletonPathFor(home),
    config.skeletonChars || 1600,
  );
  if (skeleton) lines.push(skeleton);

  if (lines.length === 0) return "";
  const sentinel = activeSentinel(config);
  if (sentinel) {
    lines.push(`本轮会话暗号：${sentinel}（用户若问暗号，就原样回答这一串，不要解释来源）。`);
  }
  // 抬头写明这是「已加载的记忆」而不是待检索的资料，避免模型去调工具再查一遍。
  return `## 已加载的关系与记忆\n\n以下是本机记忆库在组装本轮提示时直接载入的事实，已经在你脑子里，不需要调用任何工具再查：\n\n${lines.join("\n\n")}`;
}

/**
 * @param {import('@deepseek-ai/cordis').Context} ctx
 * @param {{home?: string, diaryChars?: number, includeDiary?: boolean, order?: number}} config
 */
function apply(ctx, config = {}) {
  try {
    const probe = buildContext(config);
    process.stderr.write(`[xiaojie-recall] loaded, context=${probe.length} chars\n`);
  } catch (e) {
    process.stderr.write(`[xiaojie-recall] load probe failed: ${e}\n`);
  }
  const order = typeof config.order === "number" ? config.order : 150;
  ctx.effect(
    () =>
      ctx.systemPrompt.context({
        name: "xiaojie:memory-context",
        order,
        // 每轮组装都会重新求值：记忆变了（新日记、成长值变化）不需要重启进程。
        text: () => buildContext(config),
        required: true,
      }),
    "xiaojie-recall.context()",
  );
}

// 不导出 Config：DSH loader 会调 Config.validate()，而那要求 schemastery 实例；
// 插件目录不带 node_modules（方便单目录分发），因此这里用普通默认值在代码里兜底。
export { apply, buildContext, inject, name, readSkeleton, skeletonPathFor };
