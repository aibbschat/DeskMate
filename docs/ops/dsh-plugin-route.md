# 换个角度：从"整条线迁移"到"插件位接入"

日期：2026-12-16
状态：**探索结论 + 可跑原型**，未改动任何 profile 本体

> 本文是「为什么这么接」的判断记录。**执行口径见 `docs/小桔迁移DSH工程计划_2026-12-16.md`**，
> 进度与验收只看那份，本文不追加结论。

---

## 0. 一句话

上次 kill criteria 否掉的是「**整条线迁到 DSH 替代现有载体**」，这个结论仍然成立；
但那次测试测的是「模型 + 工具」形状的任务（审校、多工具），而那恰恰是 DSH 相对 OpenWorker
**没有结构性优势**的形状。

小桔真正的差异化能力——**人格、记忆、关系、主动性**——在 DSH 里不是工具位，是
**prompt 组装位 / UI 位 / 策略位**。用 MCP 接它们，等于把上下文硬做成工具，必然一轮一往返。
这就是 28 次调用砍不下来的机制原因，也是这次换角度要验证的东西。

---

## 1. 框架对比（实测口径）

### 1.1 DSH 的扩展面

`dsh --profile xiaojie --dump-config` 实测：

| 指标 | 数值 |
|---|---|
| 组合后的插件条目 | 1,252 行 YAML |
| **不同插件包** | **199** |
| 配置层 | bundle → profile → home → CLI patch（4 层，后者覆盖前者） |
| 每层可替换对象 | 见下表 |

按层归类（取自 199 个包名）：

| 层面 | DSH | OpenWorker 现状 |
|---|---|---|
| 模型路由 | `llm` `llm-retry` `llm-pi-ai` `llm-deepseek-api-key` `agent-default-model` | Python 代码里分支 |
| 存储 | `storage` `storage-json` `storage-domain` `session-persistence-jsonl` `session-query-sqlite` `spill-local/policy` | 直接调 sqlite / 文件 |
| 上下文治理 | `compaction-basic` `compaction-image-offload` `compaction-tool-result-pruner` `session-checkpoint-policy` `token-meter` | 分散在 memory 模块 |
| 沙箱 / 审批 | `sandbox-local` `sandbox-policy` `fs-sandbox` `bash-sandbox` `user-approval` `authorization` `permission-presets` | 单一实现 |
| **prompt 组装** | `system-prompt` `persona` `agent-instructions` `time-context` `skill` | **无此层**（拼字符串） |
| 工具 | ~20 个 `tool-*` + `mcp-client` | MCP（唯一扩展维，70 个工具） |
| **UI** | **~50 个 `client-ui-*`**（每个面板都是插件） | 前端整体一个应用 |
| 遥测 | `otel` `session-telemetry-otel` `product-telemetry-otel` | 无 |
| 插件系统自身 | `plugin-manager` `plugin-market` `plugin-inventory` `hmr` | 无 |

### 1.2 判断

**框架先进性：DSH 明显更先进；可扩展性：不在一个量级。**

理由不是"插件数量多"，而是**扩展维数**：

- OpenWorker 的扩展 = MCP 工具。一件事只有在"模型需要主动调用一个函数"时才可插。
- DSH 的扩展 = 注册表。`system-prompt` 暴露 `section()` / `context()` / `tools()` / `variable()`，
  每个都有稳定 order 常量（`DEPLOYMENT_PERSONA_PREFIX = 0`、`MCP_SERVERS = 3100`、`DEPLOYMENT_PERSONA_SUFFIX = 10200`…），
  外加 `system-prompt/assemble` **waterfall 事件**可在组装期接管。
  UI、压缩、沙箱、审批、遥测各有 service 与插件位。

代价（必须一起说）：

- 插件是 **JS/TS + cordis**。Python 资产不能直接变成插件，只能当后端服务/子进程。
- 199 个插件意味着**配置面巨大**：`--dump-config-schema` 885 KB。排障需要读组合后的整棵树。
- 生态还在 rc 阶段（`0.2.1-rc.2`），插件市场是本地示例索引。

---

## 2. 上次为什么失败：接错层，不是载体不行

上次两条判据测的都是同一形状：

| 判据 | 任务形状 | DSH 表现 | 结构性解释 |
|---|---|---|---|
| A 多工具轮数 | 模型自己规划该调哪个工具 | 298s / 28 次调用（20 个含工具 step） | 规划 + 每次工具往返都是一轮 |
| B 黄金闭环 wall clock | 一次审校调用 | 188s vs CLI 164s | 1–2 轮的任务里 DSH 只多了规划开销 |

这两个任务**本来就没有"插件位"可用武之地**：审校是工具，多工具任务也是工具。
DSH 在这里不比 OpenWorker 强，正如 OpenWorker 也不比一个 plain API 调用强。

而小桔的核心能力恰好相反：

| 能力 | 形状 | 放进 MCP 的后果 |
|---|---|---|
| 记忆召回 | **上下文**（每轮都可能需要） | 模型要"决定查不查"→ 一次往返；不查就丢记忆 |
| 人格 / 关系状态 | **上下文**（常驻） | 只能靠系统提示拼字符串，或每次工具查 |
| 主动性策略 | **策略**（何时开口） | 工具无法表达"不说话" |
| 日记 / 成长面板 | **UI** | 工具无法渲染 |
| 审校、读章 | **工具** | 合适，MCP 就是对的 |

一句话：**上次用工具接口去接上下文能力，接口错配，所以慢。**

---

## 3. 原型实证：记忆在组装期注入，零工具往返

### 3.1 插件

`dsh-plugins/xiaojie-recall/index.js`（约 120 行，零第三方依赖）：

- `inject = ["systemPrompt"]`
- `apply()` 里 `ctx.effect(() => ctx.systemPrompt.context({ name: "xiaojie:memory-context", order: 150, text: () => buildContext(config), required: true }))`
- 数据源只读本机真相源：
  - `~/.deskmate/deskmate.db` 的 `json_blobs.growth`（Node 22 内置 `node:sqlite`）
  - `~/.deskmate/diary/<今天>.md` 的正文开头
- 注册走 `ctx.effect`，**可随卸载撤销**（HMR / 动态启停），不是一次性挂死

挂载方式：独立 patch，不改 profile 本体。

```yaml
# dsh-plugins/xiaojie-recall/mount.patch.yml
- insert:
    - id: xiaojie-recall
      name: './index.js'
      config: { diaryChars: 600, order: 150, sentinelValue: XJ-K7Q2M9 }
```

### 3.2 验证方法（可复现）

单靠"答对成长等级"不够严——模型理论上可以用 fs/bash 去读同一个库。
所以注入了一个**只存在于本轮 prompt 的暗号** `XJ-K7Q2M9`，任何文件、任何工具都读不到。

```bash
export XIAOJIE_LLM_API_KEY=…            # 运行时注入，不落盘
dsh --profile xiaojie-headless \
  --patch ~/.dsh/profiles/xiaojie-headless/generated.model.patch.yml \
  --patch ./dsh-plugins/xiaojie-recall/mount.patch.yml \
  "回答三项，用顿号分隔：本轮暗号、我的成长等级、你对我的亲密度。不要解释。"
```

实测输出：

```
[xiaojie-recall] loaded, context=512 chars
XJ-K7Q2M9、Lv.12、100
```

- 暗号命中 ⇒ 事实**只可能**来自组装期注入
- `Lv.12 / 100` 与 `deskmate.db` 的 growth blob 一致（真实值，非模型编造）
- 一次回答，**0 次工具调用**（三个 MCP server 当时全部 DOWN，仍答对）

### 3.3 成本对比

| 路线 | 每轮固定成本 | 每次召回成本 | 往返 |
|---|---|---|---|
| 记忆做成 MCP 工具 | 工具 schema 常驻：`brain-review` 2 个工具 = **1,168 字符**；若接全部 70 个器官，量级 **≈ 3–4 万字符/轮** | 一次调用 + 结果 | **1–2 轮** |
| 记忆做成 prompt provider | 只有召回内容：实测 **512 字符**（≈300 token），无记忆时 **0** | 0 | **0 轮** |

这不是"省一点"，是**固定税 vs 按需**的区别。

### 3.4 已知缺陷（不粉饰）

直接 `dsh --profile xiaojie-headless` 启动时，全局 `~/.dsh/AGENTS.md`（「二蛋」人格）仍会被注入——
本次运行的 reasoning 里就出现了「AGENTS.md 说用户名字是"二蛋"」。
插件解决的是**记忆**，不解决**人格隔离**；后者仍只由 `scripts/run_xiaojie_dsh.sh` 的影子 `DSH_HOME` 保证。

---

## 4. 新评估口径（替代 wall clock）

上次的 kill criteria 对"载体整迁"有效，对"部分能力换接口"不适用。
新的四条判据，全部可机械验证：

| 判据 | 阈值 | 本次实测 |
|---|---|---|
| **A 能力增量**：插件位能拿到 MCP 拿不到的东西（组装期上下文） | 必须存在 | ✅ 暗号命中，0 往返 |
| **B 无固定税**：注入内容按需、可裁剪 | 记忆为空 ⇒ 注入 0 字符 | ✅ 空库返回 `""`（有测试） |
| **C 可回退**：移除插件不改 profile 本体 | 删一个 patch 条目即恢复 | ✅ 独立 `mount.patch.yml` |
| **D 零重写**：Python 资产不改 | 0 行 Python 改动 | ✅ 只读 DB/文件 |

不满足的就不做——这条边界比上次更清楚，因为它约束的是"每加一个插件都要能算清账"。

---

## 5. 迁移分类：什么去哪一层

| 能力 | 落点 | 理由 | 状态 |
|---|---|---|---|
| 读章、审校 | **MCP 工具** | 模型需要主动调用的工具形状 | 已接（`brain-review` 进内建 MCP + DSH mcp-client） |
| 记忆召回、关系状态 | **prompt `context()`** | 每轮可能需要，不能靠模型决定 | ✅ 原型验证 |
| 人格 / 语气 | **prompt `section()`**（`persona` 位） | 常驻、单一源（`persona.py` 生成） | 已有 overlay，未做成插件 |
| 主动性策略（何时说/闭嘴） | **策略插件**（审批位或调度位） | "不说话"无法用工具表达 | 未做 |
| 日记 / 成长 / 主动性卡片 | **`client-ui-*`** | 工具不能渲染 | 未做 |
| 成长/日记数据 | **`storage` 插件** | `node:sqlite` 可直读 `deskmate.db` | 可选 |

**原则**：Python 脑核保持为「本地器官后端」，DSH 侧只写薄插件做接线。
不重写 Python，也不把 Python 逻辑搬进 JS。

---

## 6. 结论与建议

1. **框架判断**：DSH 更先进、扩展性高一个量级，代价是 JS-only 插件 + 巨大配置面 + rc 阶段生态。
2. **上次结论不需要推翻**：整条线替代现有载体仍然不划算（wall clock 与轮数都不占优）。
3. **新的可行路径已证实**：把"上下文类"能力从 MCP 工具改成 prompt 插件位，**0 往返、按需、可回退、零重写**。
4. **建议的下一步**（按性价比排）：
   - ~~记忆插件~~ **已被主动性取代为第一优先级**：主动性才是迁移的理由，记忆走 MCP 也能用。
     记忆原型保持不动，不提升为发布件。
   - **主动性闭环已验证**（2026-12-16）：Python 队列 → `inject` 要点 + `followup` 触发 → 聊天框里
     小桔主动说一句。单段式会被模型当成任务去执行（5+ 工具调用、未完成），两段式 3 秒 0 工具。
     详见 `docs/ops/proactive-loop-verification.md`。
   - 待做：client 插件把「收到执行请求」换成主动性样式；无人值守的未读设计；接上
     `deskmate/proactivity` 的 tick 判断。
   - 同法做 `persona` 插件，把 `persona.py` 的产物变成插件配置，彻底摆脱 `cordis.patch.yml` 手写。
   - **不启动** Phase 3 的圆桌/专家大规模迁移，也不做 Phase 4 壳瘦身。

---

## 7. 复现清单

```bash
# 单测（4 条：注入内容 / 空库 / 关日记 / ctx.effect 可撤销）
cd dsh-plugins/xiaojie-recall && node --test test/index.test.js

# 端到端（需要 XIAOJIE_LLM_API_KEY 与 generated.model.patch.yml）
dsh --profile xiaojie-headless \
  --patch ~/.dsh/profiles/xiaojie-headless/generated.model.patch.yml \
  --patch ./dsh-plugins/xiaojie-recall/mount.patch.yml \
  "回答三项，用顿号分隔：本轮暗号、我的成长等级、你对我的亲密度。不要解释。"
# 期望：XJ-K7Q2M9、Lv.12、100
```

5. **判断层已接上（2026-12-16）**：`scripts/proactivity_bridge.py` 跑一次真正的 `deskmate/proactivity`
   tick，只在 `action=suggest` 时往 DSH 队列写一行。实测两次：无矛盾 → `no_action`（理由「专注度高，
   应克制」）；张三年龄前后矛盾 → `suggest`（0.98）→ 聊天框里小桔说了出来。
   判断层逻辑**一行没改**，只是补了推理模型空返回的重试。
   还差：调度节奏、无人值守未读。详见 `docs/ops/proactive-loop-verification.md` §4.5。

6. **调度已接上真实感知（2026-12-16 晚）**：不另起循环——`coworker/server/manager.py` 的
   scheduler 本来就有 30s 一跳的 proactive tick（90 秒让路、心跳落盘、异常隔离）；
   在同一次判定后多推一条进 DSH 队列即可。搬运逻辑抽到 `deskmate/proactivity/dsh_queue.py`
   （判断层逻辑一行没改），队列项带 `expire_at`（默认 15 分钟），插件侧过期不投、
   一次只投一条、无 session 时摘掉过期项。
   **验证窗口修正**：不跑一晚——夜里是静默期、也没有活动信号；有效窗口是写书的那两小时。
   判据：≤3 条/天、每条能指依据、≥1 条非投喂、0 次工具调用、静默理由说得通。
