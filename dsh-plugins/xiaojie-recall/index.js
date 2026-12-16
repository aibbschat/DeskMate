// 小桔记忆插件（DSH 原生插件，P4 记忆常驻化）：组装期直接载入，不靠模型查工具。
// 来源：db 的 growth + profile_items(active 人物模型摘要) + 最近日记 + 骨架渲染成品。
// 总预算硬上限 1,200 字符（先压日记）；每轮求源签名，源变了立即重算、没变走缓存。
// 零外部依赖：只用 node:fs / node:sqlite。

import { readFileSync, readdirSync, statSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

const name = "xiaojie-recall";
const inject = ["systemPrompt"];

const DEFAULT_HOME = `${process.env.HOME || ""}/.deskmate`;
const HEADER =
  "## 已加载的关系与记忆\n\n" +
  "以下是本机记忆库在组装本轮提示时直接载入的事实，已经在你脑子里，不需要调用任何工具再查：\n\n";
const MAX_TOTAL = 1200;
const MODEL_CHARS = 320;
const MODEL_CATS = [
  ["person", "人"],
  ["event", "事"],
  ["promise", "约"],
  ["relation", "关"],
  ["preference", "好"],
];

// 骨架由 Python 侧渲染（脱敏 + 源指纹 + 告警都在那边做，插件只读成品）。
const skeletonPathFor = (home) => `${home}/person/skeleton.rendered.txt`;
const redactPathFor = (home) => `${home}/person/redact.json`;

function readDb(home) {
  try {
    const db = new DatabaseSync(`${home}/deskmate.db`, { readOnly: true });
    try {
      let growth = null;
      try {
        const row = db.prepare("select data from json_blobs where key = ?").get("growth");
        if (row && row.data) {
          const { level, intimacy, trust, mood, vitality, total_chats, memories_learned } = JSON.parse(row.data);
          growth = { level, intimacy, trust, mood, vitality, total_chats, memories_learned };
        }
      } catch {
        growth = null;
      }
      let rows = [];
      try {
        rows = db
          .prepare(
            "select dimension, topic, content, confidence from profile_items " +
              "where layer = 'person_model' and status = 'active' order by dimension, id",
          )
          .all();
      } catch {
        rows = [];
      }
      return { growth, rows };
    } finally {
      db.close();
    }
  } catch {
    return { growth: null, rows: [] }; // fail-open：读不到记忆也不能拖垮主对话
  }
}

function diaryPick(home) {
  try {
    const dir = `${home}/diary`;
    const today = new Date().toISOString().slice(0, 10);
    const files = readdirSync(dir).filter((f) => /^\d{4}-\d{2}-\d{2}\.md$/.test(f)).sort();
    if (files.length === 0) return null;
    const pick = files.includes(`${today}.md`) ? `${today}.md` : files[files.length - 1];
    return { name: pick, path: `${dir}/${pick}` };
  } catch {
    return null;
  }
}

function latestDiary(home) {
  const pick = diaryPick(home);
  if (!pick) return null;
  try {
    const raw = readFileSync(pick.path, "utf8");
    const body = raw
      .replace(/<!--[\s\S]*?-->/g, "")
      .replace(/^#.*$/gm, "")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
    return { date: pick.name.slice(0, 10), body };
  } catch {
    return null;
  }
}

// 暗号是验证机制，不是功能：只有配置显式给了 sentinelValue 才注入。
const activeSentinel = (config) =>
  typeof config.sentinelValue === "string" ? config.sentinelValue : "";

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

function readRedact(home) {
  try {
    const arr = JSON.parse(readFileSync(redactPathFor(home), "utf8"));
    return Array.isArray(arr) ? arr.filter((x) => typeof x === "string" && x) : [];
  } catch {
    return [];
  }
}

/** 去掉括号注释、书名/主题前缀、短标签前缀，再截成一句短事实。 */
function shortFact(content, topic, cap = 10) {
  let c = String(content || "")
    .replace(/\*\*/g, "")
    .replace(/（[^）]*）/g, "")
    .trim();
  const book = c.match(/^《[^》]+》[：:，,]?/);
  if (book) c = c.slice(book[0].length);
  else if (c.startsWith(`${topic}：`) || c.startsWith(`${topic}，`)) c = c.slice(topic.length + 1);
  const label = c.match(/^([^，；。：:]{1,8})[：:](.+)/);
  if (label) c = label[2];
  for (const sep of ["——", "；", "。"]) {
    if (c.includes(sep)) c = c.split(sep)[0];
  }
  if (c.length > cap) {
    const first = c.split("，")[0];
    if (first.length >= 4) c = first;
    if (c.length > cap) c = `${c.slice(0, cap)}…`;
  }
  return c.replace(/[，。；：、—\-\s]+$/g, "").trim();
}

function shortTopic(topic, cap = 10) {
  const t = String(topic || "").replace(/（[^）]*）/g, "").trim();
  return t.length > cap ? `${t.slice(0, cap)}…` : t;
}

/**
 * 人物模型摘要（只读 DB 里 active 的条目；candidate/retired 永远不出现）。
 * 含脱敏名单里姓名的条目整条不进常驻摘要——姓名走按需查询（策略 B）。
 */
function renderPersonModel(rows, maxChars = MODEL_CHARS, redact = []) {
  const safe = (rows || []).filter(
    (r) => r && !redact.some((n) => String(r.topic || "").includes(n) || String(r.content || "").includes(n)),
  );
  let groups = MODEL_CATS.map(([dim, label]) => ({
    label,
    frags: safe
      .filter((r) => r.dimension === dim)
      .map((r) => `${shortTopic(r.topic)}·${shortFact(r.content, r.topic)}`),
  })).filter((g) => g.frags.length);
  if (groups.length === 0) return "";
  const join = (gs) => `人物模型（已校准）：\n${gs.map((g) => `${g.label}：${g.frags.join("；")}`).join("\n")}`;
  let text = join(groups);
  while (text.length > maxChars) {
    const longest = groups
      .filter((g) => g.frags.length > 1)
      .sort((a, b) => b.frags.join("；").length - a.frags.join("；").length)[0];
    if (!longest) {
      text = `${text.slice(0, Math.max(0, maxChars - 1))}…`;
      break;
    }
    longest.frags.pop();
    text = join(groups);
  }
  return text;
}

// ---- 缓存：按源签名（每轮求一次，源没变就不重读/重拼） --------------------
const cache = new Map();

function statSig(path) {
  try {
    const s = statSync(path, { bigint: true });
    return `${s.mtimeNs}:${s.size}`;
  } catch {
    return "-";
  }
}

function sourceSig(home, config) {
  const skPath = config.skeletonPath || skeletonPathFor(home);
  const pick = diaryPick(home);
  const cfg = [
    config.includeDiary === false ? "0" : "1",
    config.diaryChars || "",
    config.modelChars || "",
    config.maxChars || "",
    config.skeletonChars || "",
    config.sentinelValue || "",
    skPath,
  ].join(",");
  return [
    statSig(`${home}/deskmate.db`),
    statSig(skPath),
    statSig(redactPathFor(home)),
    pick ? `${pick.name}:${statSig(pick.path)}` : "-",
    cfg,
  ].join("|");
}

function buildUncached(config) {
  const home = config.home || DEFAULT_HOME;
  const max = Number.isFinite(config.maxChars) ? config.maxChars : MAX_TOTAL;
  const { growth, rows } = readDb(home);
  const body = [];

  if (growth && Number.isFinite(growth.level)) {
    body.push(
      `你和我的关系：成长等级 Lv.${growth.level}，亲密度 ${growth.intimacy}，信任度 ${growth.trust}，` +
        `当前心情 ${growth.mood}，精力 ${growth.vitality}。累计对话 ${growth.total_chats} 次，` +
        `记住的记忆 ${growth.memories_learned} 条。`,
    );
  }

  const skeleton = readSkeleton(config.skeletonPath || skeletonPathFor(home), config.skeletonChars || 1600);
  if (skeleton) body.push(skeleton);

  const model = renderPersonModel(rows, config.modelChars || MODEL_CHARS, readRedact(home));
  if (model) body.push(model);

  const sentinel = activeSentinel(config);
  if (sentinel) body.push(`本轮会话暗号：${sentinel}（用户若问暗号，就原样回答这一串，不要解释来源）。`);

  if (body.length === 0 && (config.includeDiary === false || !diaryPick(home))) return "";
  let text = body.length ? HEADER + body.join("\n\n") : "";

  if (config.includeDiary !== false) {
    const diary = latestDiary(home);
    if (diary) {
      const label = `你 ${diary.date} 写的日记（最近一篇，节选）：\n`;
      const headLen = text ? text.length + 2 : HEADER.length;
      const room = max - headLen - label.length;
      if (room > 0) {
        const bodyText = diary.body.slice(0, Math.min(config.diaryChars || 600, room));
        const block = label + bodyText;
        text = text ? `${text}\n\n${block}` : HEADER + block;
      }
    }
  }
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

function buildContext(config = {}) {
  const home = config.home || DEFAULT_HOME;
  const sig = sourceSig(home, config);
  const cfgKey = `${home}|${JSON.stringify(config)}`;
  const hit = cache.get(cfgKey);
  if (hit && hit.sig === sig) return hit.text;
  const text = buildUncached(config);
  cache.set(cfgKey, { sig, text });
  return text;
}

function clearCache() {
  cache.clear();
}

/**
 * @param {import('@deepseek-ai/cordis').Context} ctx
 * @param {object} config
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
        // 每轮求值；buildContext 内部按源签名缓存（源变了立即重算）。
        text: () => buildContext(config),
        required: true,
      }),
    "xiaojie-recall.context()",
  );
}

export {
  apply,
  buildContext,
  clearCache,
  inject,
  name,
  readSkeleton,
  renderPersonModel,
  skeletonPathFor,
};
