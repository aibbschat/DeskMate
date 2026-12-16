# DSH profile 快照（仓库是唯一源）

`~/.dsh/profiles/xiaojie/` 里的文件是**部署副本**，重装机器就会丢。所以：

- 改配置 → 改这里 → `scripts/xiaojie_dsh.sh --sync-profile` 同步到 `~/.dsh`
- 只在 `~/.dsh` 里改的，`scripts/xiaojie_gate.sh` 会报漂移

## 哪些文件在这里

| 文件 | 来源 | 说明 |
|---|---|---|
| `cordis.patch.yml` | 手写 | 器官 MCP 条目 + UI 补丁；端口登记见 `docs/ops/xiaojie-brain-kickoff.md` |
| `generated.model.patch.yml` | **生成物**，不入库 | 由 `scripts/gen_xiaojie_dsh_overlay.py` 从 `prefs.json` + `SecretStore` 生成 |

## 为什么不把生成物也放进来

模型/端点/密钥是运行时事实，入库会变成第二份真相源；且密钥不落盘是硬约束
（overlay 里只写 `apiKeyEnv: XIAOJIE_LLM_API_KEY`，值由启动脚本在进程环境里给）。
