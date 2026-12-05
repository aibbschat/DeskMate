# 通道基线：同一提示词下 decode 与墙钟

> 采集：`scripts/bench_channel_ab.py`（凭证只从 SecretStore 读，不落盘）。
> 2026-12-05 本机实测，同一提示词（约 200 汉字说明文），`max_tokens=320`，温度 0.3，各 2 轮。

## 记录

| 轮次 | 通道 | 墙钟 | 完成 token | decode |
|---|---|---:|---:|---:|
| 1 | `opencode-go:minimax-m3.1-flash` | 7.15s | 320 | 44.7 tok/s |
| 1 | `deepseek:deepseek-flash` | 2.27s | 278 | 122.6 tok/s |
| 2 | `opencode-go:minimax-m3.1-flash` | 8.51s | 320 | 37.6 tok/s |
| 2 | `deepseek:deepseek-flash` | 2.14s | 271 | 126.6 tok/s |
| 中位数 | `opencode-go` | **7.8s** | — | **41.2 tok/s** |
| 中位数 | `deepseek` 直连 | **2.2s** | — | **124.6 tok/s** |

## 读法（别过度解读）

- 这是**通道 + 模型**的合并差异，不是「同模型的通道差异」：minimax 只走 opencode-go，
  deepseek-flash 走官方直连，本轮无法把两个变量拆开。
- n=2，通道拥塞会主导墙钟；decode 只作解释，判据仍是端到端任务时间。
- 与既有口径一致：早前实测同一 DeepSeek 模型「OpenCode 路由 50–130 tok/s vs 官方直连
  200–250」，方向相同。
- 结论只说明一件事：**当前默认通道（`prefs.json:default_model`）不是最快的那条**，
  差距约 3 倍。是否切换是产品决定（换模型会同时改变文风与质量），需要人拍板。

## 缓存前缀

同一口径下另有两处已核实：

- `coworker/agent.py` 的静态指令前缀（人设 + narration / first contact / batching 三条纪律）
  整块放在最前且逐轮不变；动态内容（环境、技能索引、记忆）一律追加在它后面。
  这是缓存能命中的前提，已由 `tests/test_agent_batching_guidance.py` 锁住。
- 每轮记忆上下文走 `<system-context>` 追加在**最后一条 user 消息**上（`engine.py`，不落盘），
  不会把变量插进系统提示中段。
