# 主动性最小闭环 v0.3.1 · 3 天试点日志

- 开始：2026-12-19 10:12（+08）
- 状态：Day 1 进行中（试点期 3 天）
- 口径：试点期投递来源 = 手工种子承诺 9 条 + 产物检查（`/column/jc` 4 项）+ 现场
  `remember_commitment`；影子抽取 23 条只记不投（`shadow:true`）。
- 旧 P5：已通过 `~/.config/coworker/.env` 的 `DESKMATE_PROACTIVE_BACKGROUND=0` 停 judge tick。

## 试点前基线（2026-12-19 10:12:26）

- env 备份：`~/.config/coworker/.env.bak-20261219-101226`（改动仅第 9 行 1→0）
- 基线文件：`~/.cache/xiaojie-lab/muse-pilot-baseline-20261219-101226.json`
- `proactive_ledger`：1614 行
- `~/.deskmate/proactive_gaps.jsonl`：35 行（E2 候选 12 + 影子抽取 23）
- `~/.deskmate/proactive_commitments.jsonl`：9 行（手工种子）
- `proactive_heartbeat`：`last_tick_at=1797646339.236618`（10:12:19）、`ticks_today=1158`、
  `judge_calls_today=2`、`last_judge_at=1797643592.208141`
- 旧进程：openworker-server PID 75954、DSH web PID 85469

## 生产切换记录（2026-12-19 10:12）

1. 写入 kill-switch：`DESKMATE_PROACTIVE_BACKGROUND=0`，备份 `.env`。
2. SIGTERM 停旧进程（75954/85469），4 秒内退出，18565/18400 端口释放。
3. `bash scripts/xiaojie_up.sh --no-open` 启动：
   - 器官 sidecar 18093–18096 原本在线，未重启；
   - openworker-server 新 PID 47547（:18565 就绪 3s）；
   - DSH web 新 PID 47563（:18400 就绪 6s）。
4. 新 DSH 启动参数包含 `dsh-plugins/xiaojie-commitment/mount.patch.yml`；
   `xiaojie-proactive` 日志确认已加载 `muse receipts -> ~/.deskmate/proactive_muse_receipts.jsonl`。
5. kill-switch 验证：等待 68 秒（超过 30s scheduler tick × 2）后 `last_tick_at` 与基线一致、
   `ticks_today` 仍 1158、`proactive_ledger` 仍 1614 行。
6. DSH 日志有一条既有告警：`schedule` 存储版本 `stored version 2 != expected 1`（本日志中
   重启累计已出现 20 次，非本次改动引入），暂不处理。

## 试点期执行方式

- 慢循环（**云端自动，不用手动触发**）：systemd `xiaojie-muse.timer`
  （`*-*-* 08..23:20:00`）每小时 :20 拉起 `xiaojie-muse.service` →
  `scripts/proactive_muse.py run`（openworker 用户，env 带 `HOME`/`DESKMATE_DIR`/
  `PATH` 含 `/opt/xiaojie/node/bin`），日志 `~/.cache/xiaojie-lab/logs/muse-cron.log`。
  service 跑完即 `inactive` 属正常。
- 说出口：`xiaojie-dsh` 常驻，`xiaojie-proactive` 插件每 20s 读队列，投到
  `mount.patch.yml` 钉死的 `session-4faafc8d-…`。
- 额度：`daily_cap=2`（只数 `muse_gap` 回执）。用满后每小时仍跑代码复跑与台账，
  但不再入队；次日 08:20 归零。
- 并行的执行汇报（不占 Muse 额度、记账分两栏）：DSH schedule 8:30/12:30/20:30
  小红书热点扫描、21:30 数据复盘，注入 `user/message src=schedule`。
- **人只做三件事**：① 不手动补跑、不点按钮；② 看到她主动说的话就真实回应
  （尤其「你说过了」「别烦」「这不对」「你怎么知道的」）——A2/A4/A5 全靠真实反应，
  不能由开发侧代造；③ 副作用（发布/删除/付款）仍由萧哥批准。
- **每天收数**：台账 `delivered/queued/batched/deferred`、回执、会话里助手原话、
  schedule `deliveryHistory`，写进下面 Day 记录；3 天后给 A1–A6 判断。
- 想临时看门控而不投递：`python scripts/proactive_muse.py run --dry-run`
  （不抓外网、不生图、不写队列/台账）。手动补跑属诊断动作，不算试点数据。
- 首次 dry-run（10:14）：20 条候选全部被时机门控拦下（`会话刚开始/还在跑，未到空闲阈值`——
  DSH 重启后会话文件 mtime 刷新，保守等 10 分钟空闲；无写入、无外部调用）。预计 10:22 后放行。
- 每次运行后检查：
  - `proactive_ledger` 无新写入（A6，基线 1614）；
  - `~/.deskmate/proactive_gaps.jsonl` 中 delivered/queued 只来自本闭环；
  - `~/.deskmate/proactive_muse_receipts.jsonl` 有对应送达回执；
  - DSH 会话里汇报消息带可预览图片/附件（A3）。
- 不自动做：对外发布、删除、发消息、修改线上页面或用户原文件。

- 首次投递反馈（10:24）：萧哥确认 DSH 聊天里能看到该条消息与封面图（带图通道显示正常，A3 通道已验证）。
- 首次产物被否（10:27）：萧哥反馈「是略缩图，比较模型（模糊），不能直接用」——A3 未通过。
  已记反馈 `responded`（`proactive_gaps.jsonl`）。根因：512×512 分辨率过低，且 prompt 含
  标题/栏目原文，模型生成的是带乱码文字的信息图卡片（缩略图观感）。
  修正（10:29）：`imagegen.py` 默认改 `1024*1024`（qwen-image-3.0 官方 1:1 推荐尺寸）、
  prompt 改纯抽象视觉隐喻（不再把标题原文喂给模型）、加 `negative_prompt` 禁用文字/海报/卡片、
  产物缓存校验 `size` 并解析 PNG 真实宽高；旧图备份到临时目录后重做 `cover.png`
  （1024×1024，780,694B，纯抽象深蓝/暖橙，无文字）。
- 复看通过（10:33）：萧哥确认「这张能用」，已记 `adopted`，A3 修正后通过。线上页面和原文件仍未动。

## 中间生产变更：DSH 升级 0.3.0-rc.4（11:10–11:14）

- 备份：`~/.cache/xiaojie-lab/upgrade-0.3.0-rc.4-20261219-105309/`（旧 DSH 0.2.1-rc.2 安装包、
  `dsh-config.tgz`、session/storages 441M 快照、workspace 相关、`pre-switch/` 下切换前的
  profile `package.json`/`pnpm-lock.yaml`/`cordis.patch.yml`）。
- 运行时：Node `v24.24.0` 装到 `~/.local/share/xiaojie-node/v24.24.0`，`current` 软链指向它；
  `scripts/xiaojie_dsh.sh` 显式用 `XIAOJIE_NODE_BIN` 启动 DSH（默认
  `~/.local/share/xiaojie-node/current/bin/node`），不再依赖 PATH 默认的 Node 22。
- Profile 改动：
  - `@deepseek-ai/dsh-mcp-client` `0.2.1-rc.2 → 0.3.0-rc.4`，profile 内 `pnpm install` 完成；
  - `@deepseek-ai/dsh-experimental-voice-input-bundle` 从 bundles 移除：它与本地
    `dsh-plugin-voice-local` 在 single slot `conversation.input.activity` 冲突（0.3 启动报错）；
  - `dsh-experimental-agent-team-profile` 在 0.3 已退役，启动时自动从 bundles 清除；
  - 新增 `~/.dsh/profiles/xiaojie/compatibility.json`：仅对
    `dsh-plugin-voice-local@0.9.20` 在 `0.3.0-rc.4` 上做 exact-version 豁免（隔离验证通过后才加）。
- 代码改动：`dsh-plugins/xiaojie-proactive/index.js` 取 agent 从已移除的
  `ctx.agents.roots()` 改为 `ctx.agents.list()`（保留旧 API 回退）。
- 隔离验证（端口 18401、复制 profile/sessions/插件、独立队列与回执）：5 个插件与 4 个 MCP
  器官全部加载；旧 session 可读可渲染；muse 队列项成功投递到 session 并写回执，模型回复
  「收到」；`remember_commitment` 成功写入隔离台账；`/voice-local/status` 就绪且 TTS 返回
  WAV；`xiaojie-ui` 皮肤生效、浏览器控制台 0 错误。
- 生产切换（11:13:55）：仅停旧 DSH web PID 47563（2s 内退出），`openworker-server` PID 47547
  与 sidecar 18093–18096 未重启；全局 `@deepseek-ai/dsh` 升到 `0.3.0-rc.4`，新 DSH PID 63579。
- 生产验证：
  - 插件日志：`xiaojie-recall`、`xiaojie-writing`、`xiaojie-proactive`、`voice-local` 全部加载，
    无 bundle 跳过/不兼容告警；
  - 旧队列中 1 条过期 `muse_gap` 被丢弃，未重复投递；`proactive_muse_receipts.jsonl` 仍 1 行；
  - 4 个 MCP 器官（18093–18096）连接全部 ESTABLISHED；
  - 语音 `/voice-local/status` 就绪，TTS 返回 200 WAV；
  - 浏览器打开 18400：`@local/xiaojie-ui/styles.css` 生效、控制台 0 错误、旧会话历史可读；
  - `scripts/xiaojie_gate.sh --quick`：通过 19、失败 0、提示 2（既有 `cordis.patch.yml` 漂移）。
- 台账口径修正：`proactive_ledger` 1614→1615 的唯一新增是 10:57:10 的
  `autonomy:task_result:run:run-b10939f762`（source=autonomy，非 muse/DSH 写入）；试点闭环本身
  仍无 `proactive_ledger` 写入。`proactive_gaps.jsonl` 38 行 = 12 候选 + 23 影子 + 1 queued
  + 2 feedback（responded/adopted）。
- 已知未变：`schedule` 的 `stored version 2 != expected 1` 告警仍在；`dsh-plugin-voice-local
  0.9.20` 依赖 exact-version 豁免，后续升级 DSH 需重新验证。
- 回滚：停新 DSH，将备份 `dsh-0.2.1-rc.2.tgz` 解回
  `~/.npm-global/lib/node_modules/@deepseek-ai/dsh`；profile 用 `pre-switch/package.json` 与
  `pnpm-lock.yaml` 覆盖并 `pnpm install`，移除 `compatibility.json`；再按旧入口拉起。

## Day 记录（A1–A6）

| 日期 | 运行 | 候选/门控 | 投递 | 回执 | ledger 行数 | 备注 |
|---|---|---|---|---|---|---|
| 2026-12-19 | 10:14 dry-run（门控拦下 20 条）；10:23 run 1 次；15:15 搬上云；17:20 云端 timer 自动 run | 20→21 条决策，1 条投递；17:20 云端 20 条 eligible | 2（`1cdbf13c06e38e2e` 本地、`cb1508517e700787` 云端） | `muse_gap` 回执 2（10:23:05 / 17:20:07） | 1614 | 本地首版 512 被否，改 1024 抽象后萧哥确认能用；云端产物 1024×1024 / 775152B，助手消息含云端绝对路径图片 markdown（带图通道云端同样成立）；`gaps` 35→40 |
| 2026-12-20 | 待跑 | — | — | — | — | |
| 2026-12-21 | 待跑 | — | — | — | — | |

## 云端触发与去重修复（2026-12-19 17:20–17:38）

- 17:20 加 `xiaojie-muse.timer`（`*-*-* 08..23:20:00`）+ `xiaojie-muse.service`（openworker，
  env 带 `HOME`/`DESKMATE_DIR`/`PATH` 含 `/opt/xiaojie/node/bin`），日志
  `~/.cache/xiaojie-lab/logs/muse-cron.log`。首次自动触发 17:20:00，17:20:06 结束
  （`Result=success`），全链路：代码复跑 → 生图 → 写队列 → 插件投递 → 模型带图回复 → 回执。
  今日已用 2/2，18:20 起按 `daily_cap` 空转。
- **发现并修掉重复投递**：17:34 推送插件文件触发 DSH 插件重载，`offset` 归零后从队首重读，
  TTL 未过的 17:20 那条被再说一遍（`muse_gap，892s 前判定`，回执 17:34:51）。
  修复：`queue.js` 新增 `readDeliveredIds`/`receiptKey`/`filterUndelivered`，回执文件
  （`proactive_nudge_receipts.jsonl` + `proactive_muse_receipts.jsonl`）作为唯一持久事实，
  投前按 `nudge:<kind>:<created_at>` 过滤。17:37:49 重启后回执仍 3 行、队列 0 字节，未再重复。
- **同类缺口合并汇报**：`muse_loop.py` 一次只投一条代表，其余同 `check_id` 候选写 `batched`
  事件并复用 3 天冷却；代表消息带「同类缺口共 N 篇」口径；下一轮优先挑没当过代表的缺口。
  避免 11 篇缺 og 图逐篇各发一张封面。
- **承诺类 fail-closed**：`commitment_open` 只有台账显式带 `deliverable`
  （notes/checklist/cover/draft）才 eligible，其余只记账。云端 dry-run 已见 8 条
  「承诺缺 deliverable 标记：只记账，不主动投递」。
- **投递目标可钉死**：`mount.patch.yml` 配 `targetSessionId=session-4faafc8d…`；
  `index.js` 指定会话没开时退回界面当前会话（不攒到 TTL 过期）。将来「主动建议」专用窗口
  建好后只改这一行即可。
- 验证：`pytest tests/test_proactive_muse_loop.py` 25/25；`node --test test/index.test.js`
  20/20；`node --check` / `py_compile`（云端）通过。commit `35b102fc`。

## 试点边界：这轮验的是「说出口」，不是主动性系统（2026-12-19 定调）

萧哥定调：现在实验的是一个独立的、**人工驱动**的系统；主动性建议还没有系统化。
小红书运营是另一块东西，没接进来；**临时给它加 E2 检查项没有意义**——那等于再替
一个任务想好一条该说什么，还是人工驱动，只是第 5 项检查表。

现状是三条各自人工接的线，都是「人先想好说什么/什么时候说，机器照着念」：

| 线 | 想法从哪来 | 时机谁定 | 通道 |
|---|---|---|---|
| `deskmate/proactivity/muse_loop.py` | 人写 E2 检查表（`gap_checks.REGISTRY` 4 项写作营专栏）+ 人写承诺台账 | 人定 `SpeakThresholds`（2 条/天、3 天冷却、10 分钟空闲、安静时段） | `xiaojie-proactive` 队列 |
| `dsh-plugins/xiaojie-writing` | 人写 `writing/commitments.json`；`buildNudgeItem` 写死输出模板「下面四层都要说到、缺一不可：承诺／事实／原因／卡点」 | 人写 `remind_from`/`due` + 每日 marker 文件 | 直接 `appendFileSync` 到同一队列，**绕过全部门控** |
| DSH `schedule`（小红书运营） | 人写整段 prompt（含切入点建议、问他要不要删） | 人写 rrule 8:30/12:30/20:30/21:30 | 注入 `user/message src=schedule` |

**这轮真正的资产**（任务无关）：`xiaojie-proactive` 队列 + 回执 + 去重 +
`SpeakThresholds` 统一门控 + 台账。即「说出口」这一层。

**缺的是想法产生层**：任务执行时 LLM 自己冒出的判断（「养老这条连续两轮在榜你没圈题」、
「曝光高互动低是壳不行」、「稿子卡在方也行的伤那一步」）目前只活在会话上下文里，
任务结束就没了——不落盘、不带证据、不进复跑、不受统一门控。系统化 = 让所有任务把
「我想说的」写成带证据、带来源任务、带产物类型的候选，进同一个池，再接统一复跑与
门控，最后由现有队列说出口；检查表降格为可选验证器，不是想法来源。红线不变：
副作用（发布/删除/付款）永远人批准，A 级产物只落本地，复跑 fail-closed。

**本轮动作**：试点按原样跑完 3 天收「说出口」层数据；**不再加 E2 检查项**，
小红书不临时接入。A1–A6 这张表不能当作「主动性系统已完成」的证据。

## 回滚

- 恢复旧 P5：改回 `DESKMATE_PROACTIVE_BACKGROUND=1` 并重启 openworker-server
  （备份：`~/.config/coworker/.env.bak-20261219-101226`）。
- 停新闭环：`sudo systemctl stop xiaojie-muse.timer`（并 `disable` 防开机自启）；
  已入队未送达项由 TTL 自然过期。
