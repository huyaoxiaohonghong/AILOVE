# AILOVE Design System — MASTER Specification (Stitch Warm Editorial Atelier)

> **Single Source of Truth**：本规范与 Google Stitch 设计系统 **AILOVE — Warm Editorial Atelier**（项目 `projects/4462503942879715079` · 资产 `assets/1d28176e7ec24843ae8a913f882d91df` · 源文档 [`.stitch/DESIGN.md`](../.stitch/DESIGN.md)）双向同步，定义 AILOVE Web 管理端、AI 情感工作台与微信小程序的统一视觉语言、语义色彩、排版阶梯、组件规则与无障碍红线。

---

## 1. 领域分析与品牌中心思想（Domain & Brand Philosophy）

- **产品定位**：**AILOVE**（有温度的 AI 协同与情感陪伴平台 + 高可信度企业级管理与风控中台）。
- **双核心基因**：
  1. **温润连接（Human Warmth / Love）**：抛弃传统后台冰冷僵硬的蓝黑工控感与廉价“AI 霓虹紫粉渐变”，采用温润的**暖白羊皮纸画布（Warm Alabaster）**与极具生命力的**玫瑰珊瑚红（Rose-Coral）**作为品牌识别色，传达真诚、善意与陪伴感。
  2. **精密信任（Precision & Security）**：面向账号风控（六层正规邮箱识别、7 维行为轨迹防机器人滑块、24h 多点会话治理），通过 **1px 精致发丝边框、清晰卡片层级、高对比深墨文字、等宽数字对齐（tabular-nums）与实时状态脉动指示灯** 传达专业、可靠与可控感。
- **风格命名**：**Warm Editorial SaaS × Precision Trust Console**（温润叙事美学 × 精密信任控制台）
- **设计参数**：`density: balanced` · `motion: crisp-spring` · `surface: daylight-warm` · `contrast: WCAG AA/AAA`

---

## 2. 语义色彩系统（Semantic Color Palette）

### 2.1 画布与表面层级（Warm Silk Alabaster — Web 与小程序全端统一）
| Token | Hex | 用途 |
| --- | --- | --- |
| `--ailove-canvas` | `#FCF9F6` | 全局主背景画布（暖丝雪花石膏纸感，Web 与小程序共享） |
| `--ailove-subtle` | `#F6F3F0` | 柔和次级块、表头、思考过程折框、次级指标块 |
| `--ailove-well` | `#F0EDEA` | 凹陷分段控件轨道、轻量胶囊标签底色 |
| `--ailove-surface` | `#FFFFFF` | 卡片、侧边栏、弹窗、AI 回复浮层、表格主体面 |
| `--ailove-border` | `rgba(225, 190, 192, 0.42)` | 暖玫灰 1px 精致发丝描边 |
| `--ailove-border-strong` | `rgba(162, 15, 57, 0.24)` | 悬停/聚焦强化描边 |

### 2.2 文字与墨色阶梯（Warm Obsidian Editorial Ink）
| Token | Hex | 对比度（白底） | 用途 |
| --- | --- | --- | --- |
| `--ailove-ink-primary` | `#1C1C1A` | 17.6:1 (AAA) | 主标题、核心指标数字、重要正文 |
| `--ailove-ink-secondary` | `#594043` | 9.1:1 (AAA) | 暖玫灰副文本、表格常规内容、表单标签 |
| `--ailove-ink-muted` | `#8D7072` | 4.6:1 (AA) | 辅助说明、占位提示、时间戳 |

### 2.3 品牌主色：丝绒玫瑰红（Velvet Burgundy-Rose）
| Token | Hex | 用途 |
| --- | --- | --- |
| `--ailove-brand-50` | `#FFF1F3` | 选中菜单胶囊底色、图标微底、轻提示面 |
| `--ailove-brand-200` | `#FFDADC` | 品牌徽章描边、玫瑰高光边框 |
| `--ailove-brand-400` | `#C42E4F` | 品牌 Logo 渐变起点、趋势面积高光、用户气泡高光 |
| `--ailove-brand-600` | `#A20F39` | 主按钮背景、文字链接、小程序选中态（白字对比度 > 7.5:1，AAA） |
| `--ailove-brand-700` | `#7E0B2B` | 主按钮 Hover / Active 按压深色态 |
| `--ailove-accent-amber` | `#8B5000` / `#FFF3E4` | 辅色暖香槟琥珀（管理员标识、品牌光晕） |

### 2.4 功能语义色（Harmonized Status Tokens）
| 语义 | 前景色 | 浅底色 | 描边色 | 典型场景 |
| --- | --- | --- | --- | --- |
| Success | `#005D43` | `#E8FBF3` | `#92F6CD` | 邮箱通过、服务健康、Knowledge Wiki Skill 引用溯源 |
| Warning | `#8B5000` | `#FFF6E8` | `#FFD6A5` | 降级运行、无痕倾诉模式、管理员标识 |
| Danger | `#BA1A1A` | `#FFF1F2` | `#FECDD3` | 域名邮箱拦截、禁用、踢下线、机器人拦截 |
| Info | `#594043` | `#F0EDEA` | `#E5E2DF` | 中性标签、系统来源、常规信息 |

---

## 3. 排版与字阶规范（Typography & Scale — Zero 3P Fonts & Nano Banana 3 Wordmarks）

- **品牌专属艺术字标（Nano Banana 3）**：浅/深双色高清编辑风 `"AILOVE"` 衬线字标（`admin-web/src/assets/nb-brand/wordmark-dark.png` 与 `wordmark-light.png`），用于侧边栏与登录叙事面板，零第三方字库依赖。
- **编辑衬线标题（Editorial Display）**：`Georgia, 'Songti SC', 'STSong', serif`（纯系统原生字体栈，零阻塞外链字体，页面主标题使用 `-0.02em` 负字距）。
- **界面与正文（UI & Body）**：`system-ui, -apple-system, BlinkMacSystemFont, 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif`。
- **数据 / 评分 / IP / 代码字体**：`ui-monospace, Menlo, Consolas, monospace` + `font-variant-numeric: tabular-nums`。
- **定制图标资产（Nano Banana 3 Phase 1 + Phase 2 全量收官）**：
  - Web 管理端（`admin-web/src/assets/nb-icons/`）：全部 30 枚核心菜单、状态指标、滑块/抽屉控制与高频操作图标（Zero `@element-plus/icons-vue` 源码直接引用）。
  - 品牌字标与徽章（`admin-web/src/assets/nb-brand/` 与 `admin-web/public/favicon.png`）：浅/深双色艺术字标 `wordmark-dark/light.png`、丝绒玫瑰珐琅品牌徽章 `brand-emblem.png` 与静态 PNG Favicon。
  - 微信小程序（`miniprogram/assets/icons/`）：6 枚自定义 TabBar 图标（`home/chat/profile` 与 `-active`，单张均 `< 7KB`）、8 枚首页与个人中心插画功能图标（`feature-*.png`）及品牌徽章 `brand-emblem.png`。

| 级别 | 字号 | 字重 | 行高 | 字距 | 场景 |
| --- | --- | --- | --- | --- | --- |
| Display | `28px` | `700` | `1.22` | `-0.025em` | 登录品牌展示大标题、KPI 核心数值 |
| Page Title | `22px` | `700` | `1.3` | `-0.02em` | 各业务页顶部主标题 |
| Section | `16px` | `600` | `1.4` | `-0.01em` | 卡片分区标题、弹窗标题 |
| Body | `14px` | `400/500` | `1.58` | `0` | 表格正文、表单输入、对话气泡 |
| Caption | `12px` | `400/500` | `1.45` | `0.01em` | 字段副标题、风控解释、辅助元信息 |

---

## 4. 圆角、阴影与动效规范（Geometry & Motion）

- **圆角体系**：`--radius-sm: 8px`（按钮/输入框）、`--radius-md: 12px`（内部面板/提示框）、`--radius-lg: 16px`（主卡片/弹窗）、`--radius-xl: 22px`（认证主容器）、`--radius-pill: 999px`（徽章与切换胶囊）。
- **轻盈弥散阴影**：
  - `--shadow-card`: `0 1px 2px rgba(26, 22, 29, 0.04), 0 8px 24px -12px rgba(26, 22, 29, 0.06)`
  - `--shadow-elevated`: `0 12px 36px -8px rgba(26, 22, 29, 0.12), 0 2px 8px rgba(26, 22, 29, 0.05)`
  - `--shadow-brand`: `0 8px 20px -6px rgba(200, 53, 83, 0.38)`
- **动效曲线**：`--ease-spring: cubic-bezier(0.22, 1, 0.36, 1)`，过渡时长 `160ms ~ 240ms`，尊重 `@media (prefers-reduced-motion: reduce)`。

---

## 5. 反模式清单与无障碍检查（Anti-Patterns & A11y Guardrails）

- **禁止**：默认高饱和紫蓝渐变、过重黑灰导航栏压迫感、无边框白卡片融进白底、同一页面出现超过 3 种高饱和色、阻塞渲染的海外 CDN 字体。
- **必须满足**：
  - 正文与按钮文字对比度 ≥ `4.5:1`（主标题 ≥ `12:1`）；
  - 所有输入框、按钮与交互控件具备清晰的 `:focus-visible` 玫瑰红外轮廓环；
  - 关键数值（评分、会话数、剩余时间）统一启用 `tabular-nums`；
  - 移动端 / 窄屏（`< 900px`）自动折叠登录分屏左侧面板，表格与表单保持舒适内边距。
