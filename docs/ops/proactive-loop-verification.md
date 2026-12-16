# 主动性闭环验证：Python 判断 → DSH 投递 → 聊天框说话

日期：2026-12-16
状态：**机制已通，观感有一个必须修的点**
证据截图：`docs/ops/data/proactive-loop.jpeg`

---

## 0. 结论

闭环成立：Python 侧只要往一个追加式队列写一行，DSH 侧就能在聊天框里让小桔**主动说一句话**。

但有两个发现，比"通不通"更重要：

1. **投递必须两段式**。只投一段"要说的内容"，模型会把它当成任务去执行（搜文件、跑命令）；把要点与触发分离后才 3 秒说完。
2. **DSH 没有"agent 主动说话"这个原语**。所有入口（`followup`/`send`/`steer`/`schedule`）投的都是 **user message**。UI 因此把它渲染成「收到执行请求」——这一行需要 client 插件改掉，才能像铁蛋那样"像是她自己走过来跟你说话"。

---

## 1. 实测对照

同一 session、同一模型（minimax-m3.1-flash）、同一句话的内容：

| | 单段式 | 两段式 |
|---|---|---|
| 投递 | `followup(要说的内容)` | `inject(要点)` + `followup(极简触发)` |
| 模型怎么理解 | 「用户给我下了个任务」 | 「我该主动说句话」 |
| 工具调用 | 5+（搜文件、列目录、读文件） | **0** |
| 用时 | 未完成（手动中断） | **3 秒** |
| UI 呈现 | 「收到执行请求」→ 执行了命令… | 「收到执行请求」→ 一句自然的话 |

两段式实际产出：

> 萧哥，《夜不收：绝命救援》第 4 节的拆解补完了，要不要我把审校意见发你过一遍？

那句话不是人写的，是模型在「主动发言轮」里生成的；要点来自 `inject` 注入的上下文。

---

## 2. 机制：为什么必须两段

读了 `dsh-agent` 的 runtime 类型与 `dsh-schedule` 的实现，事实是：

| 入口 | 语义 |
|---|---|
| `followup(msg)` | 排队一个独立轮并唤醒 driver |
| `send(msg, target, wakeup)` | 送到 inbox 边界，可控是否唤醒 |
| `steer(msg)` | 就近引导当前轮 |
| `inject(msg)` | 只补模型可见上下文，**不唤醒** |

四个都是 user message。DSH 自己的定时提醒（`dsh-schedule`）投递时的 framing 也写着
`This is a scheduled message from the user` —— 它同样把主动性表达成「用户（代）说的话」。

所以"小桔主动说话"只能在轮内产生，做法固定为：

1. **要点走 `inject`**：模型看得见，不进正文，不唤醒；
2. **触发走 `followup`**：一行明确写「这是你想主动说的一句话，不是任务，不要调用工具」；
3. assistant 输出 = 小桔说的话。

第 2 步的措辞不是客套，是承重结构：没有它，模型会把上下文里的"第 4 节拆解补完了"当成待办。

---

## 3. 代码

`dsh-plugins/xiaojie-proactive/`

- 监听 `~/.cache/xiaojie-lab/proactive-queue.jsonl`（一行一个 JSON）
- 每 1500ms 增量读取，只消费完整行
- 没有打开的 session 时**不推进 offset**，等界面打开再投（避免静默丢消息）
- 每次投递前打日志：`agents(roots)=[...] status`，便于归因
- 注册走 `ctx.effect`，可随卸载撤销

队列协议：

```json
{"context": "模型可见的要点（inject）", "text": "[PROACTIVE] 触发指令（followup）", "summary": "UI 摘要"}
```

`text` 是唯一必需的；`context` 缺省时退化为单段式（会触发上面第 1 个问题，仅调试用）。

---

## 4. 剩余工作（按优先级）

### 4.1 UI：那行「收到执行请求」（必须）

现在 `source.kind = 'xiaojie-proactive'`、`form = 'notice'`，UI 不认识这个 kind，退化成通用渲染。
要改成"小桔想找你说句话"这种轻量一行，需要写 `client-ui` 侧插件。
这是"像铁蛋"和"像系统通知"的分界线。

### 4.2 无人值守（必须）

session 没打开时 `followup` 跑一轮也没人看。现在的原型只是不丢队列，但"关闭期间攒了几条、
下次打开怎么呈现"没有设计。小桔的 `ledger.record_suggestion_delivery` 有送达记录，可以接上做未读。

### 4.3 人格污染（独立问题）

本次是直接 `dsh --profile xiaojie` 启动，全局 `~/.dsh/AGENTS.md`（「二蛋」）照常注入，
截图里第一轮自我介绍就是"我是二蛋"。这与主动性无关，仍需 `scripts/run_xiaojie_dsh.sh`
的影子 `DSH_HOME` 解决。

### 4.4 触发时机

现在是人手动往队列写。下一步才是把 `deskmate/proactivity` 的 tick（5 分钟心跳 + judge/disturb）
接上：判断该说话了 → 写队列。

---

## 5. 复现

```bash
# 起 Web（web profile + 模型 overlay + 主动性插件）
dsh --profile xiaojie \
  --patch ~/.dsh/profiles/xiaojie/generated.model.patch.yml \
  --patch ./dsh-plugins/xiaojie-proactive/mount.patch.yml \
  --port 18400 --no-open

# 界面里新建会话并发一条消息（让 session 存在）

# 投递一条主动发言
python3 - <<'PY'
import json, pathlib
p = pathlib.Path.home()/".cache/xiaojie-lab/proactive-queue.jsonl"
p.parent.mkdir(parents=True, exist_ok=True)
item = {
  "context": "萧哥的书稿《夜不收：绝命救援》第 4 节拆解刚补完。你想问他要不要看审校意见。",
  "text": "[PROACTIVE] 这是你想对萧哥主动说的一句话，不是任务。直接用一两句自然的话说出来，不要调用任何工具，不要搜索文件，不要列计划。",
  "summary": "小桔想找你说句话",
}
p.open("a", encoding="utf-8").write(json.dumps(item, ensure_ascii=False)+"\n")
PY

# 服务端日志应出现：
# [xiaojie-proactive] 已投递一轮 -> session-xxx(running): 小桔想找你说句话
```
