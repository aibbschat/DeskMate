# 小桔 DSH 皮肤 · 一页校样（@local/xiaojie-proof）

> 2026-12-16 第一次方向样张。不是对截图/晨雾的复刻；换了一个母题：**现代文学期刊的一页校样**。

## 它是什么

- **画布是纸**：纸白 `#f4efe4`、墨色字、细线、大留白；没有柔光、玻璃和胶囊。
- **只留一种饱和色**：从现成小桔帽上取的小桔橙 `#c25317`；不给第二套蓝/绿。
- **字**：界面文字用宋体（Songti SC），小字和 chrome 维持原样可用。
- **校样的版口**：四角有极轻的裁切角线（`shell.overlay`）。
- **页眉小字**：会话头左侧的「一页校样」（`conversation.header.leading`）。
- **品牌**：侧栏是橙色「桔」印 + 小桔 / 校样（替换默认 brand mark / brand name）。
- **小桔动图**：新会话 Hero 标记位（`conversation.hero.brand.mark`）换成现成的小桔序列帧；72px，自动播放。
- 深浅两套都做了；默认是 light，深色是「夜校样」。

## 小桔动图怎么来的

来源：`/Users/xiaocheng/workspace/openworker/surfaces/gui/public/pet-clips/idle/frames/idle_000..089.webp`，
原 720×720、90 帧、42ms/帧（≈24fps）、无声。**没有新画吉祥物，没有重画帧。**

为了兼容 0.2.1（0.2.1 的 client-modules 没有包资源路由，试过 `require.asset` 会 404），
把 idle 序列缩到 160×160，并用 Pillow 合成单张 animated WebP（约 440 KB），以 data URL 内嵌进 `client.js`。
原始帧没有进插件包（省 3 MB）。如果以后要换 character/状态，替换 `MASCOT_SRC` 即可。

## 文件

| 文件 | 作用 |
|---|---|
| `client.js` | token 覆盖层 + 一段自有 CSS + 四个 slot 注册（`sidebar.brand.mark/name`、`conversation.hero.brand.mark`、`conversation.header.leading`、`shell.overlay`） |
| `package.json` | `dsh.client` + `dsh.bundle.patch`；`engines.dsh` 同时允许 `^0.2.1-rc.2` 与 `^0.3.0-rc.2` |
| `cordis.patch.yml` | 只插一个 `xiaojie-proof` 行 |
| `index.js` | Host 半，空 apply |
| `locale/*.json` / `icon.svg` | 插件列表里的名字与图标 |

## 怎么预览（2026-12-17 早更新）

主启动脚本现在**默认只加载 xiaojie-proof**（2026-12-17 改）：

```bash
./小桔.command                     # 默认 proof，走 18400
XJ_CLIENT_PLUGINS=xiaojie-proof scripts/xiaojie_dsh.sh --no-serve --port 18400 --no-open
# 想对比旧的晨雾
XJ_CLIENT_PLUGINS=xiaojie-ui scripts/xiaojie_dsh.sh --no-serve --port 18400 --no-open
```

两套皮肤**绝不能同时挂**：都写 ctx.theme.overrideTokens、都抢 single slot，并会顶层 const CSS 重名。
主脚本 2026-12-17 已改成 `CLIENT_PLUGIN="${XJ_CLIENT_PLUGINS:-xiaojie-proof}"` 的单选分支；
（另一条路的 scripts/xiaojie_proof_preview.sh 已删除，不再需要）。

截图：out/proof_home_light_v4.png（Hero + 小桔动图）、out/proof_chat_light_v1.png（对话页）、out/proof_home_dark_v5.png（夜校样）。

## 实现上的两个坑（给下一位维护者）

1. **single slot 的默认 occupant 需要 priority 抢占**：直接 `ctx.slots.register({name:'sidebar.brand.mark'})` 会报 priority 0 已被注册，要写 `priority: -10` 才能盖住默认品牌（lowest renders）。本包所有抢占式 single 注册都用了 -10。
2. **0.2.1 没有 `/plugins/<pkg>/assets/` 路由**（0.3 才有）。不要指望 `require.asset`。小桔图现在是 data URL 内嵌的。

## 还没做

- 没有做「Today / 今日」类全局页面；这是皮肤层，不是功能页。
- 没有改 DSH 的 conversation 结构（只换 token、字体、少量稳定 data-slot 选择器）。
- 文字内容没有大量重写；如果要把「一页校样」做成完整设计系统，下一轮可以再谈 chat 气泡/版心/右侧栏。
