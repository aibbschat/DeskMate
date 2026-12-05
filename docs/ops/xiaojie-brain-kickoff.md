# 小桔大脑迁移 · 开工清单（可直接照抄执行）

> 配套方案：`docs/小桔大脑迁移DSH技术方案_2026-12-06.md`
> 分支：`feat/xiaojie-brain-dsh`（worktree `~/workspace/openworker-brain`）
> 原则：**平行的是工作树、DSH 档和端口，不是代码仓库。老项目在 Phase 4 之前是产品本体与回滚锚点。**

---

## 0. 一次性准备

```bash
# 工作树（已建：git worktree add ~/workspace/openworker-brain -b feat/xiaojie-brain-dsh）
cd ~/workspace/openworker-brain
ln -sfn ../openworker/.venv .venv
PYTHONPATH=$PWD .venv/bin/python -c "import deskmate, coworker; print(deskmate.__file__)"
# 期望打印 ~/workspace/openworker-brain/deskmate/__init__.py；不是就用 python -m venv .venv && pip install -e .

# 状态沙箱：密钥软链（单一源），熔断表与 llm_usage 落在沙箱
X=~/.cache/xiaojie-lab && mkdir -p "$X/coworker" "$X/deskmate"
ln -sfn ~/.config/coworker/prefs.json  "$X/coworker/prefs.json"
ln -sfn ~/.config/coworker/secrets.json "$X/coworker/secrets.json"
export COWORKER_STATE_DIR="$X/coworker" DESKMATE_DIR="$X/deskmate"

# DSH 独立档
~/.npm-global/bin/dsh --profile xiaojie --from-default-profile web --dump-config >/dev/null
~/.npm-global/bin/dsh --profile xiaojie --dump-config | head
```

### 端口登记（实验用非默认值）

| 服务 | 端口 | 启动 |
|---|---|---|
| novel-memory | 18094 | `.venv/bin/python -m deskmate.novel_memory.server --transport streamable-http --port 18094` |
| perception | 18093 | `.venv/bin/python -m deskmate.perception.server --transport streamable-http --port 18093` |
| brain-review | 18095 | `.venv/bin/python -m deskmate.mcp.review_server --transport streamable-http --port 18095` |

探活用 `nc -z 127.0.0.1 <port>`；MCP 端点对裸 GET 返回 4xx，不能拿 200 判断。

---

## 1. 每日推进与门

| 天 | 动作 | 交付物 | 门（不过就停在这天） |
|---|---|---|---|
| D1 | `novel_memory/__init__.py` 惰性化；`memory/llm.py` 惰性 import + `configure(secret_store, state_dir, descriptor_resolver)` | 契约测试骨架 | `import deskmate.novel_memory` 后 uvicorn 计数 = 0；现有 `memory.llm` 调用方零改动 |
| D2–D3 | `novel_memory/core.py` 走 `MemoryStore` 端口；`deskmate/brain/review` CLI（复用 `tools/review.py::review_chapter`） | `out/review-baseline.md`（真实章节） | 不启 Tauri/DSH 能跑；`sys.modules` 无 denylist 包 |
| D4–D5 | 1b：`llm_channels.py` 端口化；denylist 传递闭包收口 | 契约测试全绿 | P0「脑靠壳」清零；现有测试无新增失败 |
| D6–D8 | DSH profile `xiaojie` + 三个 MCP 接线 | `dsh headless` 跑同一闭环 | 同模型同输入结论一致；引文机械核验通过 |
| D9–D10 | 三段测 + 三路对照 | 数据表 | kill criteria A/B（见方案 §6） |

D1 是硬前置：`llm.py` 惰性化没完成，`brain/` 里连 `review_chapter` 都搬不进来（它模块级 import `memory.llm`）。

---

## 2. 并跑期红线

1. 脑核只读真相源；所有写走现有器官服务。
2. 实验一律在沙箱状态目录，不同时开两个写 `coworker.db` 的进程。
3. 端口固定并登记，不随机。
4. 人设/模型单一源：profile 由 `persona.py` 生成、模型读 `prefs.json`，不手写。
5. 分支只推 backup，origin 与产品分支不动；main 等 M4 过线再合。

---

## 3. 验证命令

```bash
# 零依赖门禁（手工版）
PYTHONPATH=$PWD COWORKER_STATE_DIR=$X/coworker DESKMATE_DIR=$X/deskmate \
  .venv/bin/python -c "import deskmate.brain, sys; bad=[m for m in sys.modules if m.split('.')[0] in {'coworker','fastapi','uvicorn','starlette','mcp'}]; print(bad)"

# 冒烟
PYTHONPATH=$PWD .venv/bin/python -m deskmate.brain.review --book <id> --chapters 1,2

# 现有回归（只跑相关，避免全量噪声）
.venv/bin/python -m pytest tests/test_deskmate_growth.py tests/test_deskmate_will.py -q
```

---

## 4. 回退

- 代码：`git worktree remove ~/workspace/openworker-brain`（分支保留）或 `git checkout feat/emotion-p0-object-ref`。
- 载体：删 `~/.dsh/profiles/xiaojie` 与 `~/workspace/xiaojie-dsh`。
- 服务：停 18093/18094/18095，清 `~/.cache/xiaojie-lab`。
- 老项目：**不删**。Phase 4 之前它每天都在跑，是唯一的回滚锚点。

## 5. 老项目下线的准入条件（全部满足）

1. 薄壳切换 + 双跑 ≥ 2 周无回退；
2. 用户状态可导出、可校验；
3. 授权/积分/支付/语音/sync 五块在新壳有落点（它们不进脑核）；
4. 有可安装的回滚包与冻结 tag。

---

## 6. 执行记录（D1–D3，2026-12-05）

### 已完成

| 项 | 落点 | 验证 |
|---|---|---|
| `novel_memory/__init__.py` 惰性化 | 模块级 `__getattr__` 取 `main` | `import deskmate.novel_memory` 后 denylist 为空 |
| `memory/llm.py` 三注入 | `configure(secret_store, state_dir, descriptor_resolver)` | 注入后 `chat()` 路径不再触 `coworker` |
| 脑核端口 | `deskmate/brain/ports.py` | `ChapterStore` / `BibleStore` / `ChapterReviewer` |
| 适配器 | `deskmate/brain/adapters.py` | 复用 `writing` / `novel_memory.core` / `tools.review` |
| 审校编排 + CLI | `deskmate/brain/review.py` | `python -m deskmate.brain.review --book … --chapters 3,4,5` |
| 契约测试 | `tests/test_brain_zero_host_dependency.py` | 子进程 + `sys.modules` 传递闭包断言 |
| 编排单测 | `tests/test_brain_review.py` | 选章 / 圣经注入 / Markdown |
| 通道端口 | `deskmate/llm_channels.py` | 两处函数内 `coworker.secrets` 改走 `memory.llm.state_dir()` / `secret_store()` |

### 执行中发现的坑（都已修）

1. **`import aisuite` 是暗雷**。`tools/review.py` 顶层 `import aisuite as ai` 但全文未用；`aisuite` 自己拉 `mcp`/`starlette`/`uvicorn`。不删这一行，`brain/review.py` 复用 `review_chapter` 就永远过不了 denylist。已删。
2. **`_creds_for` 里还留着函数内 `from coworker.secrets import SecretStore`**，惰性化后这行是死代码，却会在真实调用时把 coworker 拉回来。已删。
3. **`load_manuscript` 用 `_safe_name` 洗书名**（`：` → `_`），但磁盘上的历史书稿是按原名落的（`夜不收：绝命救援.json`）⇒ 官方 API 找不到、静默返回 `None`，表现为「书稿不存在」。`ManuscriptStore` 已加「原始文件名兜底」。
4. **沙箱软链踩坑**：`mkdir -p $X/deskmate` 之后再 `ln -s ... $X/deskmate/manuscripts`，链接会落进已存在的目录里，变成 `manuscripts/manuscripts`。要先 `rm -rf` 再 `ln -sfn`。

### 真实章节跑通情况（阻塞点）

`python -m deskmate.brain.review --book "夜不收：绝命救援" --chapters 1` 已跑通**整条链路**
（沙箱 → `ManuscriptStore` → 7,107 字真实章节 → `chat()` → 落盘），但 provider 返回：

```
403 permission_error 403001
The package is disabled or you do not have invocation permission.
套餐包被禁用或无调用权限，请前往控制台查看套餐包状态。
```

也就是说：**编排无问题，模型通道被停用**。`out/review-baseline.md` 保留了这次失败输出作为证据；
等 provider 恢复后重跑同一条命令即可得到真实基线，不需要改代码。


### 回归

```
tests/test_deskmate_after_action.py
tests/test_mcp_builtin.py
tests/test_memory_canon_evidence.py
tests/test_deskmate_behavior_patterns.py
tests/test_brain_*                                  → 62 passed / 4 failed
```

4 个失败在 `test_deskmate_behavior_patterns.py`，**主干 `feat/emotion-p0-object-ref` 上同样失败**（已对照原工作树验证），与本次改动无关。

