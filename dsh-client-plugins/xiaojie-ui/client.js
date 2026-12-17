(function () {
// ── 自有样式：只出现 `.xj-*`、`html`、`body` 等稳定选择器 ─────────────
  const CSS = `
html { background: #F5F2F5; }
html:has(body[data-ds-dark-theme]) { background: #12131B; }
body {
background-color: #F5F2F5 !important;
background-image:
  radial-gradient(1100px 720px at -8% -14%, rgba(247, 214, 203, .82), transparent 64%),
  radial-gradient(950px 680px at 104% -4%, rgba(198, 218, 250, .92), transparent 64%),
  radial-gradient(900px 640px at 92% 110%, rgba(250, 232, 211, .84), transparent 62%),
  radial-gradient(760px 560px at 2% 108%, rgba(206, 235, 229, .74), transparent 66%),
  linear-gradient(152deg, #F8F3F2 0%, #F3F1F6 46%, #EEF0F9 100%) !important;
background-attachment: fixed !important;
background-repeat: no-repeat !important;
background-size: cover !important;
}
body[data-ds-dark-theme] {
background-color: #12131B !important;
background-image:
  radial-gradient(1100px 720px at -8% -14%, rgba(92, 140, 242, .20), transparent 64%),
  radial-gradient(950px 680px at 104% -4%, rgba(150, 120, 220, .16), transparent 64%),
  radial-gradient(900px 640px at 92% 110%, rgba(77, 184, 166, .12), transparent 62%),
  radial-gradient(760px 560px at 2% 108%, rgba(240, 170, 150, .08), transparent 66%),
  linear-gradient(152deg, #15161F 0%, #131520 48%, #101322 100%) !important;
}
::selection { background: rgba(92, 140, 242, .22); }
body[data-ds-dark-theme] ::selection { background: rgba(125, 163, 248, .32); }

/* ── 品牌：侧栏与 Hero ─────────────────────────────────────────────── */
.xj-brandname {
display: inline-flex; align-items: baseline; gap: 7px;
color: var(--dsw-alias-label-primary);
font-size: 16px; font-weight: 600; letter-spacing: .06em; line-height: 1;
}
.xj-brandname small {
font-size: 9.5px; font-weight: 600; letter-spacing: .12em;
color: var(--dsw-alias-label-tertiary);
padding: 2px 5px; border-radius: 6px;
border: 1px solid var(--dsw-alias-border-l2);
background: color-mix(in srgb, var(--dsw-alias-bg-layer-1) 50%, transparent);
}
.xj-hero-mark { display: block; }

/* ── 今日仪表盘 ────────────────────────────────────────────────────── */
.xj-today {
container-type: inline-size;
box-sizing: border-box; height: 100%; overflow: auto;
color: var(--dsw-alias-label-primary);
font-size: 14px; line-height: 1.6;
--xj-card-bg: color-mix(in srgb, var(--dsw-alias-bg-layer-1) 74%, transparent);
--xj-card-border: color-mix(in srgb, var(--dsw-alias-label-primary) 6%, transparent);
--xj-card-shadow: 0 1px 2px rgba(0, 0, 0, .04), 0 8px 20px -8px rgba(0, 0, 0, .08), 0 28px 60px -28px rgba(0, 0, 0, .16);
--xj-inset-bg: color-mix(in srgb, var(--dsw-alias-bg-layer-1) 52%, transparent);
--xj-strip-bg: color-mix(in srgb, var(--dsw-alias-bg-layer-1) 62%, transparent);
}
body[data-ds-dark-theme] .xj-today {
--xj-card-bg: color-mix(in srgb, var(--dsw-alias-bg-layer-1) 66%, transparent);
--xj-card-border: color-mix(in srgb, var(--dsw-alias-label-primary) 8%, transparent);
--xj-card-shadow: 0 1px 2px rgba(0, 0, 0, .06), 0 8px 20px -8px rgba(0, 0, 0, .12), 0 28px 60px -28px rgba(0, 0, 0, .24);
--xj-inset-bg: color-mix(in srgb, var(--dsw-alias-bg-layer-1) 46%, transparent);
--xj-strip-bg: color-mix(in srgb, var(--dsw-alias-bg-layer-1) 70%, transparent);
}
.xj-today--page { padding: calc(var(--dsh-frame-top-clearance, 0px) + 34px) 44px 56px; }
.xj-today--pane { padding: 20px 20px 32px; }
.xj-today__inner { max-width: 1060px; margin: 0 auto; }

.xj-topbar { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px; margin-bottom: 28px; }
.xj-tabs {
display: inline-flex; gap: 2px; padding: 4px;
border-radius: 999px;
background: var(--xj-strip-bg);
border: 1px solid var(--xj-card-border);
box-shadow: 0 12px 30px -24px rgba(60, 64, 110, .5);
backdrop-filter: blur(16px) saturate(140%);
-webkit-backdrop-filter: blur(16px) saturate(140%);
}
.xj-tab {
appearance: none; border: 0; background: transparent; cursor: pointer;
font: inherit; font-size: 13px; font-weight: 500; line-height: 1;
padding: 8px 16px; border-radius: 999px;
color: var(--dsw-alias-label-secondary);
transition: color .16s ease, background-color .16s ease, box-shadow .16s ease;
}
.xj-tab:hover { color: var(--dsw-alias-label-primary); }
.xj-tab[aria-selected="true"] {
background: var(--dsw-alias-bg-layer-1);
color: var(--dsw-alias-state-business-primary);
box-shadow: 0 2px 10px -4px rgba(60, 64, 110, .3);
}
.xj-datepill {
display: inline-flex; align-items: center; gap: 8px;
font-size: 12px; color: var(--dsw-alias-label-secondary);
padding: 6px 12px; border-radius: 999px;
background: var(--xj-strip-bg);
border: 1px solid var(--xj-card-border);
}
.xj-dot {
width: 6px; height: 6px; border-radius: 50%; flex: none;
background: var(--dsw-alias-state-success-primary);
box-shadow: 0 0 0 3px color-mix(in srgb, var(--dsw-alias-state-success-primary) 22%, transparent);
animation: xj-pulse 2.6s ease-in-out infinite;
}
@keyframes xj-pulse { 0%, 100% { opacity: 1; } 50% { opacity: .45; } }

.xj-hero { margin-bottom: 24px; }
.xj-greeting {
margin: 0; font-size: clamp(28px, 4.4cqw, 42px); font-weight: 600;
letter-spacing: .02em; line-height: 1.16;
background: linear-gradient(100deg, var(--dsw-alias-label-primary) 30%, var(--dsw-alias-state-business-primary) 130%);
-webkit-background-clip: text; background-clip: text; color: transparent;
}
.xj-hero__sub { margin: 10px 0 0; font-size: 14px; color: var(--dsw-alias-label-secondary); }

.xj-grid { display: grid; grid-template-columns: minmax(0, 1fr); gap: 16px; align-items: start; }
@container (min-width: 760px) {
.xj-grid { grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr); }
}
.xj-col { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.xj-card {
background: var(--xj-card-bg);
border: 1px solid var(--xj-card-border);
border-radius: 24px; padding: 20px 22px;
box-shadow: var(--xj-card-shadow);
backdrop-filter: blur(18px) saturate(130%);
-webkit-backdrop-filter: blur(18px) saturate(130%);
min-width: 0;
}
.xj-eyebrow {
display: flex; align-items: center; gap: 8px;
font-size: 11.5px; font-weight: 600; letter-spacing: .1em;
color: var(--dsw-alias-label-tertiary); text-transform: uppercase;
}
.xj-eyebrow svg { color: var(--dsw-alias-state-business-primary); }
.xj-card__title { margin: 10px 0 0; font-size: 16px; font-weight: 600; letter-spacing: .01em; }
.xj-card__desc { margin: 8px 0 0; font-size: 13px; line-height: 1.7; color: var(--dsw-alias-label-secondary); }
.xj-quote { margin: 14px 0 0; font-size: 19px; line-height: 1.65; font-weight: 500; letter-spacing: .01em; }
.xj-meta { margin-top: 12px; font-size: 12px; color: var(--dsw-alias-label-tertiary); }

.xj-progress { display: flex; gap: 4px; margin-top: 16px; }
.xj-block { flex: 1 1 0; height: 8px; border-radius: 999px; background: color-mix(in srgb, var(--dsw-alias-label-primary) 8%, transparent); }
.xj-block.is-on { background: var(--dsw-alias-state-success-primary); }
.xj-progress__axis { display: flex; justify-content: space-between; margin-top: 8px; font-size: 11px; color: var(--dsw-alias-label-caption); }

.xj-actions { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 16px; }
.xj-btn {
appearance: none; cursor: pointer; display: inline-flex; align-items: center; justify-content: center; gap: 6px;
height: 36px; padding: 0 16px; border-radius: 999px;
font: inherit; font-size: 13.5px; font-weight: 500; line-height: 1;
border: 1px solid transparent; white-space: nowrap;
transition: background-color .16s ease, border-color .16s ease, box-shadow .16s ease, transform .16s ease;
}
.xj-btn:active { transform: translateY(1px); }
.xj-btn:focus-visible, .xj-tab:focus-visible, .xj-header-today:focus-visible, .xj-idea:focus-visible {
outline: none; box-shadow: 0 0 0 2px var(--dsw-focus-ring-color);
}
.xj-btn--primary {
background: var(--dsw-alias-button-primary-fill);
color: var(--dsw-alias-label-primary-inverted);
box-shadow: 0 12px 24px -14px color-mix(in srgb, var(--dsw-alias-button-primary-fill) 80%, transparent);
}
.xj-btn--primary:hover { background: var(--dsw-alias-button-primary-hover); }
.xj-btn--ghost {
background: var(--xj-inset-bg);
border-color: var(--dsw-alias-border-l2);
color: var(--dsw-alias-label-primary);
}
.xj-btn--ghost:hover { background: var(--dsw-alias-bg-layer-1); border-color: var(--dsw-alias-border-l3); }

.xj-rows { display: flex; flex-direction: column; gap: 8px; margin-top: 16px; }
.xj-row {
display: flex; align-items: center; gap: 12px;
padding: 12px 14px; border-radius: 16px;
background: var(--xj-inset-bg);
border: 1px solid var(--dsw-alias-border-l1);
}
.xj-row__badge {
width: 34px; height: 34px; border-radius: 12px; flex: none;
display: grid; place-items: center;
background: color-mix(in srgb, var(--dsw-alias-state-business-primary) 12%, transparent);
color: var(--dsw-alias-state-business-primary);
}
.xj-row__body { min-width: 0; flex: 1; }
.xj-row__t { font-size: 14px; font-weight: 500; }
.xj-row__d { margin-top: 2px; font-size: 12.5px; line-height: 1.55; color: var(--dsw-alias-label-tertiary); }
.xj-tag {
margin-left: auto; flex: none; font-size: 11.5px; white-space: nowrap;
padding: 3px 9px; border-radius: 999px;
color: var(--dsw-alias-label-tertiary);
background: color-mix(in srgb, var(--dsw-alias-label-primary) 5%, transparent);
border: 1px solid var(--dsw-alias-border-l1);
}

.xj-self { display: flex; align-items: center; gap: 12px; }
.xj-self__name { font-size: 16px; font-weight: 600; }
.xj-self__pill {
margin-left: auto; display: inline-flex; align-items: center; gap: 6px;
font-size: 11.5px; color: var(--dsw-alias-state-success-primary);
padding: 4px 10px; border-radius: 999px;
background: color-mix(in srgb, var(--dsw-alias-state-success-primary) 12%, transparent);
}
.xj-self__pill .xj-dot { width: 5px; height: 5px; box-shadow: none; }
.xj-self__line { margin: 14px 0 0; font-size: 14px; line-height: 1.75; color: var(--dsw-alias-label-secondary); }
.xj-chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 14px; }
.xj-chip {
font-size: 11.5px; padding: 4px 10px; border-radius: 999px;
color: var(--dsw-alias-label-secondary);
background: color-mix(in srgb, var(--dsw-alias-state-business-primary) 9%, transparent);
border: 1px solid color-mix(in srgb, var(--dsw-alias-state-business-primary) 16%, transparent);
}

/* 鸭蛋 */
.xj-eggcard { display: flex; flex-direction: column; align-items: center; text-align: center; padding: 28px 22px; }
.xj-eggcard__art { margin: 4px 0 14px; filter: drop-shadow(0 16px 24px rgba(120, 100, 70, .16)); }
.xj-eggcard__name { font-size: 18px; font-weight: 600; }
.xj-eggcard__role { margin-top: 2px; font-size: 12px; color: var(--dsw-alias-label-tertiary); letter-spacing: .04em; }
.xj-eggcard__line { margin: 12px 0 0; font-size: 13.5px; line-height: 1.75; color: var(--dsw-alias-label-secondary); max-width: 34em; }

/* 会话头部药丸 / 输入区下方药丸 */
.xj-header-today {
appearance: none; cursor: pointer;
display: inline-flex; align-items: center; gap: 6px;
height: 28px; padding: 0 11px; border-radius: 999px;
font: inherit; font-size: 12.5px; font-weight: 500; line-height: 1;
color: var(--dsw-alias-label-secondary);
background: color-mix(in srgb, var(--dsw-alias-bg-layer-1) 62%, transparent);
border: 1px solid var(--dsw-alias-border-l2);
transition: color .16s ease, background-color .16s ease, border-color .16s ease;
}
.xj-header-today:hover {
color: var(--dsw-alias-label-primary);
background: var(--dsw-alias-bg-layer-1);
border-color: var(--dsw-alias-border-l3);
}
.xj-header-today .xj-dot { width: 5px; height: 5px; box-shadow: none; animation: none; }
.xj-dock { display: flex; justify-content: flex-end; margin-left: auto; padding-top: 6px; flex: none; white-space: nowrap; }
.xj-idea { white-space: nowrap; flex: none; }
.xj-idea {
appearance: none; cursor: pointer;
display: inline-flex; align-items: center; gap: 6px;
height: 32px; padding: 0 14px; border-radius: 999px;
font: inherit; font-size: 12.5px; font-weight: 500; line-height: 1;
color: var(--dsw-alias-label-secondary);
background: color-mix(in srgb, var(--dsw-alias-bg-layer-1) 72%, transparent);
border: 1px solid var(--xj-card-border, var(--dsw-alias-border-l2));
box-shadow: 0 12px 28px -22px rgba(60, 64, 110, .5);
backdrop-filter: blur(14px);
-webkit-backdrop-filter: blur(14px);
transition: color .16s ease, background-color .16s ease, transform .16s ease;
}
.xj-idea:hover { color: var(--dsw-alias-label-primary); background: var(--dsw-alias-bg-layer-1); }
.xj-idea svg { color: var(--dsw-alias-state-business-primary); }
/* ── 几何令牌覆盖：xiaojie-ui 的圆角档位 ─────────────────────────────
   宿主默认只有 4/6/12/16/24 这类偏紧的档位，卡片、侧栏、下拉、气泡
   各自吸到不同数值，曲线就碎。这里统一成一套柔和档位。 */
html:root {
  --dsw-radius-xs: 6px;
  --dsw-radius-sm: 10px;
  --dsw-radius-md: 14px;
  --dsw-radius-lg: 18px;
  --dsw-radius-xl: 22px;
  --dsw-radius-panel: 28px;
}

/* ── 状态行扫光：去掉重影 ──────────────────────────────────────────────
   .running 里的 TextShimmer 会渲染第二份文字（span[aria-hidden][inert]），
   靠 .sweep / .highlight 两条反向 transform 动画互相抵消。相位一旦失步或
   重绘掉帧，副本就偏出一整步（约 6px），露出截图里那种淡蓝、左端缺字的
   重影。这里直接不渲染副本，只留实线文字；颜色走 token，浅/暗两套各自成立。*/
[data-chat-running] [data-shimmer] > span[aria-hidden="true"][inert] { display: none !important; }
[data-chat-running] [data-shimmer] { color: var(--dsw-alias-label-deep-diving); }
`


const XJ_MARK_URI = 'data:image/png;base64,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';

window.__ModuleLoader__.load({
  id: '@local/xiaojie-ui',
  factory(require) {
    // ───────────────────────────────────────────────────────────────────────
    // 小桔 DSH 皮肤「晨雾 / Morning Mist」· v0.2（槽位版）
    //
    // 分层（按 DSH 插件规范）：
    //   1) ctx.theme.overrideTokens —— 只改语义 token（明暗各一对），颜色跟着宿主走；
    //   2) ctx.slots               —— 自己的界面全部用 React 组件注册进具名插槽，
    //                                  不覆盖宿主编译后的散列类名；
    //   3) ctx.locale              —— 可见文字走字典，zh / en 都有；
    //   4) meta().stylesheets      —— 非颜色的样式（圆角、间距、玻璃质感）全部以
    //                                  `.xj-` 前缀命名，颜色只引用 --dsw-* 令牌。
    //
    // 注册的界面：
    //   · main / key=xiaojie-today + sidebar.panellist   「今日」完整仪表盘页
    //   · sidebar.right.pane.tab / key=<tab id>          右栏「今日」标签页（Today / 记忆 / 鸭蛋）
    //   · conversation.session.header.utilities          会话头部的「今日」药丸按钮
    //   · conversation.composer.dock                     输入区下方的「灵感」药丸
    //   · sidebar.brand.mark / sidebar.brand.name        小桔品牌标与字标
    //   · conversation.hero.brand.mark                   新会话 Hero 的小桔标
    // ───────────────────────────────────────────────────────────────────────
    const React = require('react');
    const h = React.createElement;
    const { useState, useEffect } = React;

    const NS = 'xiaojieUi';
    const PANEL_ID = 'xiaojie-today';
    const TAB_ID = '@local/xiaojie-ui/today';
    const TAB_KIND = 'xiaojie-today';

    // ── 字典（ctx.locale.register 要求 zh / en 都齐全） ─────────────────────
    const zh = {
      'brand.name': '小桔',
      'brand.badge': 'DSH',
      'today.panel': '今日',
      'today.tab': '今日',
      'today.tabDesc': '小桔的今日仪表盘',
      'today.open': '今日',
      'today.openTitle': '打开今日仪表盘',
      'today.idea': '灵感',
      'today.ideaTitle': '打开今日，找一点灵感',
      'tabs.today': 'Today',
      'tabs.memory': '记忆',
      'tabs.duckegg': '鸭蛋',
      'greet.morning': '早上好，萧盛',
      'greet.noon': '中午好，萧盛',
      'greet.afternoon': '下午好，萧盛',
      'greet.evening': '晚上好，萧盛',
      'greet.night': '夜深了，萧盛',
      'hero.sub': '晨雾正好，今天也慢慢来。',
      'date.zh': '1',
      'date.monthUnit': '月',
      'date.dayUnit': '日',
      'date.weekPrefix': '周',
      'date.weekdays': '日,一,二,三,四,五,六',
      'date.months': '',
      'today.rhythm': '今日节律',
      'today.elapsed': '此刻',
      'today.rhythmNote': '十四格是一天，青绿走过的地方就是今天。',
      'today.sign': '今日签语',
      'today.signBy': '小桔 · 每日一句',
      'today.quick': '快捷入口',
      'today.backToChat': '回到对话',
      'today.openPlugins': '打开插件',
      'today.openFull': '整页打开',
      'today.xiaojie': '小桔',
      'today.xiaojieStatus': '在的',
      'today.xiaojieLine': '新家已经安顿好，晨雾主题也换上了。慢慢说，我在听。',
      'today.xiaojieTag1': 'DSH 迁移版',
      'today.xiaojieTag2': '晨雾主题',
      'memory.title': '小桔记得的事',
      'memory.desc': '记忆只读地来自小桔自己的本地记忆库，这里只做展示，不会改写。',
      'memory.person.title': '人物模型',
      'memory.person.desc': '家人、朋友与旧事：称呼、关系，还有那些不该忘的细节。',
      'memory.person.tag': '只读',
      'memory.life.title': '生活档案',
      'memory.life.desc': '日记、心情与日常片段，按日子叠好的生活底稿。',
      'memory.life.tag': '只读',
      'memory.work.title': '作品年表',
      'memory.work.desc': '书稿、角色与出版进度，写过的都在这儿留着。',
      'memory.work.tag': '只读',
      'memory.foot': '来源：~/.deskmate/（数据真源，不在 UI 里落盘）',
      'duckegg.name': '鸭蛋',
      'duckegg.role': '小桔的桌面搭子',
      'duckegg.line': '圆滚滚的一颗蛋，替小桔记着日子、灵感和那些忽然想起的小事。',
      'duckegg.tag1': '桌面小伙伴',
      'duckegg.tag2': '常驻陪聊',
      'sign.0': '慢慢来，比较快。',
      'sign.1': '把今天过好，就是对明天最好的准备。',
      'sign.2': '写下的字，会替你记住此刻。',
      'sign.3': '先完成，再完美；先坐下，再出发。',
      'sign.4': '不必急着想清楚，先做一件小事。',
      'sign.5': '好的故事，都从一个细节开始。',
      'sign.6': '留一点空白，让灵感有地方落脚。',
      'sign.7': '今天也在认真生活，这就够了。',
    };

    const en = {
      'brand.name': 'Xiaojie',
      'brand.badge': 'DSH',
      'today.panel': 'Today',
      'today.tab': 'Today',
      'today.tabDesc': "Xiaojie's daily dashboard",
      'today.open': 'Today',
      'today.openTitle': 'Open the Today dashboard',
      'today.idea': 'Spark',
      'today.ideaTitle': 'Open Today for a spark',
      'tabs.today': 'Today',
      'tabs.memory': 'Memory',
      'tabs.duckegg': 'Duck Egg',
      'greet.morning': 'Good morning, Xiao Sheng',
      'greet.noon': 'Good noon, Xiao Sheng',
      'greet.afternoon': 'Good afternoon, Xiao Sheng',
      'greet.evening': 'Good evening, Xiao Sheng',
      'greet.night': 'Late night, Xiao Sheng',
      'hero.sub': 'Morning mist is just right. Take today gently.',
      'date.zh': '0',
      'date.monthUnit': '',
      'date.dayUnit': '',
      'date.weekPrefix': '',
      'date.weekdays': 'Sun,Mon,Tue,Wed,Thu,Fri,Sat',
      'date.months': 'Jan,Feb,Mar,Apr,May,Jun,Jul,Aug,Sep,Oct,Nov,Dec',
      'today.rhythm': "Today's rhythm",
      'today.elapsed': 'Now',
      'today.rhythmNote': 'Fourteen blocks make a day; the teal ones are today, walked.',
      'today.sign': "Today's line",
      'today.signBy': 'Xiaojie · daily note',
      'today.quick': 'Quick entry',
      'today.backToChat': 'Back to chat',
      'today.openPlugins': 'Plugins',
      'today.openFull': 'Open full page',
      'today.xiaojie': 'Xiaojie',
      'today.xiaojieStatus': 'Here',
      'today.xiaojieLine': 'All settled in the new home, with the morning-mist skin on. Take your time — I am listening.',
      'today.xiaojieTag1': 'DSH edition',
      'today.xiaojieTag2': 'Morning Mist',
      'memory.title': 'What Xiaojie remembers',
      'memory.desc': 'Memory is read-only from Xiaojie’s local vault; this page only shows it and never writes back.',
      'memory.person.title': 'People',
      'memory.person.desc': 'Family, friends and old stories: names, bonds, and details worth keeping.',
      'memory.person.tag': 'Read-only',
      'memory.life.title': 'Life notes',
      'memory.life.desc': 'Diaries, moods and everyday fragments, folded by date.',
      'memory.life.tag': 'Read-only',
      'memory.work.title': 'Works',
      'memory.work.desc': 'Manuscripts, characters and publishing progress, all kept here.',
      'memory.work.tag': 'Read-only',
      'memory.foot': 'Source: ~/.deskmate/ (single source of truth, never stored by the UI)',
      'duckegg.name': 'Duck Egg',
      'duckegg.role': "Xiaojie's desk buddy",
      'duckegg.line': 'A round little egg who keeps dates, sparks and tiny thoughts for Xiaojie.',
      'duckegg.tag1': 'Desk buddy',
      'duckegg.tag2': 'Always around',
      'sign.0': 'Slow is smooth, smooth is fast.',
      'sign.1': 'A good today is the best preparation for tomorrow.',
      'sign.2': 'Words on paper remember this moment for you.',
      'sign.3': 'Done first, perfect later.',
      'sign.4': 'You do not need the whole map to take one step.',
      'sign.5': 'Every good story starts with one small detail.',
      'sign.6': 'Leave some blank space for inspiration to land.',
      'sign.7': 'Showing up today is already enough.',
    };

    // ── 语义 token（明 / 暗各一对，只覆盖 --dsw-alias-* 等语义令牌） ───────
    // 画布底设为透明：让 body 上的晨雾渐变透出来（宿主 frame / 中心列都用它）。
    const tokens = {
      '--dsw-alias-bg-base': { light: 'transparent', dark: 'transparent' },
      '--dsw-alias-bg-layer-1': { light: '#FDFCFC', dark: '#1C1E2C' },
      '--dsw-alias-bg-layer-2': { light: '#F1EFF5', dark: '#232637' },
      '--dsw-alias-bg-layer-3': { light: '#EAE8F2', dark: '#2B2E42' },
      '--dsw-alias-bg-overlay': { light: '#FFFFFF', dark: '#222536' },
      '--dsw-alias-bg-module-platform': { light: '#F3F1F6', dark: '#1A1C29' },
      '--dsw-alias-bg-skeleton': { light: 'rgba(70, 72, 110, 0.07)', dark: 'rgba(255, 255, 255, 0.06)' },
      '--dsw-alias-bg-multi-select': { light: 'rgba(92, 140, 242, 0.16)', dark: 'rgba(125, 163, 248, 0.20)' },
      '--dsw-alias-bg-document-preview': { light: '#F4F2F6', dark: '#191B28' },
      '--dsw-alias-bg-document-selection': { light: 'rgba(92, 140, 242, 0.28)', dark: 'rgba(125, 163, 248, 0.32)' },
      '--dsw-alias-bg-mask-1': { light: 'rgba(38, 36, 58, 0.26)', dark: 'rgba(4, 6, 14, 0.55)' },
      '--dsw-alias-bg-mask-2': { light: 'rgba(38, 36, 58, 0.13)', dark: 'rgba(4, 6, 14, 0.36)' },
      '--dsw-alias-bg-mask-3': { light: 'rgba(38, 36, 58, 0.07)', dark: 'rgba(4, 6, 14, 0.22)' },
      '--dsw-specific-sidebar-fill': { light: 'rgba(255, 255, 255, 0.52)', dark: 'rgba(22, 24, 36, 0.6)' },
      '--dsw-specific-bubble': { light: '#E4E8F3', dark: 'rgba(107, 150, 245, 0.22)' },
      '--dsw-specific-bubble-highlight': { light: '#D6DEF0', dark: 'rgba(107, 150, 245, 0.32)' },
      '--dsw-specific-input-major': { light: 'rgba(255, 255, 255, 0.84)', dark: 'rgba(34, 37, 54, 0.84)' },
      '--dsw-specific-login-input': { light: 'rgba(255, 255, 255, 0.9)', dark: 'rgba(34, 37, 54, 0.9)' },
      '--dsw-specific-selector': { light: 'rgba(238, 242, 251, 0.9)', dark: 'rgba(255, 255, 255, 0.07)' },
      '--dsw-specific-menu': { light: 'rgba(255, 255, 255, 0.94)', dark: 'rgba(32, 35, 50, 0.94)' },
      '--dsw-menu-surface-fill': { light: 'rgba(255, 255, 255, 0.82)', dark: 'rgba(30, 33, 47, 0.86)' },
      '--dsw-alias-menu-group-header-fill': { light: 'rgba(255, 255, 255, 0.92)', dark: 'rgba(34, 37, 52, 0.92)' },
      '--dsw-alias-menu-icon': { light: '#5F6176', dark: '#A9ADBF' },
      '--dsw-specific-sidebar-nav-item-active': { light: 'rgba(255, 255, 255, 0.78)', dark: 'rgba(255, 255, 255, 0.09)' },
      '--dsw-specific-sidebar-nav-item-active-accent': { light: 'rgba(92, 140, 242, 0.14)', dark: 'rgba(125, 163, 248, 0.18)' },
      '--dsw-specific-sidebar-nav-item-hover': { light: 'rgba(255, 255, 255, 0.55)', dark: 'rgba(255, 255, 255, 0.06)' },
      '--dsw-specific-tip': { light: 'rgba(255, 255, 255, 0.88)', dark: 'rgba(34, 37, 52, 0.9)' },
      '--dsw-hovercard-bg': { light: 'rgba(255, 255, 255, 0.92)', dark: 'rgba(34, 37, 52, 0.94)' },
      '--dsw-alias-turn-trigger-bg': { light: 'rgba(255, 255, 255, 0.6)', dark: 'rgba(32, 35, 50, 0.62)' },
      '--dsw-alias-turn-trigger-bg-hover': { light: 'rgba(255, 255, 255, 0.86)', dark: 'rgba(42, 46, 64, 0.86)' },
      '--dsw-alias-settings-card-fill': { light: 'rgba(255, 255, 255, 0.8)', dark: 'rgba(30, 33, 47, 0.8)' },
      '--dsw-alias-settings-card-stroke': { light: 'rgba(255, 255, 255, 0.9)', dark: 'rgba(255, 255, 255, 0.08)' },
      '--dsw-alias-border-l1': { light: 'rgba(60, 62, 98, 0.04)', dark: 'rgba(255, 255, 255, 0.04)' },
      '--dsw-alias-border-l2': { light: 'rgba(60, 62, 98, 0.075)', dark: 'rgba(255, 255, 255, 0.075)' },
      '--dsw-alias-border-l3': { light: 'rgba(60, 62, 98, 0.11)', dark: 'rgba(255, 255, 255, 0.11)' },
      '--dsw-alias-border-l4': { light: 'rgba(60, 62, 98, 0.16)', dark: 'rgba(255, 255, 255, 0.16)' },
      '--dsw-alias-label-primary': { light: '#2B2C3A', dark: '#ECEDF5' },
      '--dsw-alias-label-secondary': { light: '#5F6176', dark: '#A9ADBF' },
      '--dsw-alias-label-tertiary': { light: '#8A8CA2', dark: '#8286A0' },
      '--dsw-alias-label-caption': { light: '#AEAFC2', dark: '#6C7089' },
      '--dsw-alias-label-dimmed': { light: '#9EA0B5', dark: '#7A7E96' },
      '--dsw-alias-label-primary-bluish': { light: '#41527C', dark: '#C7D6FA' },
      '--dsw-alias-label-primary-dimmed': { light: '#4A4B5E', dark: '#C3C6D6' },
      '--dsw-alias-label-primary-inverted': { light: '#FFFFFF', dark: '#14151F' },
      '--dsw-alias-label-primary-foreground': { light: '#FFFFFF', dark: '#14151F' },
      '--dsw-alias-label-deep-diving': { light: '#5C8CF2', dark: '#8FB0FB' },
      '--dsw-alias-brand-primary': { light: '#5C8CF2', dark: '#7DA3F8' },
      '--dsw-alias-brand-text': { light: '#4B78DB', dark: '#9DBBFB' },
      '--dsw-alias-link': { light: '#4F7FE6', dark: '#8FB0FB' },
      '--dsw-alias-button-primary-fill': { light: '#5C8CF2', dark: '#6B96F5' },
      '--dsw-alias-button-primary-hover': { light: '#4B7AE4', dark: '#7FA5F8' },
      '--dsw-alias-button-primary-dimmed': { light: '#A9C0F7', dark: '#3E5286' },
      '--dsw-alias-button-info-fill': { light: '#5C8CF2', dark: '#6B96F5' },
      '--dsw-alias-button-info-hover': { light: '#4B7AE4', dark: '#7FA5F8' },
      '--dsw-alias-button-floating-fill': { light: 'rgba(255, 255, 255, 0.86)', dark: 'rgba(38, 42, 60, 0.86)' },
      '--dsw-alias-button-floating-hover': { light: '#FFFFFF', dark: 'rgba(50, 55, 78, 0.92)' },
      '--dsw-alias-button-elevated-fill': { light: '#FFFFFF', dark: '#2A2E44' },
      '--dsw-alias-button-contrast-fill': { light: '#2B2C3A', dark: '#ECEDF5' },
      '--dsw-alias-button-ghost-active-fill': { light: 'rgba(92, 140, 242, 0.12)', dark: 'rgba(125, 163, 248, 0.16)' },
      '--dsw-alias-button-ghost-active-hover': { light: 'rgba(92, 140, 242, 0.18)', dark: 'rgba(125, 163, 248, 0.24)' },
      '--dsw-alias-interactive-bg-hover': { light: 'rgba(92, 140, 242, 0.08)', dark: 'rgba(125, 163, 248, 0.11)' },
      '--dsw-alias-interactive-bg-hover-solid': { light: '#ECF0F9', dark: '#252A3E' },
      '--dsw-alias-interactive-bg-hover-accent': { light: 'rgba(92, 140, 242, 0.14)', dark: 'rgba(125, 163, 248, 0.18)' },
      '--dsw-alias-interactive-bg-active': { light: 'rgba(92, 140, 242, 0.14)', dark: 'rgba(125, 163, 248, 0.2)' },
      '--dsw-alias-state-business-primary': { light: '#5C8CF2', dark: '#7DA3F8' },
      '--dsw-alias-state-business-tertiary': { light: '#E7EEFC', dark: 'rgba(125, 163, 248, 0.14)' },
      '--dsw-alias-state-success-primary': { light: '#4DB8A6', dark: '#5BC8B4' },
      '--dsw-alias-state-success-secondary': { light: '#8CD4C8', dark: '#3E8F84' },
      '--dsw-alias-state-success-tertiary': { light: '#E3F4F1', dark: 'rgba(91, 200, 180, 0.14)' },
      '--dsw-alias-state-warn-primary': { light: '#E5A65A', dark: '#E7B173' },
      '--dsw-alias-state-warn-label': { light: '#B97A2E', dark: '#F0C68E' },
      '--dsw-alias-state-warn-secondary': { light: '#F0C68E', dark: '#9C7440' },
      '--dsw-alias-state-warn-tertiary': { light: '#FBF1E2', dark: 'rgba(231, 177, 115, 0.14)' },
      '--dsw-alias-state-error-primary': { light: '#E07D76', dark: '#E88E8A' },
      '--dsw-alias-state-error-secondary': { light: '#F2B3AE', dark: '#8F4F4C' },
      '--dsw-alias-state-idle-primary': { light: '#B6B8C9', dark: '#5E6279' },
      '--dsw-alias-markdown-inline-code': { light: 'rgba(114, 108, 148, 0.09)', dark: 'rgba(255, 255, 255, 0.07)' },
      '--dsw-alias-markdown-code-block': { light: '#F7F5F9', dark: '#1B1D2B' },
      '--dsw-alias-markdown-code-block-banner': { light: '#EFEDF5', dark: '#242739' },
      '--dsw-alias-markdown-tag': { light: 'rgba(92, 140, 242, 0.10)', dark: 'rgba(125, 163, 248, 0.14)' },
      '--dsw-alias-markdown-citation': { light: 'rgba(92, 140, 242, 0.12)', dark: 'rgba(125, 163, 248, 0.18)' },
      '--dsw-alias-markdown-placeholder': { light: '#C2C3D3', dark: '#555A72' },
      '--dsw-alias-tooltip-bg': { light: '#2D2E3C', dark: '#0E0F16' },
      '--dsw-alias-tooltip-key-bg': { light: 'rgba(255, 255, 255, 0.16)', dark: 'rgba(255, 255, 255, 0.12)' },
      '--dsw-alias-toast-bg': { light: 'rgba(45, 46, 60, 0.92)', dark: 'rgba(12, 13, 20, 0.92)' },
      '--dsw-alias-toast-label': { light: '#FFFFFF', dark: '#ECEDF5' },
      '--dsw-alias-switch-thumb': { light: '#FFFFFF', dark: '#C9CCDD' },
      '--dsw-alias-scrollbar-bg-l1': { light: 'rgba(110, 114, 148, 0.16)', dark: 'rgba(255, 255, 255, 0.12)' },
      '--dsw-alias-scrollbar-bg-l2': { light: 'rgba(110, 114, 148, 0.2)', dark: 'rgba(255, 255, 255, 0.15)' },
      '--dsw-alias-scrollbar-hover-l1': { light: 'rgba(110, 114, 148, 0.3)', dark: 'rgba(255, 255, 255, 0.22)' },
      '--dsw-alias-scrollbar-hover-l2': { light: 'rgba(110, 114, 148, 0.34)', dark: 'rgba(255, 255, 255, 0.26)' },
      '--dsw-elevation-stroke-color': { light: 'rgba(64, 66, 104, 0.12)', dark: 'rgba(0, 0, 0, 0.45)' },
      '--dsw-focus-ring-color': { light: '#7BA2F7', dark: '#8FB0FB' },
    };

    // ── 图标（自绘，不引用宿主组件库） ──────────────────────────────────────
    // 小桔形象（取自旧 openworker 立绘 ui-mocks/assets/xiaoju-stand-v2-keyed.png 的头部裁切，透明底 128px PNG，内嵌 data URI）
    function XjMark({ size = 24 }) {
      return h('img', {
        src: XJ_MARK_URI, width: size, height: size, alt: '', 'aria-hidden': true,
        draggable: false, className: 'xj-mark',
        style: { display: 'block', flex: 'none', width: size, height: size, objectFit: 'cover', borderRadius: '30%' },
      });
    }

    function XjBrandName({ t }) {
      return h('span', { className: 'xj-brandname' },
        t('brand.name'),
        h('small', null, t('brand.badge')),
      );
    }

    function XjHeroMark({ size = 34, className }) {
      return h('span', { className, style: { display: 'inline-flex' } }, h(XjMark, { size }));
    }

    function TodayIcon({ size = 16 }) {
      return h('svg', { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', 'aria-hidden': true },
        h('circle', { cx: 12, cy: 12, r: 4.2, stroke: 'currentColor', strokeWidth: 1.6 }),
        h('path', { d: 'M12 3.2v2.3M12 18.5v2.3M3.2 12h2.3M18.5 12h2.3M5.8 5.8l1.6 1.6M16.6 16.6l1.6 1.6M18.2 5.8l-1.6 1.6M7.4 16.6l-1.6 1.6', stroke: 'currentColor', strokeWidth: 1.6, strokeLinecap: 'round' }),
      );
    }

    function IconLeaf({ size = 16 }) {
      return h('svg', { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', 'aria-hidden': true },
        h('path', { d: 'M5 19c0-8 5-13 14-14 0 9-5 14-13 14', stroke: 'currentColor', strokeWidth: 1.6, strokeLinejoin: 'round' }),
        h('path', { d: 'M5 19c2.5-4 6-7 10-9', stroke: 'currentColor', strokeWidth: 1.6, strokeLinecap: 'round' }),
      );
    }
    function IconPerson({ size = 16 }) {
      return h('svg', { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', 'aria-hidden': true },
        h('circle', { cx: 12, cy: 8.2, r: 3.6, stroke: 'currentColor', strokeWidth: 1.6 }),
        h('path', { d: 'M5 19.4c.8-3.4 3.6-5.2 7-5.2s6.2 1.8 7 5.2', stroke: 'currentColor', strokeWidth: 1.6, strokeLinecap: 'round' }),
      );
    }
    function IconBook({ size = 16 }) {
      return h('svg', { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', 'aria-hidden': true },
        h('path', { d: 'M5 5.5c2.6-.7 4.9-.4 7 1 2.1-1.4 4.4-1.7 7-1v12.4c-2.6-.7-4.9-.4-7 1-2.1-1.4-4.4-1.7-7-1V5.5Z', stroke: 'currentColor', strokeWidth: 1.6, strokeLinejoin: 'round' }),
        h('path', { d: 'M12 6.5v12.4', stroke: 'currentColor', strokeWidth: 1.6 }),
      );
    }
    function IconSpark({ size = 15 }) {
      return h('svg', { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', 'aria-hidden': true },
        h('path', { d: 'M12 3.6l1.9 5.3 5.3 1.9-5.3 1.9L12 18l-1.9-5.3L4.8 10.8l5.3-1.9L12 3.6Z', stroke: 'currentColor', strokeWidth: 1.6, strokeLinejoin: 'round' }),
        h('path', { d: 'M18.6 16.2l.7 1.9 1.9.7-1.9.7-.7 1.9-.7-1.9-1.9-.7 1.9-.7.7-1.9Z', fill: 'currentColor' }),
      );
    }
    function IconArrow({ size = 15 }) {
      return h('svg', { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', 'aria-hidden': true },
        h('path', { d: 'M14.5 5.5L8 12l6.5 6.5', stroke: 'currentColor', strokeWidth: 1.7, strokeLinecap: 'round', strokeLinejoin: 'round' }),
      );
    }
    function EggMascot({ size = 118 }) {
      return h('svg', { width: size, height: size, viewBox: '0 0 120 132', 'aria-hidden': true },
        h('defs', null,
          h('linearGradient', { id: 'xj-egg-grad', x1: '0', y1: '0', x2: '0.8', y2: '1' },
            h('stop', { offset: '0', stopColor: '#FFFBF2' }),
            h('stop', { offset: '0.62', stopColor: '#FFF3DF' }),
            h('stop', { offset: '1', stopColor: '#F4E2C6' }),
          ),
        ),
        h('path', { d: 'M60 14c22 0 40 32 40 60 0 26-16 42-40 42S20 100 20 74c0-28 18-60 40-60Z', fill: 'url(#xj-egg-grad)', stroke: '#E9D5B7', strokeWidth: 2 }),
        h('path', { d: 'M60 14c3-5 8-7 13-7-1 4-4 7-9 8', fill: '#8CC9A8' }),
        h('ellipse', { cx: 60, cy: 60, rx: 15, ry: 10, fill: '#FFFFFF', opacity: 0.5 }),
        h('circle', { cx: 47, cy: 74, r: 3.1, fill: '#3D3743' }),
        h('circle', { cx: 73, cy: 74, r: 3.1, fill: '#3D3743' }),
        h('circle', { cx: 48, cy: 73, r: 1, fill: '#FFFFFF' }),
        h('circle', { cx: 74, cy: 73, r: 1, fill: '#FFFFFF' }),
        h('path', { d: 'M53 84c4 3.4 10 3.4 14 0', fill: 'none', stroke: '#3D3743', strokeWidth: 2, strokeLinecap: 'round' }),
        h('ellipse', { cx: 40, cy: 83, rx: 5, ry: 3, fill: '#F29A8B', opacity: 0.55 }),
        h('ellipse', { cx: 80, cy: 83, rx: 5, ry: 3, fill: '#F29A8B', opacity: 0.55 }),
      );
    }

    // ── 小工具 ─────────────────────────────────────────────────────────────
    const pad2 = (n) => (n < 10 ? '0' + n : '' + n);

    function useNow() {
      const [now, setNow] = useState(() => new Date());
      useEffect(() => {
        const id = setInterval(() => setNow(new Date()), 30000);
        return () => clearInterval(id);
      }, []);
      return now;
    }

    function greetingKey(hour) {
      if (hour >= 5 && hour < 11) return 'greet.morning';
      if (hour >= 11 && hour < 13) return 'greet.noon';
      if (hour >= 13 && hour < 18) return 'greet.afternoon';
      if (hour >= 18 && hour < 23) return 'greet.evening';
      return 'greet.night';
    }

    function formatDate(now, t) {
      const month = now.getMonth() + 1;
      const day = now.getDate();
      const dow = now.getDay();
      const weekdays = t('date.weekdays').split(',');
      if (t('date.zh') === '1') {
        return `${month}${t('date.monthUnit')}${day}${t('date.dayUnit')} ${t('date.weekPrefix')}${weekdays[dow]}`;
      }
      const months = t('date.months').split(',');
      return `${weekdays[dow]}, ${months[month - 1]} ${day}`;
    }

    // ── 今日仪表盘（main 页与右栏 tab 共用） ─────────────────────────────────
    function TodayPage(props) {
      const t = props.t;
      const ctx = props.ctx;
      const variant = props.variant === 'pane' ? 'pane' : 'page';
      const [tab, setTab] = useState('today');
      const now = useNow();

      const hour = now.getHours();
      const minute = now.getMinutes();
      const dayOfYear = Math.floor((Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) - Date.UTC(now.getFullYear(), 0, 0)) / 86400000);
      const sign = 'sign.' + (dayOfYear % 8);

      const frac = (hour * 60 + minute) / 1440;
      const pct = Math.min(100, Math.round(frac * 100));
      const BLOCKS = 14;
      const filled = Math.floor(frac * BLOCKS);
      const part = Math.round((frac * BLOCKS - filled) * 100);
      const blocks = [];
      for (let i = 0; i < BLOCKS; i++) {
        if (i < filled) blocks.push(h('span', { key: i, className: 'xj-block is-on' }));
        else if (i === filled && part > 0) blocks.push(h('span', { key: i, className: 'xj-block', style: { background: `linear-gradient(90deg, var(--dsw-alias-state-success-primary) ${part}%, color-mix(in srgb, var(--dsw-alias-label-primary) 8%, transparent) ${part}%)` } }));
        else blocks.push(h('span', { key: i, className: 'xj-block' }));
      }

      const selectPanel = (id) => {
        try { ctx.layout.selectPanel(id); } catch (e) { /* panel not registered in this profile */ }
      };

      const goChat = () => selectPanel(null);
      const secondary = variant === 'pane'
        ? { label: t('today.openFull'), run: () => selectPanel(PANEL_ID) }
        : { label: t('today.openPlugins'), run: () => selectPanel('plugins') };

      const tabs = [
        { id: 'today', label: t('tabs.today') },
        { id: 'memory', label: t('tabs.memory') },
        { id: 'duckegg', label: t('tabs.duckegg') },
      ];

      const header = h('div', { className: 'xj-topbar' },
        h('div', { className: 'xj-tabs', role: 'tablist', 'aria-label': t('today.panel') },
          tabs.map((item) => h('button', {
            key: item.id, type: 'button', role: 'tab', className: 'xj-tab',
            'aria-selected': tab === item.id,
            onClick: () => setTab(item.id),
          }, item.label)),
        ),
        h('span', { className: 'xj-datepill' },
          h('span', { className: 'xj-dot', 'aria-hidden': true }),
          formatDate(now, t),
          ' · ',
          h('span', { style: { fontVariantNumeric: 'tabular-nums' } }, `${pad2(hour)}:${pad2(minute)}`),
        ),
      );

      const hero = h('div', { className: 'xj-hero' },
        h('h1', { className: 'xj-greeting' }, t(greetingKey(hour))),
        h('p', { className: 'xj-hero__sub' }, t('hero.sub')),
      );

      const todayView = h('div', { className: 'xj-grid' },
        h('div', { className: 'xj-col' },
          h('section', { className: 'xj-card' },
            h('div', { className: 'xj-eyebrow' }, h(TodayIcon, { size: 14 }), t('today.rhythm')),
            h('div', { className: 'xj-progress', role: 'img', 'aria-label': `${t('today.elapsed')} ${pct}%` }, blocks),
            h('div', { className: 'xj-progress__axis' },
              h('span', null, '00:00'),
              h('span', null, `${t('today.elapsed')} ${pad2(hour)}:${pad2(minute)} · ${pct}%`),
              h('span', null, '24:00'),
            ),
            h('p', { className: 'xj-card__desc', style: { marginTop: '12px' } }, t('today.rhythmNote')),
          ),
          h('section', { className: 'xj-card' },
            h('div', { className: 'xj-eyebrow' }, h(IconLeaf, { size: 14 }), t('today.sign')),
            h('p', { className: 'xj-quote' }, t(sign)),
            h('div', { className: 'xj-meta' }, t('today.signBy')),
          ),
          h('section', { className: 'xj-card' },
            h('div', { className: 'xj-eyebrow' }, h(IconSpark, { size: 14 }), t('today.quick')),
            h('div', { className: 'xj-actions' },
              variant === 'pane' ? null : h('button', { type: 'button', className: 'xj-btn xj-btn--primary', onClick: goChat }, t('today.backToChat')),
              h('button', { type: 'button', className: 'xj-btn ' + (variant === 'pane' ? 'xj-btn--primary' : 'xj-btn--ghost'), onClick: secondary.run }, secondary.label),
            ),
          ),
        ),
        h('div', { className: 'xj-col' },
          h('section', { className: 'xj-card' },
            h('div', { className: 'xj-self' },
              h(XjMark, { size: 40 }),
              h('span', { className: 'xj-self__name' }, t('today.xiaojie')),
              h('span', { className: 'xj-self__pill' }, h('span', { className: 'xj-dot' }), t('today.xiaojieStatus')),
            ),
            h('p', { className: 'xj-self__line' }, t('today.xiaojieLine')),
            h('div', { className: 'xj-chips' },
              h('span', { className: 'xj-chip' }, t('today.xiaojieTag1')),
              h('span', { className: 'xj-chip' }, t('today.xiaojieTag2')),
            ),
          ),
        ),
      );

      const memoryView = h('div', { className: 'xj-grid' },
        h('div', { className: 'xj-col' },
          h('section', { className: 'xj-card' },
            h('div', { className: 'xj-eyebrow' }, h(IconLeaf, { size: 14 }), t('tabs.memory')),
            h('h2', { className: 'xj-card__title' }, t('memory.title')),
            h('p', { className: 'xj-card__desc' }, t('memory.desc')),
            h('div', { className: 'xj-rows' },
              [
                { icon: IconPerson, title: 'memory.person.title', desc: 'memory.person.desc', tag: 'memory.person.tag' },
                { icon: IconLeaf, title: 'memory.life.title', desc: 'memory.life.desc', tag: 'memory.life.tag' },
                { icon: IconBook, title: 'memory.work.title', desc: 'memory.work.desc', tag: 'memory.work.tag' },
              ].map((row) => h('div', { key: row.title, className: 'xj-row' },
                h('span', { className: 'xj-row__badge' }, h(row.icon, { size: 17 })),
                h('span', { className: 'xj-row__body' },
                  h('div', { className: 'xj-row__t' }, t(row.title)),
                  h('div', { className: 'xj-row__d' }, t(row.desc)),
                ),
                h('span', { className: 'xj-tag' }, t(row.tag)),
              )),
            ),
            h('div', { className: 'xj-meta' }, t('memory.foot')),
          ),
        ),
      );

      const duckeggView = h('div', { className: 'xj-grid' },
        h('div', { className: 'xj-col' },
          h('section', { className: 'xj-card xj-eggcard' },
            h('div', { className: 'xj-eggcard__art' }, h(EggMascot, { size: 118 })),
            h('div', { className: 'xj-eggcard__name' }, t('duckegg.name')),
            h('div', { className: 'xj-eggcard__role' }, t('duckegg.role')),
            h('p', { className: 'xj-eggcard__line' }, t('duckegg.line')),
            h('div', { className: 'xj-chips', style: { justifyContent: 'center' } },
              h('span', { className: 'xj-chip' }, t('duckegg.tag1')),
              h('span', { className: 'xj-chip' }, t('duckegg.tag2')),
            ),
          ),
        ),
      );

      return h('div', { className: `xj-today xj-today--${variant}`, 'data-xiaojie-ui': 'today' },
        h('div', { className: 'xj-today__inner' },
          header,
          tab === 'today' ? hero : null,
          tab === 'today' ? todayView : tab === 'memory' ? memoryView : duckeggView,
        ),
      );
    }

    // ── 小部件：头部「今日」按钮、输入区下方「灵感」按钮 ─────────────────────
    function makeOpenToday(ctx) {
      return () => {
        try { ctx.sidebarRight.openTab(TAB_KIND); return; } catch (e) { /* no session / no right sidebar */ }
        try { ctx.layout.selectPanel(PANEL_ID); } catch (e) { /* ignore */ }
      };
    }

    function HeaderTodayButton({ t, onOpen }) {
      return h('button', {
        type: 'button', className: 'xj-header-today', title: t('today.openTitle'),
        'aria-label': t('today.openTitle'), onClick: onOpen,
      },
        h('span', { className: 'xj-dot', 'aria-hidden': true }),
        t('today.open'),
      );
    }

    function DockIdea({ t, onOpen }) {
      return h('div', { className: 'xj-dock' },
        h('button', {
          type: 'button', className: 'xj-idea', title: t('today.ideaTitle'),
          'aria-label': t('today.ideaTitle'), onClick: onOpen,
        }, h(IconSpark, { size: 14 }), t('today.idea')),
      );
    }

    return {
      inject: ['theme', 'slots', 'locale', 'layout', 'sidebarRight', 'sidebarRightTabs'],
      apply(ctx) {
        // 1) 文字字典
        ctx.effect(() => ctx.locale.register(NS, { zh, en }), 'xiaojie-ui: dictionaries');
        const t = ctx.locale.bind(NS);

        // 2) 颜色：语义 token 覆盖层（不改用户的 light / dark / system 选择）
        ctx.effect(() => ctx.theme.overrideTokens('@local/xiaojie-ui', tokens), 'xiaojie-ui: tokens');

        // 3) 非颜色样式：自有 .xj- 前缀样式表（0.3 起也可由 meta().stylesheets 注入）
        ctx.effect(() => {
          const tagId = '@local/xiaojie-ui/styles.css';
          const existing = document.querySelector(`style[data-plugin-css="${tagId}"]`);
          if (existing) return () => existing.remove();
          const tag = document.createElement('style');
          tag.dataset.plugin = '@local/xiaojie-ui';
          tag.dataset.pluginCss = tagId;
          tag.textContent = CSS;
          document.head.appendChild(tag);
          return () => tag.remove();
        }, 'xiaojie-ui: stylesheet');

        // 4) 品牌：侧栏品牌标 / 字标、新会话 Hero 的小桔标
        ctx.slots.inject('sidebar.brand.mark', () => ctx.slots.inject('sidebar.brand.name', function* () {
          yield ctx.slots.register({ name: 'sidebar.brand.mark', priority: -100 }, ({ size }) => h(XjMark, { size: size || 24 }));
          yield ctx.slots.register({ name: 'sidebar.brand.name', locale: NS, priority: -100 }, ({ t: tt }) => h(XjBrandName, { t: tt || t }));
        }));
        ctx.slots.inject('conversation.hero.brand.mark', () => ctx.slots.register(
          { name: 'conversation.hero.brand.mark', priority: -100 },
          (props) => h(XjHeroMark, { size: props.size || 34, className: props.className }),
        ));

        // 5) 今日页：main 的全局面板 + 侧栏入口（图标 + 标签）
        ctx.slots.inject('main', function* () {
          yield ctx.slots.register({
            name: 'main', key: PANEL_ID, locale: NS,
          }, (props) => h(TodayPage, { ...props, t: props.t || t, ctx, variant: 'page' }));
        });
        ctx.slots.inject('sidebar.panellist', () => ctx.slots.register({
          name: 'sidebar.panellist', id: PANEL_ID, order: -1,
          label: () => t('today.panel'), locale: NS,
        }, TodayIcon));

        // 6) 右栏「今日」标签页：tab 类型 + 主体 + 引导卡片
        ctx.effect(() => ctx.sidebarRightTabs.register({
          id: TAB_ID,
          kind: TAB_KIND,
          title: () => t('today.tab'),
          guide: [{
            id: 'today',
            order: 0,
            title: () => t('today.tab'),
            description: () => t('today.tabDesc'),
          }],
        }), 'xiaojie-ui: today tab type');
        ctx.slots.inject('sidebar.right.pane.tab', () => ctx.slots.register({
          name: 'sidebar.right.pane.tab', key: TAB_ID, locale: NS,
        }, (props) => h(TodayPage, { ...props, t: props.t || t, ctx, variant: 'pane' })));

        // 7) 会话头部「今日」药丸 + 输入区「灵感」药丸
        const openToday = makeOpenToday(ctx);
        ctx.slots.inject('conversation.session.header.utilities', () => ctx.slots.register({
          name: 'conversation.session.header.utilities', id: 'xiaojie-ui.today', order: 20, locale: NS,
        }, (props) => h(HeaderTodayButton, { t: props.t || t, onOpen: openToday })));
        ctx.slots.inject('conversation.composer.dock', () => ctx.slots.register({
          name: 'conversation.composer.dock', id: 'xiaojie-ui.idea', order: 20, locale: NS,
        }, (props) => h(DockIdea, { t: props.t || t, onOpen: openToday })));
      },
    };
  },
  // 0.3+：把同一份 CSS 交给模块加载器托管；0.2 会忽略这里，由 apply 里的 <style> 兜底。
  meta: () => ({
    stylesheets: {
      'xiaojie-ui.css': {
        text: () => CSS,
      },
    },
  }),
})
})();
