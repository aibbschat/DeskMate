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

# DSH 独立档（已建：~/.dsh/profiles/xiaojie，来自 web 模板）
~/.npm-global/bin/dsh --profile xiaojie --from-default-profile web --dump-config >/dev/null
~/.npm-global/bin/dsh --profile xiaojie --dump-config | head

# MCP client 插件必须按 dsh 的精确版本装：registry 的 latest 是旧的 0.0.1-rc.1，
# 会被 dsh 0.2.1-rc.2 以「不兼容」拒绝。
# pnpm 不在 PATH 时，用一个 corepack 垫片，不动全局环境：
mkdir -p ~/.cache/xiaojie-lab/bin
printf '#!/bin/sh\nexec corepack pnpm "$@"\n' > ~/.cache/xiaojie-lab/bin/pnpm && chmod +x ~/.cache/xiaojie-lab/bin/pnpm
PATH=~/.cache/xiaojie-lab/bin:$PATH ~/.npm-global/bin/dsh plugin --profile xiaojie add @deepseek-ai/dsh-mcp-client@0.2.1-rc.2
```

### 端口登记（实验用非默认值）

| 服务 | 端口 | MCP URL | 启动 |
|---|---|---|---|
| novel-memory | 18094 | `http://127.0.0.1:18094/mcp` | `.venv/bin/python -m deskmate.novel_memory.server --transport streamable-http --port 18094` |
| perception | 18093 | `http://127.0.0.1:18093/mcp` | `.venv/bin/python -m deskmate.perception.server --transport streamable-http --port 18093` |
| brain-review | 18095 | `http://127.0.0.1:18095/mcp` | `.venv/bin/python -m deskmate.mcp.review_server --transport streamable-http --port 18095` |

端点是 **`/mcp`**，不是 `/streamable-http`：`FastMCP.run(transport="streamable-http")` 的
`mount_path` 参数只在 SSE 生效（看源码：`run_streamable_http_async` 不接受 mount_path）。
`--port` 也必须显式写进 `settings.port` —— FastMCP 默认绑 8000，2026-12-05 实测
三个 server 的 `--port` 原本只是打印、uvicorn 仍监听 8000。两处都已在代码里修。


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
| 记忆端口 | `deskmate/novel_memory/core.py` | `configure_memory_store()` 注入；`inject_bible` 不再直接 import `coworker.memory`；`_db_path()` 走 canonical 状态目录 |
| 意志肌肉 | `deskmate/growth/modulation.py` | 5 个 `modulate_*` 的纯核心 + 快照；12 条 golden，现有 will/growth 测试全过 |
| P1 端口 | `deskmate/proactivity/` | `health_producers` 走 canonical 状态目录；`understanding.configure_history_search()` 注入；142 条相关测试全过 |
| 读稿纪律 | `deskmate/brain/review.py` | 覆盖率标注 + 显式截断 + 引文过 `citations.py`（未见原句就地标注） |
| 运行期闭包 | `tests/test_brain_zero_host_dependency.py` | 真实调用 ManuscriptStore / FolderBibleStore / ReviewChapterAdapter 后再断言 denylist |
| 人设隔离 | `scripts/run_xiaojie_dsh.sh` | 影子 `DSH_HOME`（排除全局 AGENTS.md）+ 空 `DSH_AGENTS_HOME`；实测不再自称「二蛋」 |

### 执行中发现的坑（都已修）

1. **`import aisuite` 是暗雷**。`tools/review.py` 顶层 `import aisuite as ai` 但全文未用；`aisuite` 自己拉 `mcp`/`starlette`/`uvicorn`。不删这一行，`brain/review.py` 复用 `review_chapter` 就永远过不了 denylist。已删。
2. **`_creds_for` 里还留着函数内 `from coworker.secrets import SecretStore`**，惰性化后这行是死代码，却会在真实调用时把 coworker 拉回来。已删。
3. **`load_manuscript` 用 `_safe_name` 洗书名**（`：` → `_`），但磁盘上的历史书稿是按原名落的（`夜不收：绝命救援.json`）⇒ 官方 API 找不到、静默返回 `None`，表现为「书稿不存在」。`ManuscriptStore` 已加「原始文件名兜底」。
4. **沙箱软链踩坑**：`mkdir -p $X/deskmate` 之后再 `ln -s ... $X/deskmate/manuscripts`，链接会落进已存在的目录里，变成 `manuscripts/manuscripts`。要先 `rm -rf` 再 `ln -sfn`。
5. **MCP 的 `--port` 是装饰品**：三个 server 都打印「listening on port 18xxx」，但 FastMCP 默认绑 8000（实测 uvicorn 监听 8000）。修法：`mcp.settings.port = args.port`。
6. **`mount_path` 对 streamable-http 无效**：端点固定是 `/mcp`（源码里 `run_streamable_http_async` 不接受 mount_path）。profile 里配 `/streamable-http` 会得到 `SdkHttpError: Error POSTing to endpoint: Not Found`。
7. **`dsh plugin add` 会装错版本**：registry 的 `latest` 是 `0.0.1-rc.1`，被 dsh 0.2.1-rc.2 以 peer 不兼容拒绝；必须显式 `@0.2.1-rc.2`。另外它需要 `pnpm`，非交互 shell 没有 → 用 corepack 垫片。
8. **profile patch 的语义**：无 `insert` 的条目只能**改已存在的 id**，新增条目必须写 `- insert: [...]`；写错不会报错退出，只留一行 warning（`--dump-config` 可验证）。

### DSH 载体已接通的证据（2026-12-05）

`~/.dsh/profiles/xiaojie`（web 模板）与 `xiaojie-headless`（headless 模板）都加了三个
MCP 条目。把 `failOnStartupError` 设为 `true`、用假 `DEEPSEEK_API_KEY` 启动，
boot 只在最后报 LLM 鉴权失败；三个 server 的日志里都出现
`Processing request of type ListToolsRequest` ⇒ **MCP 连接与工具同步成功**。

**模型层也接通了**（不再需要假 key）：

```bash
scripts/run_xiaojie_dsh.sh                 # web
PROFILE=xiaojie-headless scripts/run_xiaojie_dsh.sh "回答两个字：收到"   # → 收到
```

- `scripts/gen_xiaojie_dsh_overlay.py` 从 `prefs.json:default_model` + `SecretStore`
  生成 `generated.model.patch.yml`（provider 路由、baseURL、模型、descriptor 的默认头），
  并把 `deskmate/persona.py::XIAOJU_SYSTEM` 写进 `system-prompt.personaPrefix`
  （人设单一源，profile 只是产物；实测 headless 回答「我是小桔，18 岁……」）。
- 密钥**不落盘**：overlay 只写 `apiKeyEnv: XIAOJIE_LLM_API_KEY`，启动脚本运行时从
  `SecretStore` 导出。
- 端到端实跑：headless agent 自己发现 brain-review 的 MCP 握手超时后，改为直连同一个
  server 完成审校并产出 `out/review-ch1.md`。
- **MCP 探测超时的根因已定位并修复**：`dsh-mcp-client` 用 `versionNegotiation: {mode:'auto'}`
  先发 `server/discover`；原 `brain_review_book` 是同步工具，FastMCP 直接在事件循环里执行，
  审校期间（同步 LLM 调用，数分钟）整个 server 无法应答，探测 60s 超时后条目整体不激活
  （日志：`Version negotiation probe timed out after 60000ms`）。工具已改为
  `async` + `asyncio.to_thread`；实测审校进行中并发 probe 仍在 **32ms** 内完成连接。
- **审校已能从 MCP 客户端端到端返回**：用 `@modelcontextprotocol/client`（auto 协商）
  调 `brain_review_book(book="夜不收：绝命救援", chapters="1")`，拿到完整的结构化 JSON
  （summary / analysis / issues）。此前一次调用挂起是 provider 在通道间重试，不是协议问题。



### 真实章节跑通情况

`python -m deskmate.brain.review --book "夜不收：绝命救援" --chapters 1` 已跑通**整条链路并产出基线**
（沙箱 → `ManuscriptStore` → 7,107 字真实章节 → `chat()` → `out/review-baseline.md`）。

中间修掉两个「不报错但结果为空」的问题：

1. **`memory.llm` 没带 descriptor 的默认请求头**：opencode-go 要求诚实 UA + `x-opencode-session`，
   裸调返回 400 `MissingSessionID`。新增 `_provider_headers(provider)`（复用 descriptor.build 的头），
   `chat()` / `chat_stream()` / `chat_memory()` 的 client 都带上。
2. **推理模型把 `max_tokens` 全花在 reasoning 上**：minimax-m3.1-flash 一次 4000 token 全是 reasoning、
   content 为空。`chat()` 新增 `extra_body`（不支持的通道遇 `BadRequestError` 自动剥掉重试），
   审校在 `active_model_is_reasoning()` 时传 `reasoning_effort: low`。


### 验收后的决定（2026-12-05）

- **落地路径**：main 是当前分支的祖先（多 1259 个提交，含整条开发线），合并 = 一次性发布整条开发线
  ⇒ 不动 main，脑核留在 `feat/xiaojie-brain-dsh`（已推 backup）。
- **brain-review 进内建 MCP**：`coworker/mcp/builtin.py` 新增 `brain-review`
  （`deskmate.mcp.review_server`，stdio，requires_approval=False）⇒ 小桔在**现有运行时**
  就能用审校能力，不依赖 DSH。

- **章节来源**：`--book` 继续走 manuscripts JSON（写作流水线真相源）；覆盖率标注复用
  `perception.file_reader.coverage_note`。`read_chapter` 是任意文件的通用通道，不混用。
- **引文横幅**：核验结论放在正文最前面（`render_markdown` 第一段），文末保留明细。
- **直接 `dsh --profile xiaojie`（不经过 `scripts/xiaojie_dsh.sh`）是降级模式**：
  - 默认 `DSH_HOME=~/.dsh`，全局 `~/.dsh/AGENTS.md`（含「二蛋」人格）与全局编码技能
    会被注入；overlay 的 `personaPrefix`（来自 `persona.py`）+ `personaSuffix` 只保证
    被问身份时仍答「小桔」——2026-12-16 实测：会话日志确认 `~/.dsh/AGENTS.md` 在场，
    回答仍是「我是小桔，18 岁，常驻在你电脑里的写作搭档…」，没有自称二蛋。
  - 不加载 `scripts/xiaojie_dsh.sh` 的模型 overlay 与三个插件（除非手工把 `--patch`
    全部传上）；影子 `DSH_HOME`、空 `DSH_AGENTS_HOME`、骨架渲染、API key 环境变量也没有。
  - 完整隔离只在 `scripts/xiaojie_dsh.sh`（`run_xiaojie_dsh.sh` 只是它的转发名）下保证；
    启动自检 `check_global_agents` 检测到 `~/.dsh/AGENTS.md` 含「二蛋」时会告警
    （`--status` 与正常启动都会打印）。
  - 行为判据（P2）：`scripts/xiaojie_dsh.sh` 与直接启动两种方式问「你是谁」，
    都不得自称「二蛋」。
- **`novel_memory/core.py` 的 `reasoning_effort="low"`**：基线既有行为（只对推理模型带，
  且 400 时自动剥掉重试），**本轮不动**。它和审校那次不同：有失败兜底、且是记忆抽取的
  独立预算问题，要改另开任务并做抽取质量对照。
- **`growth.json`**：不处置。它是迁移到 `deskmate.db` 之后的 legacy 文件，真相源是 DB
  里的 `growth` blob（实测 intimacy=100/empathy=98）；旁边的一堆 `.bak-*.gz` 也原样保留，
  删用户数据没有任何收益。
- **`ow_headless.py` 沙箱**：加固为「状态目录必须在 `~/.cache/xiaojie-lab` 下，否则拒绝运行」
  + 默认开启 macOS seatbelt（网络放开）。此前 `setdefault` 会沿用外层生产目录。

### 回归

```
tests/test_deskmate_after_action.py
tests/test_mcp_builtin.py
tests/test_memory_canon_evidence.py
tests/test_deskmate_behavior_patterns.py
tests/test_brain_*                                  → 62 passed / 4 failed
```

4 个失败在 `test_deskmate_behavior_patterns.py`，**主干 `feat/emotion-p0-object-ref` 上同样失败**（已对照原工作树验证），与本次改动无关。

