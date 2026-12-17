// 小桔主动性插件（DSH 原生插件原型）：把「该说话了」变成聊天框里的一轮
//
// 分工（与迁移方案一致）：
//   - 判断层留在 Python（deskmate/proactivity 的 judge/disturb/ledger，8.6k 行），不动。
//   - 本插件只做「手」：读一个追加式队列，把每条投进当前 session 的一轮。
//
// 为什么用 followup 而不是 send/inject：
//   followup 会排队一个**独立轮**并唤醒 driver —— 这才是「主动说话」。
//   inject 只补上下文不唤醒；steer 是打断正在进行的轮。三个语义别混。
//
// 队列协议（一行一个 JSON，由 deskmate/proactivity/dsh_queue.py 产出）：
//   {
//     "created_at": 1700000000.0,   // 秒
//     "expire_at":  1700000900.0,   // 秒；过了这个时间就不该再说
//     "context":     "模型可见的要点（走 inject）",
//     "text":        "触发指令（走 followup）",
//     "summary":     "UI 里一行摘要",
//     "kind":        "character_inconsistency",
//     "confidence":  0.98
//   }
//
// 两条纪律（2026-12-16 补）：
//   1. 过期不投。界面没开的时候建议会攒着，等打开再原样倒出来不是主动，是刷屏。
//      「我刚发现」超过一刻钟就是撒谎。
//   2. 一次只投一条。同时有两条以上没过期，说明判断层在短时间里反复开口——
//      那是要修上游（disturb/去重），不是在这里排队倒给用户看。
//
// 这是原型：offset 未持久化（重启会从文件末尾重新对齐，不补历史）。

import {
  appendFileSync,
  closeSync,
  existsSync,
  fstatSync,
  mkdirSync,
  openSync,
  readFileSync,
  readSync,
  renameSync,
  writeFileSync,
} from "node:fs";
import { dirname } from "node:path";
import { createUserMessage } from "@deepseek-ai/dsh-llm";

const name = "xiaojie-proactive";

/** agents 提供 session 的 Agent 句柄；sessions 用于投递后 flush。 */
const inject = ["agents"];

const DEFAULT_QUEUE = `${process.env.HOME}/.cache/xiaojie-lab/proactive-queue.jsonl`;
// xiaojie-writing 的 commitment_nudge 直投队列、不走台账；投递成功后在这里补一行
// 送达回执，供 Python 侧 B1 统计与每日配额按「真正送达」计入（2026-12-17 补）。
const DEFAULT_RECEIPT = `${process.env.DESKMATE_DIR || `${process.env.HOME}/.deskmate`}/proactive_nudge_receipts.jsonl`;

const pad2 = (n) => String(n).padStart(2, "0");

/** 本地时间戳 YYYY-MM-DDTHH:MM:SS（与台账 delivered_at 同格式，不用 UTC）。 */
function localTimestamp(ms = Date.now()) {
  const d = new Date(ms);
  return (
    `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}` +
    `T${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`
  );
}

/** 一条 commitment_nudge 送达回执（纯函数，便于单测）。 */
function buildNudgeReceipt(item, summary, nowMs = Date.now()) {
  const ts = localTimestamp(nowMs);
  const kind = String(item?.kind ?? "");
  return {
    id: `nudge:${kind}:${item?.created_at ?? nowMs}`,
    delivered_at: ts,
    created_at: ts,
    source: "xiaojie-proactive",
    kind,
    content: String(summary ?? item?.summary ?? ""),
    evidence: String(item?.evidence ?? "writing/commitments.json"),
  };
}

/** 只给 commitment_nudge 写送达回执；目录不存在则建，写失败不影响投递。 */
function recordNudgeReceipt(path, item, summary, nowMs = Date.now()) {
  if (String(item?.kind ?? "") !== "commitment_nudge") return null;
  const receipt = buildNudgeReceipt(item, summary, nowMs);
  try {
    mkdirSync(dirname(path), { recursive: true });
    appendFileSync(path, `${JSON.stringify(receipt)}\n`, "utf8");
  } catch {
    return null;
  }
  return receipt;
}

function readNewLines(path, offset) {
  if (!existsSync(path)) return { lines: [], offset };
  const fd = openSync(path, "r");
  try {
    const size = fstatSync(fd).size;
    if (size <= offset) return { lines: [], offset: size < offset ? 0 : offset };
    const buf = Buffer.alloc(size - offset);
    readSync(fd, buf, 0, buf.length, offset);
    const text = buf.toString("utf8");
    // 只消费完整行，最后一段不完整的留到下次（offset 停在这个边界）。
    const lastNl = text.lastIndexOf("\n");
    if (lastNl === -1) return { lines: [], offset };
    const complete = text.slice(0, lastNl);
    return {
      lines: complete.split("\n").filter((l) => l.trim()),
      offset: offset + Buffer.byteLength(complete + "\n", "utf8"),
    };
  } finally {
    closeSync(fd);
  }
}

/**
 * @param {import('@deepseek-ai/cordis').Context} ctx
 * @param {{queuePath?: string, intervalMs?: number, targetSessionId?: string}} config
 */
function apply(ctx, config = {}) {
  const queuePath = config.queuePath || DEFAULT_QUEUE;
  const receiptPath = config.receiptPath || DEFAULT_RECEIPT;
  const intervalMs = config.intervalMs || 2000;
  let offset = 0;

  const log = (msg) => process.stderr.write(`[xiaojie-proactive] ${msg}\n`);

  const describe = (a) => `${a.session?.id ?? a.id}(${a.status ?? "?"})`;
  const pickAgent = () => {
    const roots = ctx.agents.roots();
    if (config.targetSessionId) {
      return roots.find((a) => String(a.session?.id ?? a.id) === config.targetSessionId);
    }
    // 取最近创建的那个：新建会话后 roots 里可能有多个，roots[0] 不一定是当前界面上的。
    return roots[roots.length - 1];
  };

  const tick = () => {
    const read = readNewLines(queuePath, offset);
    if (read.lines.length === 0) return;
    const agent = pickAgent();
    if (!agent) {
      // 无 session：把已消费前缀与过期项摘掉，只把 TTL 内的写回文件攒着；
      // offset 归零，回来那次从文件头读，合并成一条投递。
      const picked = selectFresh(parseItems(read.lines, log), Date.now(), {
        max: Math.max(1, read.lines.length),
        ttlS: config.ttlS,
      });
      const kept = picked.fresh || [];
      writeQueue(queuePath, kept);
      offset = 0;
      if (picked.stale || picked.invalid) log(`无 session：丢弃过期/无效 ${picked.stale + picked.invalid} 条`);
      log(`无 session：攒着 ${kept.length} 条（TTL 内），回来合并成一条`);
      return;
    }
    offset = read.offset;
    const items = parseItems(read.lines, log);
    const picked = selectFresh(items, Date.now(), {
      max: Math.max(1, items.length),
      ttlS: config.ttlS,
    });
    if (picked.invalid) log(`丢弃 ${picked.invalid} 条无效项（无 text）`);
    if (picked.stale) log(`丢弃 ${picked.stale} 条过期项（超过 TTL，不再说）`);
    const fresh = picked.fresh || [];
    if (fresh.length === 0) return;
    const item = mergeFresh(fresh);
    const text = String(item.text).trim();
    const summary = String(item.summary ?? text).slice(0, 120);
    try {
      // 两段式：要点走 inject（模型可见、不唤醒、不进正文），
      // 只有一行极简触发走 followup（唤醒并产生一轮）。
      if (item.context) {
        agent.inject(
          createUserMessage({
            content: [{ type: "text", text: String(item.context) }],
            source: { kind: "xiaojie-proactive", form: "recall" },
          }),
        );
      }
      agent.followup(
        createUserMessage({
          content: [{ type: "text", text }],
          source: { kind: "xiaojie-proactive", form: "notice", summary },
        }),
      );
      // 真正投进会话后才写回执（队列里攒着没说是不能算「说了」的）。
      if (String(item.kind ?? "") === "commitment_nudge") {
        recordNudgeReceipt(receiptPath, item, summary, Date.now());
      }
      const age = Number.isFinite(Number(item.created_at))
        ? `${Math.round(Date.now() / 1000 - Number(item.created_at))}s 前判定`
        : "无时间戳";
      const merged = item.merged_count ? `，合并 ${item.merged_count} 条` : "";
      log(`已投递一轮 -> ${describe(agent)}（${item.kind ?? "?"}${merged}，${age}）: ${summary}`);
    } catch (e) {
      log(`投递失败: ${e}`);
    }
  };

  ctx.effect(() => {
    const timer = setInterval(tick, intervalMs);
    return () => clearInterval(timer);
  }, "xiaojie-proactive.queue()");

  // 不做「对齐到文件末尾」：那会让先写队列、后挂插件的那条被静默跳过
  // （组件挂载顺序不是我们能控制的）。历史条目由 TTL 兜——过期的在 selectFresh 里丢，
  // 所以从 0 开始读也不会把几天前的话倒出来。
  log(`watching ${queuePath}; nudge receipts -> ${receiptPath}`);
}

/** 解析队列行；坏行跳过并记一行日志。 */
function parseItems(lines, log) {
  const out = [];
  for (const line of lines) {
    try {
      out.push(JSON.parse(line));
    } catch {
      log(`跳过坏行: ${line.slice(0, 80)}`);
    }
  }
  return out;
}

/** 原子重写队列文件（只保留要攒着的条目）。 */
function writeQueue(path, items) {
  const body = items.length ? `${items.map((it) => JSON.stringify(it)).join("\n")}\n` : "";
  const tmp = `${path}.tmp`;
  writeFileSync(tmp, body, "utf8");
  renameSync(tmp, path);
}

/** 回来时把攒着的多条揉成一条（不逐条倒、不列清单）。 */
function mergeFresh(items) {
  if (!items || items.length === 0) return null;
  if (items.length === 1) return items[0];
  const latest = items[items.length - 1];
  const blocks = items.map((it, i) => {
    const ctx = String(it.context || "").trim();
    return `${i + 1}. ${String(it.summary || it.text || "").slice(0, 120)}${ctx ? `\n${ctx}` : ""}`;
  });
  return {
    ...latest,
    context:
      `你之前没开界面时攒下了 ${items.length} 件想主动说的事。请把它们揉成一条自然的话，` +
      `只挑最近/最值得的一件先说，其余能带一句就带一句，别列清单、别全倒出来：\n\n` +
      blocks.join("\n\n"),
    merged_count: items.length,
  };
}

/**
 * 从一批队列项里挑出这次真正该投的那一条。
 *
 * 纯函数，不碰 ctx / 文件，便于单测。三条规则按顺序：
 *   1. 没有 text 的丢掉（坏行）；
 *   2. expire_at 已过 → 过期，丢弃；
 *   3. 还剩多条 → 只留**最新**一条，其余记积压丢弃。
 *
 * expire_at 缺省视为不过期：手写调试项不必带时间戳。
 *
 * @param {unknown[]} items 已 JSON.parse 的队列项
 * @param {number} nowMs   Date.now()
 * @param {{max?: number}} [opts]
 * @returns {{deliver: any|null, stale: number, backlog: number, invalid: number}}
 */
function selectFresh(items, nowMs, opts = {}) {
  const max = Math.max(1, opts.max ?? 1);
  const nowSec = nowMs / 1000;
  const fallbackTtl = Number.isFinite(opts.ttlS) ? opts.ttlS : 900;
  let invalid = 0;
  let stale = 0;
  const fresh = [];
  for (const item of items) {
    if (!item || typeof item !== "object") {
      invalid += 1;
      continue;
    }
    if (!String(item.text ?? "").trim()) {
      invalid += 1;
      continue;
    }
    // 优先用生产者给的 expire_at；只给了 created_at 的按默认 TTL 推算。
    // 两者都没有（手写调试项）才视为不过期。
    let expire = Number(item.expire_at);
    if (!Number.isFinite(expire)) {
      const created = Number(item.created_at);
      expire = Number.isFinite(created) ? created + fallbackTtl : NaN;
    }
    if (Number.isFinite(expire) && nowSec > expire) {
      stale += 1;
      continue;
    }
    fresh.push(item);
  }
  if (fresh.length <= max) {
    return { deliver: fresh[0] ?? null, stale, backlog: 0, invalid, fresh };
  }
  // 多的那几条不是「晚点再说」，是上游开得太密。留最新一条，其余记积压。
  return {
    deliver: fresh[fresh.length - 1],
    stale,
    backlog: fresh.length - max,
    invalid,
    fresh,
  };
}

/**
 * 没有打开的 session 时，把过期的条目从队列文件里摘掉。
 *
 * 为什么需要：界面不开的时候建议会一直攒着，如果只「不投递、不推进 offset」，
 * 文件会无限长，而它们全都已经是过期项。这里保留 TTL 内的（等他回来还说得出），
 * 丢掉过期的（再说就是撒谎），并返回新的文件字节数供 offset 对齐。
 *
 * 写法是 tmp + rename：投递方可能同时追加，半截文件比丢几条更糟。
 *
 * @param {string} path
 * @param {number} nowMs
 * @returns {{kept: number, dropped: number, bytes: number}}
 */
function pruneStale(path, nowMs) {
  if (!existsSync(path)) return { kept: 0, dropped: 0, bytes: 0 };
  const raw = readFileSync(path, "utf8");
  const nowSec = nowMs / 1000;
  const kept = [];
  let dropped = 0;
  for (const line of raw.split("\n")) {
    if (!line.trim()) continue;
    let item;
    try {
      item = JSON.parse(line);
    } catch {
      dropped += 1; // 坏行留着只会每次都被跳过，直接清掉
      continue;
    }
    const expire = Number(item?.expire_at);
    if (Number.isFinite(expire) && nowSec > expire) {
      dropped += 1;
      continue;
    }
    kept.push(line);
  }
  if (dropped === 0) {
    return { kept: kept.length, dropped: 0, bytes: Buffer.byteLength(raw, "utf8") };
  }
  const body = kept.length ? kept.join("\n") + "\n" : "";
  const tmp = `${path}.tmp`;
  writeFileSync(tmp, body, "utf8");
  renameSync(tmp, path);
  return { kept: kept.length, dropped, bytes: Buffer.byteLength(body, "utf8") };
}

export {
  apply,
  buildNudgeReceipt,
  inject,
  name,
  mergeFresh,
  readNewLines,
  pruneStale,
  recordNudgeReceipt,
  selectFresh,
  writeQueue,
};
