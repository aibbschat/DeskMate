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
// 队列协议（一行一个 JSON）：
//   {"text": "要投递的模型可见文本", "summary": "UI 里一行摘要（可选）", "ts": 1700000000}
//
// 这是原型：没有去重、没有跨重启偏移持久化。正式版要把 offset 落盘。

import { closeSync, existsSync, fstatSync, openSync, readSync } from "node:fs";
import { createUserMessage } from "@deepseek-ai/dsh-llm";

const name = "xiaojie-proactive";

/** agents 提供 session 的 Agent 句柄；sessions 用于投递后 flush。 */
const inject = ["agents"];

const DEFAULT_QUEUE = `${process.env.HOME}/.cache/xiaojie-lab/proactive-queue.jsonl`;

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
    if (read.lines.length === 0) {
      offset = read.offset;
      return;
    }

    const agent = pickAgent();
    log(`agents(roots)=[${ctx.agents.roots().map(describe).join(", ")}] all=[${ctx.agents.list().map(describe).join(", ")}]`);
    if (!agent) {
      // 没有打开的 session 就**不推进 offset**，等界面打开再投，避免静默丢消息。
      log(`队列有 ${read.lines.length} 条，但当前没有打开的 session，暂不投递`);
      return;
    }
    offset = read.offset;

    for (const line of read.lines) {
      let item;
      try {
        item = JSON.parse(line);
      } catch {
        log(`跳过坏行: ${line.slice(0, 80)}`);
        continue;
      }
      const text = String(item.text ?? "").trim();
      if (!text) continue;
      const summary = String(item.summary ?? text).slice(0, 120);
      try {
        // 两段式：要点走 inject（模型可见、不唤醒、不进正文），
        // 只有一行极简触发走 followup（唤醒并产生一轮）。
        // 目的：聊天框里主角是小桔说的话，而不是一条"任务请求"。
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
        log(`已投递一轮 -> ${describe(agent)}: ${summary}`);
      } catch (e) {
        log(`投递失败: ${e}`);
      }
    }
  };

  ctx.effect(() => {
    const timer = setInterval(tick, intervalMs);
    return () => clearInterval(timer);
  }, "xiaojie-proactive.queue()");

  // 首轮先对齐到文件末尾：只投递插件挂载之后写入的条目，不补历史。
  try {
    if (existsSync(queuePath)) {
      const fd = openSync(queuePath, "r");
      offset = fstatSync(fd).size;
      closeSync(fd);
    }
  } catch {
    /* 队列还不存在就算了 */
  }
  log(`watching ${queuePath}`);
}

export { apply, inject, name };
