# P5 主动性转向 · 7 天实测台账（B1–B5）

> 判据原文见 `docs/小桔迁移DSH工程计划_2026-12-16.md` §1.4 B1–B5 与 §4 P5。
> 本文件只做一件事：把「连续 7 天、逐条核对」落到每天一行上，**不提前判通过**。

## 口径（不要挪日期）

- **窗口**：Day 1 = **2026-12-18**，Day 7 = 2026-12-24。
- **不计入**：12-16（基线日，也是刷屏事故日，台账 59 条）、12-17（排障/调参日）。
  窗口重置依据：计划 §4「P5 事故与修复（2026-12-17 早，7 天窗口重置）」。
- **退出判据**：B1–B5 五条全过才算 P5 收口；任一条不过就停，不上 UI、不扩场景。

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

### 定时采集（2026-12-17 补上）

- `scripts/p5_snapshot.py` 扫窗口逐天补缺失快照（已有文件不覆盖，`--force` 才重写），
  只读、不调 LLM。定时任务每天 23:55（Asia/Shanghai）跑一次：
  ```bash
  cd ~/workspace/openworker-brain && .venv/bin/python scripts/p5_snapshot.py --end "$(date +%F)"
  ```
- 心跳 JSON 里 tick/judge 只有「当天」一份，隔天会被覆盖：所以补采只能补台账原文与
  人的触发源，**tick/judge 必须在当天 23:55 的快照里**。漏跑那天的 heartbeat 记 0，
  台账/B1 仍有效（分母是台账条目）。
- `scripts/xiaojie_up.sh` 每次拉起也顺手补一遍（默认只补到**昨天**，不会生成今天
  的半截快照挡住 23:55 的正式快照）；本机由 OpenCode 定时任务执行 23:55 那条。
  定时任务挂在 OpenCode 里，电脑关机/OpenCode 没开时不会触发——下次拉起或下次
  定时任务会补上缺的日期（心跳除外）。
- 定时任务 id：`aut_281e62f16001j64E91UztIT45d`（OpenCode 的 automation，存在
  `~/.local/share/opencode/opencode.db` 的 `automation` 表；2026-12-17 核对：
  `status=active`、`trigger={"type":"cron","cron":"55 23 * * *","tz":"Asia/Shanghai"}`、
  `next_due_at` = 2026-12-17 23:55、`run_count=0`）。要停就把它改成 paused，别删脚本。

### 服务拉起：别再被父进程连坐（2026-12-17 晚）

- 事故：`openworker-server` 08:22 是从 OpenCode 的 shell 里起的（OpenCode
  `opencode-cli serve --service` 07:57:58 启动）→ 14:19 用户退出 OpenCode，
  SIGTERM 顺着子进程一起收走 → 主动 tick 停了 5 小时；聊天走 DSH（独立进程）
  不受影响。`nohup` 只挡 SIGHUP，挡不住父进程/进程组被杀。
- 修法：`scripts/xiaojie_detach.py <logfile> -- <cmd…>` 用 `start_new_session=True`
  拉起（macOS 没有 setsid 命令）；`xiaojie_up.sh` 起 openworker-server 与 DSH web
  都改走它。验证：重启后两进程 `PPID=1 / PGID=PID`（各自独立会话/进程组），
  tick 19:37:57 恢复。
- DSH 的 token URL 不随重启变（仍是 `http://127.0.0.1:18400/?token=Wrj4…`），
  旧标签页刷新即可。

## 台账

| 日期 | 角色 | task / human / other | 非任务占比 | said | judge 解析失败 | B1 | B2 | B3 | B4 | B5 | 备注 |
|---|---|---|---|---|---:|---:|---|---|---|---|---|---|
| 12-16 | 基线·事故日 | 1 / 41 / 15 | 98% | 39 | 0 | ✗ 不计 | — | — | — | — | 刷屏事故：台账 59 条（拟当日 55→59），`old_story_recall` 22 / `generic` 14 / `self_expression` 13 / `relationship_recall` 6 |
| 12-17 | 排障·调参日 | 1 / 7 / 0 | 88% | 5 | **19** | ✗ 不计 | ✓ evidence 全有 | — | — | — | 08:23 配额修复；08:23 后 0 条主动建议（91 次 P5 配额跳过、10 次 B1 任务配额跳过）。**主动 tick 只跑到 14:19**：14:19:30 openworker-server 收到 SIGTERM 干净退出（同一时刻 OpenCode 日志 `shutdown started signal=SIGTERM role=cli` 06:19:30.920Z，差 78ms——很可能是同一次外部终止/同进程组连坐）；**DSH 聊天不受影响**（session 证据：16:58–17:35 还有 5 轮正常对话）。19:15 重新拉起（tick 19:17:50 恢复）。台账 11 条 = 8 条主动建议（含 2 对重复）+ 3 条 `task_result`（09:54/10:43/13:53，不算主动建议）。10:37 的 judge 重试修复当时未加载（进程 08:22:37 启动），19:15 重启后才生效 |
| 12-18 | Day 1 | | | | | | | | | | |
| 12-19 | Day 2 | | | | | | | | | | |
| 12-20 | Day 3 | | | | | | | | | | |
| 12-21 | Day 4 | | | | | | | | | | |
| 12-22 | Day 5 | | | | | | | | | | |
| 12-23 | Day 6 | | | | | | | | | | |
| 12-24 | Day 7 | | | | | | | | | | |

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
