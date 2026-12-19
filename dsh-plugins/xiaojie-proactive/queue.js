// xiaojie-proactive 的纯队列协议与回执工具（无 DSH 依赖，便于单测）。
//
// 从 index.js 拆出：插件只留 DSH 接线（inject/followup/回执路由），
// 纯函数放这里，服务端单测直接测协议；index.js 行数回到预算内。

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

const pad2 = (n) => String(n).padStart(2, "0");

/** 本地时间戳 YYYY-MM-DDTHH:MM:SS（与台账 delivered_at 同格式，不用 UTC）。 */
function localTimestamp(ms = Date.now()) {
  const d = new Date(ms);
  return (
    `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}` +
    `T${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`
  );
}

/** 一条送达回执（commitment_nudge / muse_gap；纯函数，便于单测）。 */
function buildNudgeReceipt(item, summary, nowMs = Date.now()) {
  const ts = localTimestamp(nowMs);
  const kind = String(item?.kind ?? "");
  const receipt = {
    id: `nudge:${kind}:${item?.created_at ?? nowMs}`,
    delivered_at: ts,
    created_at: ts,
    source: "xiaojie-proactive",
    kind,
    content: String(summary ?? item?.summary ?? ""),
    evidence: String(
      item?.evidence ?? (kind === "muse_gap" ? "proactive_gaps.jsonl" : "writing/commitments.json"),
    ),
  };
  if (item?.gap_id) receipt.gap_id = String(item.gap_id);
  if (item?.queue_id) receipt.queue_id = String(item.queue_id);
  return receipt;
}

/** 只给带送达回执的主动条目（commitment_nudge / muse_gap）写回执；写失败不影响投递。 */
function recordNudgeReceipt(path, item, summary, nowMs = Date.now()) {
  const kind = String(item?.kind ?? "");
  if (kind !== "commitment_nudge" && kind !== "muse_gap") return null;
  const receipt = buildNudgeReceipt(item, summary, nowMs);
  try {
    mkdirSync(dirname(path), { recursive: true });
    appendFileSync(path, `${JSON.stringify(receipt)}\n`, "utf8");
  } catch {
    return null;
  }
  return receipt;
}

/** 已送达回执 id 集合（nudge:<kind>:<created_at>）。
 *
 * offset 只存在内存里：插件重载 / DSH 重启后从队首重读，TTL 还没过的那一条会被
 * 再说一遍。回执文件是唯一的持久事实，用它兜住重复投递。
 */
function readDeliveredIds(paths) {
  const ids = new Set();
  for (const p of paths || []) {
    if (!p || !existsSync(p)) continue;
    try {
      for (const line of readFileSync(p, "utf8").split("\n")) {
        if (!line.trim()) continue;
        try {
          const rec = JSON.parse(line);
          if (rec && rec.id) ids.add(String(rec.id));
        } catch { /* 半行/坏行跳过 */ }
      }
    } catch { /* 读不到就当没有回执，交给 TTL 兜 */ }
  }
  return ids;
}

/** 回执 id 与 buildNudgeReceipt 保持一致；已说过的条目不再投。 */
function receiptKey(item) {
  return `nudge:${String(item?.kind ?? "")}:${item?.created_at ?? ""}`;
}

function filterUndelivered(items, deliveredIds) {
  const seen = deliveredIds || new Set();
  return items.filter((it) => !seen.has(receiptKey(it)));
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
  buildNudgeReceipt,
  filterUndelivered,
  localTimestamp,
  mergeFresh,
  parseItems,
  pruneStale,
  readDeliveredIds,
  readNewLines,
  receiptKey,
  recordNudgeReceipt,
  selectFresh,
  writeQueue,
};
