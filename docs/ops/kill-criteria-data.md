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
| 2026-12-05 | CLI（现路径） | 164.1s | 0（进程内函数） | exit 0，产出审校 Markdown |
| 2026-12-05 | DSH + MCP | 188.1s | 2 | exit 0，产出审校 Markdown |

原始数据：`out/bench-cli.json`、`out/bench-dsh.json`（未入库）。

## 暂定结论（n=1，不作最终判定）

- **判据 B（黄金闭环 wall clock 下降 ≥20%）目前不满足**：DSH 比 CLI 慢约 15%。
  这是 1–2 轮闭环的地板效应：同一章审校的主要成本是一次 LLM 调用，DSH 额外付出
  规划与两次工具往返的开销。
- **判据 A（多工具任务集往返 ≤1/2）尚未测**：需要一个现路径 ≥4 轮往返的真实任务，
  并在两条路径上跑同一提示词；还需要 OpenWorker 侧 agent 的基线。
- 按方案 §6：「不过门槛时，Phase 1 的脑核、端口与契约测试保留；DSH profile/适配层归档」。
  当前证据只够得出「闭环任务没有收益」，不足以否定多工具场景。

## 下一步要补的数据

1. 从 `scripts/task_latency_report.py` 挑 ≥4 轮的真实多工具会话，记录原提示词与工具序列。
2. 同一提示词分别在「现路径 agent」与「DSH + MCP」跑，统计工具往返与 wall clock。
3. 至少 3 次重复；同模型；decode tok/s 单独记录，只作解释。
