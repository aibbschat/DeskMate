# 黄金闭环计时（kill criteria 数据）

> 判据原文见 `docs/小桔大脑迁移DSH技术方案_2026-12-06.md` §6。
> 采集脚本：`scripts/brain_loop_bench.py`（真实 LLM 调用，会花钱）。

## 口径

- 同一本书、同一章：`夜不收：绝命救援` 第一章（7,107 字）。
- 同一模型：`opencode-go:minimax-m3.1-flash`（`prefs.json:default_model`）。
- 同一沙箱：`~/.cache/xiaojie-lab`（密钥软链，熔断/账本隔离）。
- CLI = `python -m deskmate.brain.review --book … --chapters 1`。
- DSH = `dsh --profile xiaojie-headless --json "<固定提示词>"`，通过 MCP 工具
  `brain_list_books` + `brain_review_book` 完成同一任务。
- wall clock 含进程启动、模型规划、工具往返与审校本身；不含人工操作。

## 记录

| 日期 | 路径 | 用时 | 工具往返 | 结果 |
|---|---|---:|---:|---|
| 2026-12-05 #1 | CLI（现路径） | 164.1s | 0（进程内函数） | exit 0，产出审校 Markdown |
| 2026-12-05 #1 | DSH + MCP | 188.1s | 2 | exit 0，产出审校 Markdown |
| 2026-12-05 #2 | CLI（现路径） | 216.2s | 0（进程内函数） | exit 0，重跑入库 |
| 2026-12-05 #2 | DSH + MCP | 552.0s | 2 | exit 0，重跑入库 |

两次重复方向一致（DSH 不快），但绝对值波动很大（DSH 188s → 552s），说明 n=1 不可靠，
provider 通道拥塞会主导 wall clock。原始数据已入库：`docs/ops/data/bench-cli.json`、
`bench-dsh.json`（黄金闭环），`bench-ow-multitool.json`、`bench-dsh-multitool.json.gz`
（多工具任务事件流）。

### 多工具任务（判据 A）

任务（两条路径同一提示词）：读 `tests/fixtures/brain_multitool_corpus/ch1–3.md` 三章小说，找出互相矛盾的事实，
按 `文件A「原文」 vs 文件B「原文」：说明` 写成 `answer.md`，必须引用原文。
同一模型 `opencode-go:minimax-m3.1-flash`，同一沙箱，同一工作区。
两份语料固定在 `tests/fixtures/brain_multitool_corpus/`（内含 13 处可核对矛盾）。
注意：这一轮两条路径都只用各自的原生文件/bash 工具，MCP 器官服务未启动（任务不需要）⇒
测的是两个 harness 的往返效率，不是 MCP 通道本身。

| 日期 | 路径 | 用时 | 工具往返 | 说明 |
|---|---|---:|---:|---|
| 2026-12-05 | OpenWorker 现路径（`scripts/ow_headless.py`） | 729.1s | 18 次工具调用 | 39 行、13 条矛盾，引文用脚本自验 |
| 2026-12-05 | DSH + MCP（`xiaojie-headless`） | 298s | 28 次调用 / 20 个含工具的 step | 13 条矛盾，另核对了构思笔记与《明史》 |

判据 A 口径：工具往返轮数 ≤ 现路径 1/2（即 ≤9）。**DSH 实测 20 个含工具的 step（28 次调用），
不满足**；现路径若按「每次调用一轮」计为 18，DSH 也只做到与之持平或更多。
同一任务 wall clock 却从 729s 降到 298s（−59%）⇒ 收益来自每次调用的往返延迟，而不是减少轮数。
n=1，两边 agent 的自我核验深度不同（DSH 多读了构思笔记和史料库），措辞不作质量判定。

原始数据：`docs/ops/data/`（已入库）。

## 暂定结论（n=1，不作最终判定）

- **判据 B（黄金闭环 wall clock 下降 ≥20%）不满足**：两次重复 DSH 都更慢
  （+15% 与 +155%）。1–2 轮闭环里主要成本是一次 LLM 调用，DSH 额外付出规划与工具往返；
  第二次的更大差距主要来自通道拥塞，不宜全归因于载体。
- **判据 A（多工具任务往返 ≤1/2）不满足**：DSH 20 个工具 step vs 现路径 18 次调用。
  但同一任务 wall clock −59%，说明 DSH 的收益在单次往返延迟而非轮数。
- 两条判据都不过 ⇒ 按方案 §6：脑核、端口、契约测试保留；DSH profile/适配层归档，
  不进 Phase 3/4。若要复活，需先证明多工具任务的轮数能砍半（而不是只变快）。

## 下一步要补的数据

1. 从 `scripts/task_latency_report.py` 挑 ≥4 轮的真实多工具会话，记录原提示词与工具序列。
2. 同一提示词分别在「现路径 agent」与「DSH + MCP」跑，统计工具往返与 wall clock。
3. 至少 3 次重复；同模型；decode tok/s 单独记录，只作解释。
