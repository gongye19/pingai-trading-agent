# 前端与流程参考

[文档首页](../README.md) · [策略跟踪](../modules/strategies/README.md) · [Agent 编排](../modules/agent/README.md)

2026-12-25 · 已按确认的参考制作[双语交互原型](../../README.md#体验工作区)。下表记录所查看的 Mobbin 公开流程与 Affect UI 示例。截图只供本地评审。

## 个人偏好 · 2026-12-26

桌面 Web 点击左下角账户，菜单向上弹出。市场和语言可直接切换，头像区与齿轮分别打开资料和设置。Profile 提供美股、虚拟资产、两者都关注三种选择，界面语言可选简体中文或英文。初始值为美股和英文，确认保存后立即生效。Settings 集中管理模型、钱包、Hyperliquid 测试网配置和工作区状态。模型与账户仅保存非凭据配置草稿，API 状态只反映工作区后端。

首页的自选、资讯、策略和信号按关注范围展示，同时关注时汇总两个市场。其余模块与搜索共享一套记录。实验按标的选择交易时段，看板按每张卡片的标的判断测试网资格。语言选择不改写用户内容。

## 当前原型 · 2026-12-26

侧栏的 Strategies 入口提供看板和实验库两个视图。点击整张卡片进入详情，实验独立成页，可刷新或返回来源视图。AI Workspace、笔记与信号都可以带原文进入实验。[本地体验](../../README.md#体验工作区)列出操作步骤。

| 入口 | 已实现的交互 | 预览边界 |
| --- | --- | --- |
| [Signals](../modules/signals/README.md) | 输入任务，核对计划、频率、时区和通知偏好，预览后保存。研究任务与简单价格提醒分组，详情可查手动预览和修订历史 | X 与新闻展示样例，未知来源标记缺数据。仅浏览器内通知，未启用后台采集 |
| [Experiments](../modules/backtesting.md) | 澄清跌幅基准和区间，展开交易假设，确认后计算，保留取消、重跑和发布记录。研究问题可记录事件和观察值 | 有限本地解析。单标的价格实验采用固定合成日线，收盘判断、下次开盘模拟成交，忽略费用和滑点。手填事件收益只支持描述统计 |
| [Strategies](../modules/strategies/README.md) | 实验、模拟盘、实盘、废弃四列共用拖放和菜单规则。只能从运行中的数字资产 Testnet 模拟卡复核 Mainnet 草稿。原卡保留 | 无远程实例、账户连接或订单。美股卡片仅支持本地回放 |
| Overview 与 Activity | 首页上方为 Watchlist 单标的曲线和可提问的 Market updates，下方等分给 Strategies 和可滚动的 Signals 消息流。盈亏曲线在策略详情，历史记录在 Activity | 行情和问题回答使用示例数据，未知问题可转入 AI 工作区。API 只用于连接状态 |

Watchlist 复用盈亏图的区间选择、指针和键盘交互。下拉切换标的，显示所选区间的涨跌和开高低价格。移除当前标的后显示首个可见自选，清空后可直接添加。Signals 按时间展示研究结果和满足条件的提醒，向下浏览时暂缓插入新消息，点击提示回到最新。内置任务仅做有限回放，任务状态在管理页查看。

## 桌面 Web 参考补充 · 2026-12-26

继续沿用浅色双栏。去掉每日简报后，两组卡片直接相接。全局侧栏只列产品模块，最近对话和搜索历史移入 AI Workspace。搜索仍可通过 ⌘K 或 Ctrl+K 打开。全局助手位于左下角账户上方，展开为可拖动的浮窗，保持页面原宽，保留当前任务、执行步骤和停止操作。敏感操作在原页面复核。

| Mobbin 公开页面 | 可借鉴的细节 |
| --- | --- |
| [Zendesk 助手](https://mobbin.com/explore/screens/6aa2b7a2-7ce5-4720-8303-a35aa61514c7) · [Midday](https://mobbin.com/explore/screens/cceb07e3-fe40-42ad-a910-65c2ca0ec054) · [Notion AI 流程](https://mobbin.com/explore/flows/98e69d00-b9be-4e8c-a6b2-4a4ef85d9f76) | 早期参考右侧停靠，现改为左侧浮窗。收起时保留小入口，展开后提供与当前页面有关的提问、输入区和结果 |
| [Plane 看板](https://mobbin.com/explore/screens/69990ffa-9153-4bf1-bb53-87317f9e040f) · [Attio](https://mobbin.com/explore/screens/143b6fb5-837a-482a-bccc-1ea155e68603) · [Height](https://mobbin.com/explore/screens/5bfac39b-f0eb-4f40-9b6e-486f2d018979) | 列头提供状态和数量，整卡进入详情。实验报告用完整页面容纳 K 线、交易明细与假设 |
| [Vercel 账户](https://mobbin.com/explore/screens/663bff42-ea0b-4316-b176-1320079a9cb3) | 参考左上角紧凑的头像和名称组合，按用户要求放到侧栏左下角 |
| [Fey 行情](https://mobbin.com/explore/screens/dc5328bd-98d9-46b1-9b18-7ee5805fb878) | 左侧给曲线和持仓类信息更多宽度，右侧保留可快速浏览的资讯 |
| [Oyster 通知](https://mobbin.com/explore/screens/4139caa6-a5f2-4cff-a6c4-72253aa16a85) | 在同一列表突出未读，时间右对齐，详情按需展开 |
| [ChatGPT 会话导航](https://mobbin.com/explore/flows/c791f834-55e9-4653-ae62-47a752b9b8db) 与 [OpenAI Platform 历史](https://mobbin.com/explore/screens/a25d8e16-1861-48c6-bf09-618378fc42f0) | 参考会话恢复路径。工作区和笔记本的历史分开显示，各自支持搜索 |

## 列表搜索与悬浮助手

参考用户的 Railway Projects 截图。Signals、实验库和看板沿用浅色主题，标题栏右侧共用 `ListTools`，同组按钮按最长标签等宽排列，右上角是信号铃铛。按 `/` 聚焦，Esc 清空，⌘K 或 Ctrl+K 保留全局查找。搜索与状态过滤同时生效，清空后恢复当前筛选。实验与任务由 AI Workspace 发起，策略从实验发布。

全局助手收起时可拖动按钮。轻点展开，拖动时不触发点击，切换页面保留位置，刷新后复位。展开后标题栏仍可拖动，缩小窗口后按钮保持可见。Notebook 和 AI Workspace 共用 `SessionList`，对话记录与引用范围分开。验收时切换会话后核对勾选来源，刷新再核对，检查删除来源后不再显示相应摘录。

## 账户、笔记与会话

| 参考与证据 | 当前交互 |
| --- | --- |
| [Vercel 团队发布的新版菜单截图](https://community.vercel.com/t/how-to-log-out/1069) | 补充参考用户的三张 Vercel 截图。左下角显示头像与更多。菜单只保留身份、设置齿轮、市场和语言。整页设置左侧有返回、个人资料、连接管理和工作区，右侧卡片分别保存。点击外部或 Esc 关闭，方向键移动焦点。没有虚构退出、订阅或团队操作 |
| [NotebookLM 的三栏设计](https://blog.google/innovation-and-ai/models-and-research/google-labs/notebooklm-new-features-december-2024/) · [Obsidian 编辑器](https://obsidian.md/)与[反向链接](https://help.obsidian.md/plugins/backlinks) | 按用户补充的两张截图，左侧在来源目录和会话间切换，可勾选资料，中间保留对话，写作时右侧展开文档。居中弹窗提供上传、链接和粘贴入口，保留反向链接 |
| [Codex 的会话组织](https://openai.com/index/introducing-the-codex-app/) · [Claude Desktop 的新对话与最近记录](https://support.claude.com/en/articles/18694317-get-started-with-the-new-look-in-claude) | 按用户补充的两张桌面截图调整。切换到工作区不改变主导航状态。独立的左栏常驻置顶与最近会话，可搜索、折叠。右侧欢迎语居中，示例在底部输入框上方，选中后仅填入草稿。会话切换不改变实验归属 |

Vercel 菜单依据公开截图，其他流程参考产品说明和公开示例。未登录上述产品验证私有工作区。键盘、拖动、提交和返回流程以 PingAI 本地浏览器测试为准。

## 工作区和操作流程

| 来源 | 观察到的界面与顺序 | 对 PingAI 的启发 |
| --- | --- | --- |
| [Origin · Portfolio](https://mobbin.com/explore/screens/233d28d0-9730-4e3b-bbe0-caaed0ae3e5f) | 浅色侧栏、账户摘要、大幅曲线与周期选项，持仓在下方，另有提问入口 | 优先参考主图和明细的层级。我们展示所选策略的累计净盈亏，避免混入账户余额和营销区块 |
| [Fey · Watchlist](https://mobbin.com/explore/screens/64282196-4e6c-4590-a0d1-07bde4e4819b) | 图表和摘要旁有紧凑的关注列表，标的、价格、涨跌按列对齐 | 参考信号列表密度，比较当前值、变化和时效。无需引入整套深色行情终端 |
| [Notion · Asking Notion AI](https://mobbin.com/explore/flows/98e69d00-b9be-4e8c-a6b2-4a4ef85d9f76) | 第 1–3 帧依次为首页输入区、填入问题、带引用的回答和保存入口 | 为模糊观点保留笔记与继续研究的出口，用户决定何时建立信号 |
| [Coinbase · ETH 右栏](https://mobbin.com/explore/flows/9a5d5760-a366-40b3-946a-4a160f7c3359) | 第 1–4 帧输入金额、选择资产并返回。第 5 帧复核。第 6–7 帧分别显示已提交和成功。第 8 帧返回首页 | 优先参考右栏保留主图的做法。策略启用、订单提交、实际成交分别取业务回执 |
| [Coinbase · 弹窗对照](https://mobbin.com/explore/flows/b77827dd-1085-4d6e-90b6-caf726e3327d) | 第 1–5 帧从首页打开交易弹窗，修改金额与标的。第 6–9 帧展示预览、加载、成功和交易详情入口 | 短确认可借鉴。多次修改规则时遮挡主页面，不利于对照回测 |

## Agent 执行过程

| 示例 | 实际核对 | 可借鉴处 |
| --- | --- | --- |
| [Agent Trail](https://www.affectui.com/components/agent-trail) | 当前步骤展开子任务，点按可收起。已完成步骤保留耗时，后续审批有独立标记 | 用真实任务事件说明进展。仅步骤总数可知时显示完成数 |
| [Approval Gates](https://www.affectui.com/components/approval-gates) | 变更卡列出差异和被阻塞步骤。点 Ask for changes 后出现修改框 | 展示具体规则变化及影响范围。要求修改仅生成新预览，重新确认后才可生效 |
| [Agent Activity Log](https://www.affectui.com/components/agent-activity-log) | 按阶段与时间列出工具操作、并行分支和关联对象 | 查询「为什么没成交」时先给结论，再按需查看当时的条件与依据 |

**边界**　Mobbin 的静态帧无法证明悬停、键盘或失败分支。撤权、过期、部分成交、断线和对账仍须按本项目规则验证。Affect UI 的三个示例均标为 Pro，本轮只看预览，未购买或引入组件。
