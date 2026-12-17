# 小桔 DSH 皮肤 · 晨雾（@local/xiaojie-ui）v0.2 槽位版

给小桔的 DSH 网页端换一套**柔雾、素雅、不太像传统 AI Agent**的外观，并用 DSH 的
Client plugin 机制重搭一部分信息架构。

- **换皮**：`ctx.theme.overrideTokens` 覆盖语义 `--dsw-*` 令牌（明暗各一对）。
- **加界面**：`ctx.slots` 注册 React 组件，不碰宿主编译后的哈希类名。
- **文字**：`ctx.locale` 字典（zh / en）。
- **非颜色样式**：自有 `.xj-*` 前缀 CSS，通过 `ctx.effect` 注入 `<style data-plugin-css="@local/xiaojie-ui/styles.css">`。

> 位置约定：这里是**客户端插件**，与 `dsh-plugins/`（后端插件，受 300 行与单测门禁约束）分开。
> 它只在浏览器里生效，不注册模型工具、不碰数据真源 `~/.deskmate/`。

## 目录

| 文件 | 作用 |
|---|---|
| `client.js` | 全部客户端逻辑：tokens + `.xj-*` CSS + 槽位注册（整文件包在 IIFE 内，避免与其他客户端插件顶层命名冲突） |
| `index.js` | 宿主半边，空实现占位 |
| `cordis.patch.yml` | 挂载补丁；`scripts/xiaojie_dsh.sh` 收集 `dsh-client-plugins/*/cordis.patch.yml` |
| `package.json` | `dsh.bundle.patch: ./cordis.patch.yml`，`dsh.client.inject` 声明依赖包；`engines.dsh` 同时兼容 `0.2.1-rc.2` 与 `0.3.0-rc.2` |
| `locale/zh.json` / `locale/en.json` | 插件列表页的名称与说明 |
| `icon.svg` | 插件图标 |

## 槽位清单

| 槽位 | 注册 id | 作用 |
|---|---|---|
| `main`（keyed，key=`xiaojie-today`） | PANEL_ID | 整页「今日」仪表盘：Today / 记忆 / 鸭蛋 三个标签 |
| `sidebar.panellist`（id=`xiaojie-today`） | PANEL_ID | 侧栏「今日」入口，`ctx.layout.selectPanel` 切到整页 |
| `sidebar.right.pane.tab`（key=`@local/xiaojie-ui/today`） | TAB_ID | 右栏「今日」标签页主体；由 `sidebarRightTabs.register` 定义标题/引导 |
| `conversation.session.header.utilities` | `xiaojie-ui-open-today` | 会话头部「今日」药丸，调用 `ctx.sidebarRight.openTab`（无会话时退回整页） |
| `conversation.composer.dock` | `xiaojie-ui-idea` | 输入区下方「灵感」药丸，同上 |
| `sidebar.brand.mark` / `sidebar.brand.name` | `priority: -100` | 侧栏小桔品牌标与「小桔 DSH」字标（覆盖官方品牌，需优先级不同） |
| `conversation.hero.brand.mark` | `priority: -100` | 新会话 Hero 的小桔标 |

> 单槽位（single）重复注册必须用不同 `priority`，数字最小者渲染。官方品牌为 `0`；
> 本插件用 `-100`，若机器上同时装了其他同样用 `-10` 的皮肤插件（如 `xiaojie-proof`）不会冲突。
> 但两套皮肤同时启用会互相覆盖 CSS，**同一次只启一个**（可用 `XJ_CLIENT_PLUGINS=xiaojie-ui` 启动脚本过滤）。

## 设计令牌（浅色 / 深色）

| 语义 | 浅色「晨雾」 | 深色「夜雾」 |
|---|---|---|
| 画布底 | `#F5F2F5` + 粉/蓝/杏/青四角光晕 | `#14151F` + 低饱和蓝/紫/青/杏光晕 |
| 卡片/玻璃面 | `rgba(255,255,255,.72–.82)` | `rgba(32,35,52,.68–.78)` |
| 主文字 | `#2B2C3A` | `#ECEDF5` |
| 次文字 / 说明 | `#5F6176` / `#8A8CA2` | `#A9ADBF` / `#8286A0` |
| 主色（按钮 / Tab / 发送键） | `#5C8CF2`（hover `#4B7AE4`） | `#6B96F5`（hover `#7FA5F8`） |
| 点缀（进度 / 成功） | `#4DB8A6` | `#5BC8B4` |
| 用户气泡 | `#E4E8F3`（雾蓝灰） | `rgba(107,150,245,.22)` |
| 圆角 | 卡片 26–30px；气泡 22px；控件 12–16px | 同左 |

## 行为说明

- **今日仪表盘**：问候语按当前钟点切换（早上好/下午好/晚上好/夜深了）；「今日节律」14 格进度条按当前分钟填充；
  右侧是小桔状态卡；「快捷入口」提供回到对话 / 整页打开或打开插件。
- **记忆 / 鸭蛋**：记忆页只读展示 `~/.deskmate/` 三类来源（人物模型 / 生活档案 / 作品年表），不读写数据；
  鸭蛋页为吉祥物展示卡。
- **深色模式**：颜色全部走 `--dsw-*` 令牌，`ctx.theme.overrideTokens` 同时给 light / dark 两套值；
  组件不判断主题偏好，仅用 CSS 变量。
- **与宿主版本的兼容**：本机 DSH 实际为 `0.2.1-rc.2`，其模块 loader 不读取 `meta().stylesheets`，
  因此样式在 `ctx.effect` 内手动注入；`meta()` 仍保留给 `0.3.0-rc.2` 使用。

## 挂载与退出

```bash
# 正常启动（脚本自动收集 dsh-client-plugins/*/cordis.patch.yml）
./小桔.command
# 或
./scripts/xiaojie_dsh.sh --port 18400 --no-open

# 临时验证：另起端口，并用 XJ_CLIENT_PLUGINS 只加载本插件（隔离其他皮肤）
XJ_CLIENT_PLUGINS=xiaojie-ui ./scripts/xiaojie_dsh.sh --no-serve --port 18401 --no-open

# 回退：从启动脚本循环中去掉该目录，或删除/改名本目录即可；不修改宿主安装。
```

已在 DSH `0.2.1-rc.2` 上实测：浅色 / 深色、1440 宽度、对话页、右栏「今日」标签页、
整页「今日」三个标签、新会话 Hero、侧栏品牌、插件页。

## 已知占位（待迁移完成后替换）

Today 仪表盘目前是参照旧版截图的**硬编码展示**，数据源尚未接入。等核心迁移（记忆库 / 主动任务 / Agent 运行记录）完成后替换为真实内容：

- **Today 标签**：今日节律/签语改为真实任务清单、已执行与待执行的自动任务、Agent 运行记录；
- **记忆标签**：接入 `~/.deskmate/` 的真实人物模型 / 生活档案 / 作品年表条目（只读）；
- **鸭蛋标签**：接入桌面搭子的真实状态与互动记录；
- **品牌标**：侧栏与 Hero 使用小桔头部表情图（源图取自旧项目 `ui-mocks/assets/xiaoju-stand-v2-keyed.png` 裁切，128px 透明 PNG 内嵌 data URI；副本保存在本目录 `xiaojie-mark.png`）。

## 维护注意

- 只使用语义令牌（`--dsw-alias-*` / `--dsw-specific-*`），不使用 `--dsw-static-*`；
  token 名拼错不会报错，只会静默不生效。
- 自有样式全部 `.xj-` 前缀；不依赖宿主编译后的散列类名（`pI_x6G_*` 等已全部移除）。
- `client.js` 是纯浏览器可执行 JS，无构建步骤；修改后 `node --check client.js` 自检。
- 自检：页面里 `document.querySelector('style[data-plugin-css="@local/xiaojie-ui/styles.css"]')`
  存在即样式生效；`document.querySelector('.xj-header-today')` 存在即槽位注册成功。