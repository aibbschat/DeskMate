# 主动性闭环验证：Python 判断 → DSH 投递 → 聊天框说话

日期：2026-12-16
状态：**机制已通（含判断层），观感有一个必须修的点**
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

三层各自的文件，改动面互不重叠：

| 层 | 文件 | 职责 |
|---|---|---|
| 判断 | `deskmate/proactivity/` | judge / disturb / confidence / ledger（**逻辑未改**） |
| 搬运 | `deskmate/proactivity/dsh_queue.py` | TickResult → 一行 JSONL，带过期时间 |
| 调度 | `coworker/server/manager.py` | scheduler 每 30s 一跳，双写 GUI 卡片 + DSH 队列 |
| 送达 | `dsh-plugins/xiaojie-proactive/index.js` | 读队列 → inject 要点 + followup 触发 |

`dsh-plugins/xiaojie-proactive/`

- 监听 `~/.cache/xiaojie-lab/proactive-queue.jsonl`（一行一个 JSON）
- 每 1500ms 增量读取，只消费完整行
- 过期不投：`expire_at` 过了就丢（「我刚发现」超过一刻钟就是撒谎）
- 一次只投一条：同时两条以上没过期 → 留最新，其余记积压丢弃
- 没有打开的 session 时**不推进 offset**，但会摘掉文件里的过期项（tmp + rename），
  避免文件无限长、也避免他回来时倒一堆旧建议
- 每次投递前打日志：`agents(roots)=[...] status`，便于归因
- 注册走 `ctx.effect`，可随卸载撤销

队列协议：

```json
{
  "created_at": 1700000000.0,
  "expire_at": 1700000900.0,
  "context": "模型可见的要点（inject）",
  "text": "[PROACTIVE] 触发指令（followup）",
  "summary": "UI 摘要",
  "kind": "character_inconsistency",
  "confidence": 0.98
}
```

`text` 是唯一必需的；`context` 缺省时退化为单段式（会触发上面第 1 个问题，仅调试用）。
`expire_at` 缺省视为不过期（手写调试项不必带时间戳）。

---

## 4. 剩余工作（按优先级）

### 4.1 UI：那行「收到执行请求」（必须）

现在 `source.kind = 'xiaojie-proactive'`、`form = 'notice'`，UI 不认识这个 kind，退化成通用渲染。
要改成"小桔想找你说句话"这种轻量一行，需要写 `client-ui` 侧插件。
这是"像铁蛋"和"像系统通知"的分界线。

### 4.2 无人值守（已处理过期，未读仍缺）

session 没打开时 `followup` 跑一轮也没人看。现在有三条明确行为（2026-12-16 补）：

1. 队列项带 `expire_at`（默认 TTL 900s，`DESKMATE_DSH_TTL_S` 可调）。开着界面时过期项直接丢。
2. 没有打开的 session 时，插件把**过期项从文件里摘掉**（tmp + rename 重写），TTL 内的留着——
   既不让文件无限长，也不在他回来时倒一堆旧建议。
3. 同时有两条以上没过期 → 只投最新一条，其余记「积压」丢弃。那不是延迟，是上游开得太密，
   该修的是 disturb/去重，不是在送达层排队倒给用户。

仍未做：**未读呈现**。关闭期间 TTL 内攒下的建议，现在打开就立刻说；如果要「先显示有几条没说」，
得接 `ledger` 的送达记录做未读角标。

### 4.3 人格污染（独立问题）

本次是直接 `dsh --profile xiaojie` 启动，全局 `~/.dsh/AGENTS.md`（「二蛋」）照常注入，
截图里第一轮自我介绍就是"我是二蛋"。这与主动性无关，仍需 `scripts/run_xiaojie_dsh.sh`
的影子 `DSH_HOME` 解决。

### 4.4 触发时机（已接上，见 §4.5）

原来是人手动往队列写；现在由 `scripts/proactivity_bridge.py` 跑一次真正的 tick，
判定该说话才写队列。仍缺的是**节奏**：脚本故意不含 sleep，由外部调度决定多久跑一次。

### 4.5 判断层已接上：`scripts/proactivity_bridge.py`

一次 tick = 判断层原样跑一遍 + 只在 `action=suggest` 时写一行队列。实测两次真实判定：

| 场景 | 判定 | 投递 | 聊天框 |
|---|---|---|---|
| 无矛盾（正在写代码） | `no_action`，理由是「专注度较高，应克制打扰」 | 无 | — |
| 张三第 2 章 40 岁 / 第 4 章 45 岁 | `suggest`，`character_inconsistency`，置信度 0.98 | 一条 | 小桔说出来了 |

关键点：**判断与说话是两段，句子不是照抄判断结果。** 判断层给的是要点
（「第2章40岁，第4章45岁，请统一」），聊天框里那句是模型在触发轮里重新组织的。

三层各自的职责没有混：

| 层 | 谁做 | 是否改动 |
|---|---|---|
| 判不判断说话 | `deskmate/proactivity` judge + disturb + confidence + ledger | **一行没改逻辑** |
| 写不写队列 | `scripts/proactivity_bridge.py` | 新文件，只做搬运 |
| 怎么送达 | `dsh-plugins/xiaojie-proactive` | 两段式 inject + followup |

顺手修的一个真 bug（`deskmate/proactivity/judge.py`）：`minimax-m3.1-flash` 这类推理模型
会把 `max_tokens` 全花在 reasoning 上、content 为空，原实现只调一次，于是报
「无法解析 LLM 响应」。改成 **content 为空时加大输出预算重试一次**（与审校路径同一做法），
不碰模型内部参数。单测 `tests/test_proactivity_judge_retry.py` 覆盖三条：空返回重试、
非空只调一次、纯空白也重试。

**调试入口**（仅供验证链路，正式调度不传）：`--dry-run` 只判定不投递、`--json` 打印完整判定、
`--skip-activity-check` / `--ignore-focus` 绕过活跃度与深专注拦截、
`--memory-context` / `--project-context` 塞情境。

**沙箱守卫**：状态目录必须落在 `~/.cache/xiaojie-lab` 下，否则直接 `SystemExit`。
tick 会写成长/日记/台账/防打扰状态；跑进 `~/.deskmate` 就是往生产数据里写测试判定。

**还没做**：调度节奏（cron / sidecar 循环）、无人值守时的未读呈现。

### 4.6 调度已接上真实感知（2026-12-16 晚）

上一版是「另起一个循环」，那是错的。`coworker/server/manager.py` 的 scheduler 里本来就有：

```
make_extra_tick(ProactiveEngine) → 每 30s 一跳
  ├─ 90 秒内用户刚聊过 → 整轮让路（background.py: should_skip_background_tick）
  ├─ engine.tick(allow_interactive=False)     ← 真实感知 + judge
  ├─ 心跳落盘（ticks_today / judge_calls_today / last_skip_reason）
  ├─ _broadcast_deskmate_suggestion(result)   ← 建议去 GUI 卡片（现役通道，未动）
  └─ AgencyEngine.tick                        ← L2 自主层
```

所以正确做法是**换出口而不是新建进程**：在同一次判定后多推一条进 DSH 队列。

```
result = await tick()
if result is not None:
    await self._broadcast_deskmate_suggestion(result)   # 保留
    self._forward_to_dsh_queue(result)                  # 新增，双写
```

白拿：30s 节奏、90 秒让路、心跳可见性、异常隔离、`allow_interactive=False` 的纪律。

三个刻意的取舍：

| 决定 | 原因 |
|---|---|
| 双写，不替换 GUI 卡片 | 卡片是现役通道，拿线上功能赌原型不划算 |
| 台账仍只由 broadcast 写一行 | 两处各写一遍会出两行，「同一条建议合并」的纪律就废了 |
| 转发吞掉一切异常 | 队列写失败只是少说一句话；抛出去会让整轮 scheduler 挂 |

观测数据本来就有：`proactive_ledger`（`created_at` / `kind` / `content` / `confidence` /
`status` / `delivery_channel`）。一天后一条 SQL 就能答「开几次口、什么类型、多少把握」。

**验证窗口的修正**：「跑一晚上」是错的——笔记本不会开一夜，而且夜里是她的静默期
（`disturb` 夜间不打扰 + 深夜没有活动信号），跑一晚大概率 0 次判定、0 次开口，
学不到东西还会被误读成「没有主动性」。有效窗口是**你写书的那两小时**：只有那时
`perception` 才有正文、`bible` 才有可比对的设定。不用连续，正常用，它就在跑。

判据（先定，免得事后找理由）：

| 判据 | 阈值 |
|---|---|
| 开口频次 | ≤ 3 条/天，超了就是烦不是主动 |
| 能不能指依据 | 每条落到具体正文/圣经，空泛关怀算失败 |
| 有没有她自己发现的 | ≥ 1 条，且不是我喂的上下文 |
| 工具调用 | 0 次（两段式硬指标） |
| 静默质量 | 抽 3 条 `no_action`，理由要说得通 |

**但「写书时她开口」这个预期本身就是错的**（2026-12-16 实测）：

- `deskmate/perception/focus.py` 的 `_DEEP_KEYWORDS` 里有 `word` / `写作` / `章节` / `小说`，
  而且**没有环境开关**。所以你在 Word 里写稿时，`focus.level == "deep"`。
- deep 的处理不是「不说」，是「暂存」：tick.py 的 SUGGEST 分支会调 `defer_judgment`，
  返回 `NO_ACTION` + `deferred_id`。她的判断照跑、发现照记，只是不当场打断。
- 这种暂存的递出出口是 `ledger.build_handoff_opening`，由 OpenWorker 前端挂载时
  `GET /v1/deskmate/proactive/handoff` 取件。**DSH 侧目前没有对应出口**——
  写的时候发现的东西，在 DSH 里永远递不出来。

所以写作窗口能测的是「她会不会克制、克制的理由对不对」（台账里出现 deferred/pending），
不是「她说了什么」。要看原话，得在非 deep 窗口（读稿、审阅、浏览器）等她说，
或者先补 DSH 的暂存出口。

---

### 4.7 写之前的体检：`scripts/proactivity_probe.py`

只读探针，不跑 tick、不调 LLM、不写状态。五项：

| 项 | 它回答什么 | 不通过意味着 |
|---|---|---|
| 屏幕 | 前台 AX 文本多少字符 | 0 字符 = 没有眼睛，写多久都测不到 |
| 书稿 | workspace 解析 + `.deskmate/CHARACTERS.md` | 空 = 只能发现「读不通」，不能发现「和设定冲突」 |
| 专注度 | level / score / reason | deep = 她会克制，不当场说 |
| 心跳 | tick 次数 / judge 次数 / 上次跳过原因 | 0 次 = 后台 tick 没跑（sidecar 没起） |
| 台账 | status 分布 + 最近 3 条 | 有 pending = 她攒了没说 |

实测（2026-12-16，前台是 OpenCode）立刻暴露两个问题：

1. **工作区指错**：默认解析到 `~/Documents/已出版`（多书根目录）。而圣经在
   `已出版/16.夜不收/.deskmate/CHARACTERS.md`（10.8 KB，另有 TIMELINE 3.2 KB / NOTES 4.7 KB）。
   `get_bible_from_workspace` 只读 `<workspace>/.deskmate`，**指到多书根目录时永远读不到任何一本的圣经**。
   修法：`DESKMATE_WRITING_WORKSPACE=~/Documents/已出版/16.夜不收`。
2. **`tick 今日 0 次`**：lab 的 `DESKMATE_DIR` 下没有后台 tick——它活在 OpenWorker sidecar 里，
   要用生产的 `~/.deskmate` 才看得到那一份心跳。

---

### 4.8 靶子纠正：主动性不是「写稿时偷看屏幕」（2026-12-16，萧哥指出）

我上面 4.6/4.7 把主动性测成了「她在你写稿时看你的屏幕、发现了就打断」。这是错的，
不是他实际的工作方式。真实流程是：

```
写完 → 让小桔读稿（review 走 docx 正稿）→ 出建议 → 存成待改清单 → 随时可以问
```

实物证据（都在磁盘上，不是我编的）：

| 文件 | 内容 |
|---|---|
| `~/OpenWorker/7f0be02c-f30/夜不收-收官待改清单-2026-12-07.md` | 21 节 198,338 字收官后第一版；条目带归属（lit-editor / plot / 小桔）、逐字引文，还有一节「小桔不同意的一条」 |
| `~/OpenWorker/d505a55c-82e/夜不收_待改清单_2026-12-12.md` | 22.8 KB，第二十章专项；含段号口径校准、硬伤（时序打架 / 笔误自相矛盾）、结构级三条、「明确不动的」、「下周开工前要他给的」 |

所以「存起来、随时可以问」的载体是**清单文件 + 台账**，不是感知缓存。

推论（这才是该做的）：

1. **判断层不需要「看屏幕」**。她的材料是已落盘的清单，不是实时感知。
   写作时的 `focus=deep` 拦截在这里根本用不上——提建议的时机是「他坐下准备改/开口问」，
   不是「他写到一半」。
2. **主动性 = 时机到了把未修的条目摆出来**，不是发现新问题。
   发现新问题发生在读稿那一步（`deskmate/brain/review.py` + `tools/review.py`，支持直接读 docx）。
3. **可测的靶子**（不需要 Word、不需要写稿）：
   - 能不能答对：问她「第二十章时序打架有哪几条」，答案的段号与引文必须和清单逐字对得上。
   - 会不会主动提：下次开工时她先说「段 3010 停在哭上，这条你还没拍板」。
4. DSH 侧要补的不是 tick 投递，是**清单常驻**：`systemPrompt.context()` 注入未完成清单摘要 +
   一个能取全文的入口（复用 `xiaojie-recall` 那套组装期注入，零工具往返）。

一个必须记住的坑：`~/.deskmate/manuscripts/夜不收：绝命救援.json` 是 **2026-07-30 的 8 章旧版**，
而正稿 docx 是 **2026-12-07 的 21 节 198,338 字**。读稿必须走 docx 路径；
读 manuscripts json 会给出四个月前的建议。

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

---

### 4.9 主动性的定义（2026-12-16，萧哥给定，这是验收标准）

不是「定时提醒你该干活了」，是**记得你说过什么、知道你为何没动、指得出卡在哪、给得出最小一步**。

以《夜不收》为例，四层缺一不可：

| 层 | 内容 | 来源（必须可核验） |
|---|---|---|
| 承诺 | 「上周说这周要改」 | 台账 2026-12-08 note：「他 12-07 说过要自己通读一遍统一修改」 |
| 事实 | 稿子确实没动 | 正稿 docx mtime = 2026-12-07（清单第八节：本轮未修改一个字） |
| 原因 | 孩子上学、感冒没好透 | 清单头：萧盛 12-12 拍板「稿子不动，修改推到下周」 |
| 卡点 | 11 条要你先拍板，最便宜的是方也行的伤补在哪（2922 掷刀后 / 2982 问「还好吗」前 3–5 句） | 清单第七节「下周开工前要他给的」 |

少任何一层就退化：只有第一层是提醒器，加上第四层才是搭子。

**一个反例纪律**（她自己写下的）：12-08 note 明确记着「别在他开新书时硬塞，两件事分开问」——
《夜不收》和《国子监秘闻录》是两件事。她主动提的时候混在一起，就是没读自己写的话。

**判定（可核验，不靠感觉）**：四个问题她答得出三个以上，且「原因」用的是他的原话而非自己推的，
才算通过。答不出原因却来追问「你为什么没改」——那是审问，不是主动性。

---

### 4.10 承诺提醒插件 `xiaojie-writing`（2026-12-16 落地并实测通过）

按 §4.9 的四层做成 DSH 原生插件，两条通道并行：

| 通道 | 机制 | 用途 |
|---|---|---|
| 组装期上下文 | `systemPrompt.context()`（order 140，每轮重算） | 她「知道」这件事，随时答得出 |
| 主动性队列 | 挂载时写一条进 `proactive-queue.jsonl` | 她「先说一句」，由 `xiaojie-proactive` 投递 |

**代码**：`dsh-plugins/xiaojie-writing/index.js`（零第三方依赖，只用 node:fs）
**数据**：`~/.deskmate/writing/commitments.json`（承诺/原因/卡点唯一事实源，可手改）
**挂载**：`dsh-plugins/xiaojie-writing/mount.patch.yml`

三条实现纪律：

1. **原因不生成**。`reason_quote` 为空就不提原因——插件不许推测他为什么没动。
2. **不改成事实就不提**。「没动」= 正稿 mtime 不晚于承诺日；他一旦动过手，下一轮自动闭嘴。
3. **一天一次**。同一条承诺同一天只入队一次（marker 文件），重启不等于又催一遍。

#### 实测记录（2026-12-16 16:26，DSH web :18400）

插件加载：

```
[xiaojie-writing] loaded, context=370 chars
[xiaojie-writing] queued nudge: 《夜不收》你说了这周要改，还一条没动
```

她主动说的第一句（3 秒，0 次工具调用）：

> 萧哥，《夜不收》那份统一修改约的是 12-20，还剩四天，稿子从 12-07 到现在没动过。
> 11 条里最省事的一条先拍板就行：方也行的伤，是补在 2922 掷刀后一句代价预告，
> 还是 2982 问「还好吗」前 3–5 句镜头？你定了这个，剩下的我就能接着往下过。

萧哥回「我没改」之后（5 秒，0 次工具调用）：

> 萧哥，孩子上学加上感冒没好透，12-12 你自己说的是推到这周，我记着呢，不催你。
> 就是别让 12-20 这个点悄悄滑过去：方也行那处伤补在 2922 掷刀后一句代价预告，
> 还是 2982 问「还好吗」前 3–5 句镜头，你哪天顺手回一句，我这边就能接着往下过。

四层逐条对上：承诺（12-07 说、12-20 约）、事实（正稿 12-07 后没动）、
原因（他 12-12 的原话，不是反问）、卡点（11 条里的第一条）。
**关键差别**：她没有问「你为什么没改」，而是把原因说回去——这是主动性与监控的分界。

#### 连带修的两个 `xiaojie-proactive` 缺陷（本轮暴露）

1. **缺 `expire_at` 的条目永不过期**。原 `selectFresh` 只认生产者显式给的 `expire_at`；
   手写或旧格式条目没有这个字段 → 永远新鲜。改为：缺 `expire_at` 时用 `created_at + ttlS`（默认 900s）推算。
2. **挂载时对齐到文件末尾 → 静默跳过一条**。原逻辑假设「先挂插件、后写队列」，
   但组件挂载顺序不受控（本轮就是 writing 先写、proactive 后挂）。改为从 0 开始读，
   历史条目由 TTL 兜底丢弃。两条都补了测试（`dsh-plugins/xiaojie-proactive/test/index.test.js`，14 条）。
