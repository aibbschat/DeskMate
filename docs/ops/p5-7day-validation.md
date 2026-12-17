# P5 主动性转向 · 7 天实测台账（B1–B5）

> 判据原文见 `docs/小桔迁移DSH工程计划_2026-12-16.md` §1.4 B1–B5 与 §4 P5。
> 本文件只做一件事：把「连续 7 天、逐条核对」落到每天一行上，**不提前判通过**。

## 口径（不要挪日期）

- **窗口**：Day 1 = **2026-12-18**，Day 7 = 2026-12-24。
- **不计入**：12-16（基线日，也是刷屏事故日，台账 59 条）、12-17（排障/调参日）。
  窗口重置依据：计划 §4「P5 事故与修复（2026-12-17 早，7 天窗口重置）」。
- **退出判据**：B1–B5 五条全过才算 P5 收口；任一条不过就停，不上 UI、不扩场景。
- **B1 与配额口径（2026-12-17 晚修正，Day 1 起生效）**：只统计「真正送达」——
  台账 `delivered_at` 当天的送达行（`deskmate_suggestion`），按 `(kind, 正文)` 去重；
  `cloud_audit` 的 pending 判定行不再计入（之前同一条建议落 pending + delivered 两行，
  B1 被多算未送达项、每日总额配额 3 条实际最多只说出 2 条）。`commitment_nudge`
  （xiaojie-writing 直投队列、不走台账）由 `xiaojie-proactive` 送达后写
  `~/.deskmate/proactive_nudge_receipts.jsonl`，按 task 侧单列计入 B1/配额；
  `task_result / task_anomaly / memory_write_error` 是遥测，不计。

| # | 判据 | 怎么核 | 谁判 |
|---|---|---|---|
| B1 | 主动提的事 ≥50% 不是任务 | `proactivity_daily.py` 的 `suggestion_counts`（task/human/other） | 机械 |
| B2 | 每条指得出依据，且不是当前对话里说过的 | 台账 `proactive_ledger.evidence` 非空 + 能对上源（memory_chunks / intents / loved_entries / known_persons） | 机械 + 抽查 |
| B3 | 至少 1 条「用户自己都没想起来」（日子/关系/旧事） | 萧哥确认「这条我没提过」 | 人 |
| B4 | 不打开功能面板，在日常对话里就遇到 | DSH 会话流里出现（不在通知中心） | 查会话日志 |
| B5 | 被问「你怎么知道」时说得出具体来源 | 抽查 3 条 | 人 |

## 每日一条命令

```bash
cd ~/workspace/openworker-brain
.venv/bin/python scripts/proactivity_daily.py --date YYYY-MM-DD --json \
  > ~/.deskmate/p5-validation/YYYY-MM-DD.json
```

快照放 `~/.deskmate/p5-validation/` 而不是入库：里面是台账原文（含个人信息），
仓库里只留这张汇总表。

（文本版不加 `--json`，用于肉眼读直方图与「[说了]」逐条依据。）

### 定时采集（2026-12-17 首次补上；当晚按「23:55 电脑早关机」修正）

- **主路径：开机时采上一天**。`scripts/xiaojie_up.sh` 在启动 `openworker-server`
  **之前**调 `scripts/p5_snapshot.py`（顺序不能反！）。关机/重启不会清心跳文件，
  `~/.deskmate/proactive_heartbeat.json` 里还留着上一个活跃日的 tick/judge；
  server 一 tick 就会把日期翻到今天，昨天的计数归零。关机后的时段本来就没有
  新 tick，所以前一晚关机前的心跳就是那一天的终值。
- **兜底：OpenCode 定时任务每小时 :55**（Asia/Shanghai）再刷一次当天快照，覆盖
  「不关机/熬夜跨零点」的场景；命令不带 `--end`（脚本自己看心跳日期）：
  ```bash
  cd ~/workspace/openworker-brain && .venv/bin/python scripts/p5_snapshot.py
  ```
- **口径**：`p5_snapshot.py` 默认采到「心跳最后活跃日与昨天里较晚的那个」，窗口内
  缺失日期补写；已有快照不覆盖，**只有心跳仍停留在那天（未定稿）或 `--force` 才重写**。
  只读、不调 LLM。
- **限制（诚实记）**：心跳只有「当天」一份。如果电脑睡眠过夜（没关机、进程没重启），
  唤醒后 server 先 tick 把日期翻新，就没法再定稿昨天——只能吃最后一次 :55 兜底
  快照（会缺睡前的尾巴），tick/judge 可能偏小；台账与人的触发源不受影响，可补全。
  真正关机再开机（走 `小桔.command` / `xiaojie_up.sh`）是准的。
- 定时任务 id：`aut_28400b3d70019WHRN2VOHeEE4K`（OpenCode automation，表在
  `~/.local/share/opencode/opencode.db`；2026-12-17 核对 `status=active`、
  `trigger={"type":"cron","cron":"55 * * * *","tz":"Asia/Shanghai"}`）。要停就
  pause，别删脚本；`xiaojie_up.sh` 那条不依赖它。

### 服务拉起：别再被父进程连坐（2026-12-17 晚）

- 事故：`openworker-server` 08:22 是从 OpenCode 的 shell 里起的（OpenCode
  `opencode-cli serve --service` 07:57:58 启动）→ 14:19 用户退出 OpenCode，
  SIGTERM 顺着子进程一起收走 → 主动 tick 停了 5 小时；聊天走 DSH（独立进程）
  不受影响。`nohup` 只挡 SIGHUP，挡不住父进程/进程组被杀。
- 修法：`scripts/xiaojie_detach.py <logfile> -- <cmd…>` 用 `start_new_session=True`
  拉起（macOS 没有 setsid 命令）；`xiaojie_up.sh` 起 openworker-server 与 DSH web
  都改走它。验证：重启后两进程 `PPID=1 / PGID=PID`（各自独立会话/进程组），
  tick 19:37:57 恢复。
- DSH 的 token URL 每次重启都会变（`~/.cache/xiaojie-lab/logs/dsh-web.log` 里每条
  `dsh web: http://127.0.0.1:18400/?token=…` 都不同）。旧标签页不能靠刷新复用，
  重新打开 `xiaojie_up.sh` 输出的最新地址（也写在 `~/.cache/xiaojie-lab/dsh-url.txt`）
  即可，或从日志取最后一条。
- `xiaojie_up.sh` 原先在端口就绪后立刻 `grep` 日志，race 时抓到上一次残留 token
  （12-17 21:00 实测打印了旧地址）；已改为启动前记日志字节偏移、只读本次新写入的部分，
  重启实测打印地址与日志末条一致。

## 台账

| 日期 | 角色 | task / human / other | 非任务占比 | said | judge 解析失败 | B1 | B2 | B3 | B4 | B5 | 备注 |
|---|---|---|---|---|---:|---:|---|---|---|---|---|---|
| 12-16 | 基线·事故日 | 1 / 41 / 15 | 98% | 39 | 0 | ✗ 不计 | — | — | — | — | 刷屏事故：台账 59 条（拟当日 55→59），`old_story_recall` 22 / `generic` 14 / `self_expression` 13 / `relationship_recall` 6 |
| 12-17 | 排障·调参日 | 0 / 5 / 0 | 100% | 5 | **19** | ✗ 不计 | ✓ evidence 全有 | — | — | — | 08:23 配额修复；08:23 后 0 条主动建议（134 次 P5 配额跳过、10 次 B1 任务配额跳过；截至 21:00）。**主动 tick 只跑到 14:19**：14:19:30 openworker-server 收到 SIGTERM 干净退出（同一时刻 OpenCode 日志 `shutdown started signal=SIGTERM role=cli` 06:19:30.920Z，差 78ms——很可能是同一次外部终止/同进程组连坐）；**DSH 聊天不受影响**（session 证据：16:58–17:35 还有 5 轮正常对话）。19:15 重新拉起（tick 19:17:50 恢复）。台账 11 条 = 8 条建议相关（5 条 delivered + 3 条 pending：2 条 old_story 重复判定 + 1 条未送达 task_reminder）+ 3 条 `task_result`（09:54/10:43/13:53，不算主动建议）。10:37 的 judge 重试修复当时未加载（进程 08:22:37 启动），19:15 重启后才生效。**口径修正后**：5 条 delivered 全 human（原 1/7/0=88% 是多算了 3 条 pending）；另有 1 条 `commitment_nudge` 早间实际送达但当时未写回执（若计入则 task 1/human 5=83%，Day 1 起由回执计入） |
| 12-18 | Day 1 | | | | | | | | | | |
| 12-19 | Day 2 | | | | | | | | | | |
| 12-20 | Day 3 | | | | | | | | | | |
| 12-21 | Day 4 | | | | | | | | | | |
| 12-22 | Day 5 | | | | | | | | | | |
| 12-23 | Day 6 | | | | | | | | | | |
| 12-24 | Day 7 | | | | | | | | | | |

### B1/配额口径修正（2026-12-17 晚，Day 1 前最后一处调参）

12-17 试跑复盘发现日报 `[B1 配比] task 1 / human 7 / other 0（88%）` 与配额都在按
**台账行数**计数，而不是按「真正说出口」：
- 一条 `SUGGEST` 会落两行：`cloud_audit` 的 pending 判定行 + `deskmate_suggestion`
  的 delivered 送达凭证；08:23 前当天 8 行里只有 5 条 delivered，3 条 pending 中有
  2 条是重复判定、1 条 `task_reminder` 从未送达（dsh-web.log 无投递）。
- `proactive_daily_cap_reason` 用同一计数做每日总额 3 条闸门：新一天一条建议生出
  两行，最多只会说出 2 条；未送达 pending 也占额度。
- `commitment_nudge` 由 `xiaojie-writing` 直投队列、不进台账，B1 漏算。

**修法**（`deskmate/proactivity/human_triggers.py` + `scripts/proactivity_daily.py` +
`dsh-plugins/xiaojie-proactive/index.js`）：
- 新增唯一只读入口 `today_delivered_suggestions()`：只取 `substr(delivered_at,1,10)=当天`
  的台账送达行，按 `(kind, 正文)` 去重；`pending` 判定行不计数、不占配额。
- `today_suggestion_kind_counts()` / `today_suggestion_counts()` / 日报 `said` 全部改走它；
  `task_daily_cap_reason` / `proactive_daily_cap_reason` 自动只数已送达。
- `commitment_nudge` 归 task 侧；`xiaojie-proactive` 在 `agent.followup()` 成功后
  追加 `~/.deskmate/proactive_nudge_receipts.jsonl` 送达回执（队列里攒着没说不算），
  `today_delivered_suggestions()` 把回执一起并入（`来源=xiaojie-proactive`）。
- 单测：`tests/test_human_triggers.py` 新增 pending 不计/内容去重/nudge 回执三例；
  `dsh-plugins/xiaojie-proactive/test/index.test.js` 新增回执本地时间与只写 nudge 一例。

**12-17 重算**：新口径下 5 条送达全为 human（100%）；另有 1 条早间
`commitment_nudge` 实际送达但当时没有回执代码，若计入为 task 1 / human 5（83%）。
Day 1 起回执正常落盘。待确认：`proactivity_daily.py` 现在 `[说了]` 只列 delivered
（pending 判定行不再显示，台账仍保留作证据）。

## 12-17 下午沉默复盘：主动性的节奏缺口（2026-12-17 晚记录，冻结期不改）

**现象**：12-17 早上看到几条主动消息后，下午到晚上一直没有再出现提醒。

**当日事实（回代码/台账/心跳）**：
- 08:11:12–08:22:02 送达 5 条（全 human：`self_expression` 3 + `old_story_recall` 2），
  另有 1 条 `commitment_nudge` 实际送达，全部集中在 11 分钟内。
- 08:23:41 提交 `09982a7f`，为 12-16 刷屏事故（台账 59 条）加了每日硬配额：
  总额 3 / 人的触发源合计 2 / 同 kind 1 / `self_expression` 1 / 任务类 1。
  早上已说 5 条，当天剩余时间额度锁死：截至 21:00，心跳里 `P5 配额` 拦截 135 次、
  `B1 任务配额` 拦截 10 次。判断层在 08:23 后仍有 `should_act` 判定，但全被机械闸拦下。
- 14:19:30–19:15 `openworker-server` 被同组退出带走，主动 tick 停了 5 小时（已由
  `xiaojie_detach.py` 修）；19:15 拉起后配额仍然锁死，晚上同样无输出。
- 今晚 B1 口径修复后只计送达为 5 条，仍大于总额 3，12-17 当天不会再放行；
  12-18（Day 1）零点配额才重置。

**设计判断（不是单个 bug）**：
1. 旧小桔本就没有设计真正的主动陪伴（以定时任务 + 工作提醒/通知为主）；P5 是第一次
   认真补：人的触发源 + 两段式投递 + 证据 + B1–B5，但当前结构仍是「事件触发 → 候选线索
   → judge 闸门 → 硬配额 → 队列」，不是「她会自己时不时想起点事」的主动循环。
2. 配额只按**天**计、先到先得：没有日内分时段额度、最小间隔或预留位。触发令人触发
   早上集中出现时，一天额度几分钟就用完，下午晚上零输出；即使没有 12-17 的 5 条，
   正常 Day 1 也完全可能 3 条全在早上。
3. 触发源有限且偏静态：日子、关系、旧事（active intent + 旧日记轮换）、情绪 pending、
   写作承诺、桌面/剪贴板变化；P5.5 停了「看世界→观察→世界观」链。`xiaojie-recall`
   只在聊天时注入上下文，她不能在主动侧去检索记忆。
4. 「不打扰」是刻意规则：深专注、用户不在桌前、上下文未变化都会跳过；投递还要求
   DSH 有活会话（队列 TTL 900s / nudge 12h，过期丢弃，不补发）。下午用户深度改稿时，
   即使配额没锁，这些规则也会让她保持安静。

**结论与决定（萧哥 12-17 晚）**：
- 12-17 下午沉默的主因是早上额度打满 + 进程断了 5 小时，不等于她下午完全没想法；
  但「主动性只有触发源 + 防刷屏配额，缺全天节奏和主动回忆」是真缺口。
- **7 天实测冻结期内不改行为代码**，不加重试/补发/配额调整。只把「送达时段分布」
  作为观察项：用现有台账 `proactive_ledger.delivered_at` 看每天几条、集中在上午/下午/
  晚上，判断节奏缺口在 Day 1 起是否复现（无需新增插件）。
- **7 天实测结束、冻结解除后按顺序考虑**：
  1. 日内节奏：分时段额度/预留位、最小间隔、同 kind 冷却，替代全天总额先到先得；
  2. 产品取舍：深度写作时是「完全不说」，还是允许「安静留话」（不弹窗/不打断，
     开聊时进入上下文）——需萧哥拍板；
  3. 再扩触发源/主动记忆召回，而不是在冻结期内临时加。

## 12-17 实测发现（会在窗口内污染数据，已修）

`proactivity_daily.py --date 2026-12-17` 当天累计打出 **19 次** `无法解析 LLM 响应`（截至 19:17，judge 152 次 ≈ 12.5%）：上午 10:35 看是 8 次/82 次，下午又多了 11 次。

- 成因：P5 给 judge 输出加了 `evidence` 字段，回复变长 → `max_tokens=1000` 被截断 →
  括号不闭合 → `_parse_judgment` 判 `parse_error`；而「空返回」那条已有加大预算重试，
  截断这条没有，于是整次判断白丢。
- 修法（2026-12-17 10:37 提交）：`judge_proactive_action` 解析失败时按 4000 预算重试一次；
  仍失败才算真失败。`tests/test_judge_parse_retry.py` 三例覆盖（截断→重试成功 / 重试仍失败 / 正常不重试）。
- **生效时点**：当时在跑的 openworker-server 是 08:22:37 起的（PID 70467），没加载这个改动；
  14:19:30 它退出后也没人再拉，直到 19:15 重启（PID 46107）才真正跑上新代码。
  所以「重试是否把失败率压下来」要看 12-18 起的数据。

## 当前状态

**未到退出判据**：窗口尚未开始（Day 1 = 12-18），Day 1–7 的数据一行都还没有。
