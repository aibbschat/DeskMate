// 小桔的「承诺提醒」插件：把她记得的、他还没动的事，在组装期载入上下文。
//
// 这不是定时器，也不是「该干活了」的提醒器。四层缺一不可（2026-12-16 萧哥给定）：
//
//   承诺  他说过这周要改《夜不收》        ← commitments.json
//   事实  正稿从 12-07 起一次没动          ← docx mtime（现场读，不信缓存）
//   原因  孩子上学、感冒没好透（他原话）    ← commitments.json 的 reason_quote
//   卡点  11 条待拍板，最便宜的是方也行的伤 ← commitments.json 的 blocker
//
// 只有第一层是提醒器；有第三、四层才是搭子。
//
// 两条纪律写在数据里，不写在代码里：
//   1. 原因必须是他自己说过的原话。插件不生成、不推测——没有 reason_quote 就不提原因。
//   2. 别把两件事混着问（《国子监秘闻录》是另一件）。don_t_mix 字段会原样进提示。
//
// 另外：到点时往主动性队列塞一条，由已测过的 xiaojie-proactive 投递。
// 这样「他打开界面，她先说一句」不依赖任何新的投递路径。

import { appendFileSync, existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";

const name = "xiaojie-writing";

/** 依赖 prompt 注册表；队列是纯文件写入，不需要额外服务。 */
const inject = ["systemPrompt"];

const HOME = process.env.HOME || "";
const DEFAULT_COMMITMENTS = `${HOME}/.deskmate/writing/commitments.json`;
const DEFAULT_QUEUE = `${HOME}/.cache/xiaojie-lab/proactive-queue.jsonl`;
const DEFAULT_MARKER_DIR = `${HOME}/.cache/xiaojie-lab`;

// 与 deskmate/proactivity/dsh_queue.py 的 TRIGGER 保持一致：
// 没有「这不是任务」这句，模型会把要点当待办去执行（5+ 工具调用、跑不完）。
const TRIGGER =
  "[PROACTIVE] 这是你想对萧哥主动说的一句话，不是任务。" +
  "直接用一两句自然的话说出来，不要调用任何工具，不要搜索文件，不要列计划。";

// 承诺提醒的时效和「刚发现」不同：它说的是某一天，不是此刻。
// 所以给 12 小时，够他把界面开开；但过期就不再提——过了两天的提醒是噪音。
const NUDGE_TTL_S = 12 * 3600;

const pad = (n) => String(n).padStart(2, "0");

/** 本地日历日（YYYY-MM-DD）。不用 toISOString：那是 UTC，会错一天。 */
function localDay(ms) {
  const d = new Date(ms);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function dayDiff(from, to) {
  const a = Date.parse(`${String(from).slice(0, 10)}T00:00:00`);
  const b = Date.parse(`${String(to).slice(0, 10)}T00:00:00`);
  if (!Number.isFinite(a) || !Number.isFinite(b)) return null;
  return Math.round((b - a) / 86400000);
}

function mtimeDay(path) {
  try {
    return localDay(statSync(path).mtimeMs);
  } catch {
    return null;
  }
}

/**
 * 一条承诺现在该不该提。纯函数（manifestDay 由调用方传入），便于单测。
 *
 * @param {any} item
 * @param {number} nowMs
 * @param {string|null} manifestDay 正稿最后修改日
 */
function evaluateItem(item, nowMs, manifestDay) {
  const today = localDay(nowMs);
  const active = String(item?.status ?? "not_started") === "not_started";
  const remindFrom = item?.remind_from || item?.due;
  const reminding = Boolean(active && remindFrom && today >= String(remindFrom).slice(0, 10));

  // 没动 = 正稿最后修改日不晚于承诺日。晚于就说明他已经动过手，别催。
  const promised = item?.promised_at ? String(item.promised_at).slice(0, 10) : null;
  const untouched = Boolean(manifestDay && promised && manifestDay <= promised);

  const daysLeft = item?.due ? dayDiff(today, item.due) : null;

  return {
    active,
    reminding,
    untouched,
    today,
    daysLeft, // 正数=剩余天数，负数=已过期天数，null=没设 due
    manifestDay,
    // 三个条件同时成立才开口：还在承诺里、到点提醒了、稿子确实没动。
    shouldNudge: reminding && untouched,
  };
}

/** 渲染成模型可见的一段。零工具往返：这些事实已经「在脑子里」。 */
function renderBlock(item, ev, opts = {}) {
  const maxChars = opts.maxChars ?? 700;
  const lines = [];
  const book = item.book || "书稿";

  let when = "约的时间已经过了";
  if (ev.daysLeft !== null) {
    when = ev.daysLeft < 0 ? `比约的晚了 ${-ev.daysLeft} 天` : `还剩 ${ev.daysLeft} 天`;
  }

  lines.push(
    `- 《${book}》：你说过 ${item.promised_at} 要${item.what || "把这件事做了"}，` +
      `约的是 ${item.due}（${when}）。`,
  );
  if (ev.manifestDay) {
    lines.push(`- 事实：正稿最后一次改动是 ${ev.manifestDay}，之后一次没动过。`);
  }
  if (item.reason_quote) {
    lines.push(
      `- 他为什么没动（${item.reason_source || "他原话"}，不是你猜的）：「${item.reason_quote}」` +
        `——原因你已经有，不要再反问「你为什么没改」。`,
    );
  }
  if (item.reason) {
    // 这一句是关键：他说「我没改」时，把原因说回给他，而不是反问。
    // 主动性 = 知道你为什么没动；追问 = 把记录忘了、把你当撒谎的人审。
    lines.push(
      `- 如果他说「我没改」：别反问原因。用一句话把你记得的原因说回给他「${item.reason}」，` +
        `让他知道你不是在催，是记得。`,
    );
  }
  if (item.blocker) {
    const count = item.blocker_count ? `${item.blocker_count} 条` : "几条";
    lines.push(`- 卡在哪：${count}要等他先拍板${item.blocker ? `，最便宜的一步是——${item.blocker}` : ""}。`);
  }
  if (item.don_t_mix) {
    lines.push(`- 只提这一件；${item.don_t_mix}。`);
  }

  const text = lines.join("\n");
  return text.length > maxChars ? `${text.slice(0, maxChars)}…` : text;
}

// 普通轮注入的**背景**版：和 renderBlock 的差别是**没有提醒语气**。
// 实测（2026-12-16）：每轮系统提示都带「你手上有件没动的事 / 只提这一件」，
// 萧哥问「我老婆是哪里人」，她答完也顺带把《夜不收》催了一遍——同一轮两件事。
// 所以普通轮只给事实 + 条件规则（他提了再答）；要主动开口，走 proactive 独立轮。
function renderBackground(item, ev, opts = {}) {
  const maxChars = opts.maxChars ?? 600;
  const when =
    ev.daysLeft === null ? "" : ev.daysLeft < 0 ? `，比约的晚了 ${-ev.daysLeft} 天` : `，还剩 ${ev.daysLeft} 天`;
  const lines = [
    `- 《${item.book || "书稿"}》：萧哥说过 ${item.promised_at} 要${item.what || "做这件事"}` +
      `${item.due ? `，约的是 ${item.due}${when}` : ""}。`,
  ];
  if (ev.manifestDay) lines.push(`- 事实：正稿最后一次改动是 ${ev.manifestDay}，之后一次没动过。`);
  if (item.reason_quote) lines.push(`- 他给的原因（${item.reason_source || "他原话"}）：「${item.reason_quote}」`);
  if (item.blocker) {
    const count = item.blocker_count ? `${item.blocker_count} 条` : "几条";
    lines.push(`- 卡在哪：${count}要等他先拍板，最便宜的一步是——${item.blocker}。`);
  }
  if (item.reason) lines.push(`- 如果萧哥自己说「我没改」：别反问原因，把他说过的话说回去「${item.reason}」。`);

  const text = lines.join("\n");
  return text.length > maxChars ? `${text.slice(0, maxChars)}…` : text;
}

function readCommitments(path) {
  try {
    const raw = readFileSync(path, "utf8");
    const data = JSON.parse(raw);
    return Array.isArray(data) ? data : [];
  } catch {
    return []; // fail-open：没有承诺文件就不注入任何东西
  }
}

/**
 * 组装期上下文（普通轮）。只列「到点且没动」的那条，但**只说事实**。
 * 主动开口靠 proactive 独立轮，不靠每轮都念一遍。
 */
function buildContext(config = {}, nowMs = Date.now()) {
  const path = config.commitmentsPath || DEFAULT_COMMITMENTS;
  const items = readCommitments(path);
  if (items.length === 0) return "";

  const blocks = [];
  for (const item of items) {
    const ev = evaluateItem(item, nowMs, mtimeDay(item.manifest));
    if (!ev.shouldNudge) continue;
    blocks.push(renderBackground(item, ev, { maxChars: config.maxChars }));
  }
  if (blocks.length === 0) return "";

  const header =
    "## 你记得的稿子与承诺（背景，不是提醒）\n\n" +
    "以下事实组装本轮提示时已经在你脑子里，不用调工具查。\n" +
    "**萧哥这一轮没问起这篇稿子，就不要主动提**——主动开口是单独一轮的事；\n" +
    "他问到了、或者他自己提起改稿，再照这里答：";
  return `${header}\n\n${blocks.join("\n\n")}`;
}

/**
 * 到点时生成一条主动性消息（交给 xiaojie-proactive 投递）。
 * 同一天同一条承诺只生成一次——重启不该等于又一次提醒。
 */
function buildNudgeItem(item, ev, nowMs, opts = {}) {
  const book = item.book || "书稿";
  const context = renderBlock(item, ev, { maxChars: 700 });
  // 摘要要一句话读得完，别把 what 和 book 各说一遍。
  const summary = `《${book}》你说了这周要改，还一条没动`;
  // 这一轮是**独立**的主动轮：系统背景里那句「他没问就别提」要显式让位，
  // 否则两段话在同一个 prompt 里互相打架（背景说别主动、这里说主动提）。
  return {
    created_at: nowMs / 1000,
    expire_at: nowMs / 1000 + (opts.ttlS ?? NUDGE_TTL_S),
    context:
      "你想起一件答应过他的事。这一轮就是主动开口的时机" +
      "（系统背景里「他没问就别提」那句不适用于这一轮）。" +
      "下面四层都要说到、缺一不可：承诺（说过什么、约的哪天、还剩几天）、" +
      "事实（稿子从哪天起没动过）、原因（他的原话）、卡点（卡在哪、最便宜的一步）：\n" +
      context,
    text: TRIGGER,
    summary: summary.slice(0, 120),
    kind: "commitment_nudge",
    confidence: null,
  };
}

function nudgeMarkerPath(dir, id, day) {
  return `${dir}/.writing-nudge-${id}-${day}`;
}

/**
 * @param {import('@deepseek-ai/cordis').Context} ctx
 * @param {{commitmentsPath?: string, queuePath?: string, markerDir?: string,
 *          order?: number, maxChars?: number, nudge?: boolean}} config
 */
function apply(ctx, config = {}) {
  const commitmentsPath = config.commitmentsPath || DEFAULT_COMMITMENTS;
  const queuePath = config.queuePath || DEFAULT_QUEUE;
  const markerDir = config.markerDir || DEFAULT_MARKER_DIR;

  try {
    const probe = buildContext({ ...config, commitmentsPath });
    process.stderr.write(`[xiaojie-writing] loaded, context=${probe.length} chars\n`);
  } catch (e) {
    process.stderr.write(`[xiaojie-writing] load probe failed: ${e}\n`);
  }

  const order = typeof config.order === "number" ? config.order : 140;
  ctx.effect(
    () =>
      ctx.systemPrompt.context({
        name: "xiaojie:writing-commitments",
        order,
        // 每轮重新求值：他在外面改了稿子，下一轮就不再提。
        text: () => buildContext({ ...config, commitmentsPath }),
        required: true,
      }),
    "xiaojie-writing.context()",
  );

  if (config.nudge === false) return;
  ctx.effect(() => {
    // 挂载时检查一次：不等下一轮对话，他打开界面就该看到。
    try {
      const now = Date.now();
      const today = localDay(now);
      for (const item of readCommitments(commitmentsPath)) {
        const ev = evaluateItem(item, now, mtimeDay(item.manifest));
        if (!ev.shouldNudge) continue;
        const id = String(item.id || item.book || "item");
        const marker = nudgeMarkerPath(markerDir, id, today);
        if (existsSync(marker)) continue;

        const nudge = buildNudgeItem(item, ev, now, config);
        mkdirSync(dirname(queuePath), { recursive: true });
        appendFileSync(queuePath, `${JSON.stringify(nudge)}\n`, "utf8");
        mkdirSync(markerDir, { recursive: true });
        writeFileSync(marker, String(now), "utf8");
        process.stderr.write(`[xiaojie-writing] queued nudge: ${nudge.summary}\n`);
      }
    } catch (e) {
      // 提醒没发出去只是少说一句，不能影响会话。
      process.stderr.write(`[xiaojie-writing] nudge failed: ${e}\n`);
    }
    return () => {};
  }, "xiaojie-writing.nudge()");
}

// 不导出 Config（理由同 xiaojie-recall：插件目录不带 node_modules）。
export {
  apply,
  buildContext,
  buildNudgeItem,
  evaluateItem,
  inject,
  localDay,
  name,
  renderBackground,
  renderBlock,
};
