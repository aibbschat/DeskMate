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

import { createUserMessage } from "@deepseek-ai/dsh-llm";
import {
  filterUndelivered,
  mergeFresh,
  parseItems,
  readDeliveredIds,
  readNewLines,
  recordNudgeReceipt,
  selectFresh,
  writeQueue,
} from "./queue.js";

const name = "xiaojie-proactive";

/** agents 提供 session 的 Agent 句柄；sessions 用于投递后 flush。 */
const inject = ["agents"];

const DEFAULT_QUEUE = `${process.env.HOME}/.cache/xiaojie-lab/proactive-queue.jsonl`;
// xiaojie-writing 的 commitment_nudge 直投队列、不走台账；投递成功后在这里补一行
// 送达回执，供 Python 侧 B1 统计与每日配额按「真正送达」计入（2026-12-17 补）。
const DEFAULT_RECEIPT = `${process.env.DESKMATE_DIR || `${process.env.HOME}/.deskmate`}/proactive_nudge_receipts.jsonl`;
// 主动性最小闭环 v0.3.1（Muse）：muse_gap 的实际送达回执单独一份，Python 慢循环
// 据此把台账 queued 记成 delivered（每日上限/3 天冷却按真实送达算）。
const DEFAULT_MUSE_RECEIPT = `${process.env.DESKMATE_DIR || `${process.env.HOME}/.deskmate`}/proactive_muse_receipts.jsonl`;

/**
 * @param {import('@deepseek-ai/cordis').Context} ctx
 * @param {{queuePath?: string, intervalMs?: number, targetSessionId?: string}} config
 */
function apply(ctx, config = {}) {
  const queuePath = config.queuePath || DEFAULT_QUEUE;
  const receiptPath = config.receiptPath || DEFAULT_RECEIPT;
  const museReceiptPath = config.museReceiptPath || DEFAULT_MUSE_RECEIPT;
  const intervalMs = config.intervalMs || 2000;
  let offset = 0;

  const log = (msg) => process.stderr.write(`[xiaojie-proactive] ${msg}\n`);

  const describe = (a) => `${a.session?.id ?? a.id}(${a.status ?? "?"})`;
  const pickAgent = () => {
    // DSH 0.3 removed AgentRegistry.roots(); list() returns all live agents in
    // registration order (same last-created heuristic as before).
    const agents = typeof ctx.agents.list === "function" ? ctx.agents.list() : ctx.agents.roots();
    if (config.targetSessionId) {
      const pinned = agents.find((a) => String(a.session?.id ?? a.id) === config.targetSessionId);
      // 钉死的会话（以后是「主动建议」专用窗口）开着就优先投它；没开时不能把消息
      // 攒到 TTL 过期，退回界面当前会话，至少保证说得出来。
      if (pinned) return pinned;
    }
    // 取最近创建的那个：新建会话后 agents 里可能有多个，agents[0] 不一定是当前界面上的。
    return agents[agents.length - 1];
  };

  // 回执是唯一的持久事实：插件重载/重启后 offset 归零，靠它挡住重复投递。
  const deliveredIds = () => readDeliveredIds([receiptPath, museReceiptPath]);

  const tick = () => {
    const read = readNewLines(queuePath, offset);
    if (read.lines.length === 0) return;
    const agent = pickAgent();
    if (!agent) {
      // 无 session：把已消费前缀与过期项摘掉，只把 TTL 内的写回文件攒着；
      // offset 归零，回来那次从文件头读，合并成一条投递。
      const picked = selectFresh(
        filterUndelivered(parseItems(read.lines, log), deliveredIds()), Date.now(), {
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
    const items = filterUndelivered(parseItems(read.lines, log), deliveredIds());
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
      const itemKind = String(item.kind ?? "");
      if (itemKind === "commitment_nudge") {
        recordNudgeReceipt(receiptPath, item, summary, Date.now());
      } else if (itemKind === "muse_gap") {
        recordNudgeReceipt(museReceiptPath, item, summary, Date.now());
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
  log(`watching ${queuePath}; nudge receipts -> ${receiptPath}; muse receipts -> ${museReceiptPath}`);
  log(`targetSessionId=${config.targetSessionId || "-"}（专用窗口没开时退回界面当前会话）`);
}

export { apply, inject, name };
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
} from "./queue.js";
