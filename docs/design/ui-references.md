# 前端与流程参考

[文档首页](../README.md) · [策略跟踪](../modules/strategies/README.md) · [Agent 编排](../modules/agent/README.md)

## Contra 浅色工作台

**2026-12-27 · 用户确认采用 Contra 浅色方向，不采用深色主题。** 下表区分参考证据与 PingAI 在 `958de10`、`8ef0fb7` 的实现。参考示例的尺寸与状态不直接充当本项目的验收结果。

| 依据 | 已知范围 | PingAI 对应实现 |
| --- | --- | --- |
| [Mobbin · Contra](https://mobbin.com/screens/639c8b71-704e-4e72-aa9e-f2663a9ef25b?utm_source=codex&utm_medium=ai-assistant&utm_source_platform=mcp) | 截图可见浅灰画布、白色面板、浅蓝选中态、紧凑行和细边框。登录后真实交互未验证 | [工作台样式](../../frontend/app/workbench.css)定义画布 `#f6f7fa`、白色侧栏与对话区、选中底色 `#edf2ff`、细边框 `#e4e7ed`。导航按钮最小高度 37px，悬停、选中与禁用须可分辨 |
| [shadcn/ui · sidebar-07](https://ui.shadcn.com/view/new-york-v4/sidebar-07) | 参考示例实测从 256px 收至 48px，保留图标入口 | [SideNav](../../frontend/components/navigation.tsx) 在视口至少 1051px 时从 224px 收至 64px。品牌右侧按钮切换，主内容同步让位，当前页保留浅蓝高亮、图标和可访问名称 |
| [AI Elements · Confirmation](https://elements.ai-sdk.dev/components/confirmation) | 参考对话内呈现请求、操作和结果的方式 | [ReviewAction](../../frontend/components/assistant.tsx) 在原消息中选择状态，[ApprovalCard](../../frontend/components/approval-dialog.tsx) 渲染复核内容。能否操作取决于服务端记录和版本 |

## 从入口到结果

下面按[15 项需求](../development/delivery-scope.md#ai-入口如何联通)的序号定位代码。00 已在 Chrome 联调，具体覆盖范围见[联调记录](../development/todo.md#联调覆盖)。

| 需求 | 用户路径与组件 | 状态与边界 |
| --- | --- | --- |
| 1、5、6 | [Workspace](../../frontend/components/workspace.tsx) → AI Workspace → [SessionList 与 SessionResize](../../frontend/components/session-list.tsx) | 悬浮助手已移除。Sessions 与主导航独立。默认 258px，下限 205px，上限取 460px 和容器宽度 44% 中较小者。拖动或左右键调节，方向键步长 16px，Home / End 到两端，双击复位。宽度存本机。工作区宽度不超过 775px 时列表和对话择一显示 |
| 2、3 | [Assistant](../../frontend/components/assistant.tsx) → [useResearch](../../frontend/components/use-research.ts) → [聊天客户端](../../frontend/lib/research.ts) | 发送后等待，NDJSON 的 `delta` 只预览，`done` 才写入完整回复。也接受 JSON。断流时提示先核对活动。手动重试须核对是否复用运行中实验。模型关闭时只提示离线或提供页面入口，不伪造执行结果 |
| 2 | [Agent](../../backend/app/agent.py) → [MemoryReceipt](../../frontend/components/memory-receipt.tsx) | 普通提醒和定时检索可直接启动，同一会话内相同配置重试保留暂停状态。实验按澄清后的条件运行。明确长期偏好按本轮原话保存，原消息显示内容与撤回。撤回中禁用，成功显示已撤回，版本变更阻止旧操作，失败可重试 |
| 4 | 原消息 → [审批状态判断](../../frontend/lib/sessions.ts) → 批准或拒绝 → 原会话回执 | 仅 `ready` 显示操作。处理中禁用，直接订单签名关闭或账户不符、策略缺执行模式时禁止批准。区分已批准、已拒绝、已失效或处理、暂时无法核实。审批结果未知先查 Activity，批准、送单和成交分别核对 |
| 7、8 | Signals 的定时研究和 Tracking 的价格条件共用 [WatchList](../../frontend/components/watch-list.tsx) → [WorkCard](../../frontend/components/operations.tsx) | 全部、运行中、已暂停、已结束可筛选。分开显示加载、无记录、无匹配、工作区离线和同步中断。同步中断可重试。主列表直接展示，往期报告保留展开入口，UTC 条件可看历史模拟 |
| 9 | Experiments → [IdeaList](../../frontend/components/operations.tsx) 或 [Experiments](../../frontend/components/experiments.tsx) → Strategies 的 [StrategyBoard](../../frontend/components/board.tsx) | 想法实验与策略实验切换时清空搜索。看板只留模拟盘、本地预览和废弃列。发布仍需复核，本地预览不能送单 |
| 10、13 | 设置 → [偏好与 Connections](../../frontend/components/profile.tsx) → [TradingAccounts](../../frontend/components/accounts.tsx) → [TestnetPanel](../../frontend/components/testnet.tsx) | 设置仅两项。复用同账号的 Testnet 连接，区分未连接、只读和签名状态。账户页有加载、无记录、断线和同步失败提示。失败时已有值可能过期，不能用样例补齐 |
| 11 | [Notebook](../../frontend/components/notebook.tsx) 中栏 Chat ↔ Sessions | 左侧保留来源，选择历史会话返回对应对话。Notebook 独立保存会话与勾选来源，不使用工作区拖宽控件 |
| 12、14 | [Activity](../../frontend/components/activity.tsx) 时间线与 [SignalBell](../../frontend/components/signal-bell.tsx) 通知 | 活动合并非样例本地事件与服务端记录，可按 AI、本人、系统筛选。[通知列表](../../frontend/lib/signal-inbox.ts)合并服务端事件与用户本地投递，过滤内置样例，按时间倒序排列。列表限高可滚动，单条或全部已读保留记录，写入失败提示重试 |
| 15 | [工作台样式](../../frontend/app/workbench.css) → 导航、内容区、消息和弹层 | 默认侧栏宽度与主区边距过渡 220ms，面板进入 210ms。系统开启减少动态效果时，工作台内关闭动画、过渡和平滑滚动 |

## 交互验收

00 已完成临时端口浏览器联调。以下步骤用于复验，逐项证据见[联调覆盖](../development/todo.md#联调覆盖)。[缺陷 #12、#13、#14](../development/todo.md#缺陷与复测)仍待 00 记录最终结论。

1. **布局**　用宽桌面和窄窗口分别核对底色、选中行、文字对比与细边界。连续折叠主导航、拖动 Sessions、用方向键和 Home / End 调整宽度，刷新核对后双击复位。核对宽度边界、图标提示、长标题、输入区和焦点。打开减少动态效果后重复切页。
2. **对话**　固定响应分段到达，中途切换会话、断线、刷新。在实验启动后、收到 `done` 前断流再重试，核对任务 ID 和数量。分别验证明确长期偏好、拒绝保存和否定提醒。用旧版本撤回记忆，再从另一账号读取，检查冲突与隔离。
3. **授权**　用替身依次覆盖拒绝、批准、过期、同会话追问失效、重复点击、断线无法核实。检查旧卡不可执行、已启动任务继续、已提交订单不被撤销。核对[完整交易证据要求](../development/delivery-scope.md#3-聊天到-testnet-成交回显)。
4. **业务页**　用空、单条、多条及失败数据逐页复验。核对筛选结果、来源实验、Notebook 会话、账户与连接状态。用 40 条通知检查滚动，打开来源、全部已读再刷新，核对已读项仍在且未读数同步。验收真实通知须排除样例、串号和重复计数。

角色分工、检查结果与未验项见[验收进度](../development/todo.md#工作区优化)。以下保留早期参考来源，旧原型的浮窗、设置、布局及审批方式已由本页上方的候选说明取代。

## 桌面 Web 参考补充 · 2026-12-26

早期双栏原型将会话放在 AI Workspace，曾试用左下角浮窗。列表搜索参考 Railway Projects 截图，采用 `/` 聚焦、Esc 清空、⌘K 或 Ctrl+K 全局搜索。

| Mobbin 公开页面 | 可借鉴的细节 |
| --- | --- |
| [Zendesk 助手](https://mobbin.com/explore/screens/6aa2b7a2-7ce5-4720-8303-a35aa61514c7) · [Midday](https://mobbin.com/explore/screens/cceb07e3-fe40-42ad-a910-65c2ca0ec054) · [Notion AI 流程](https://mobbin.com/explore/flows/98e69d00-b9be-4e8c-a6b2-4a4ef85d9f76) | 早期曾比较右侧停靠与左侧浮窗。收起时保留小入口，展开后提供与当前页面有关的提问、输入区和结果 |
| [Plane 看板](https://mobbin.com/explore/screens/69990ffa-9153-4bf1-bb53-87317f9e040f) · [Attio](https://mobbin.com/explore/screens/143b6fb5-837a-482a-bccc-1ea155e68603) · [Height](https://mobbin.com/explore/screens/5bfac39b-f0eb-4f40-9b6e-486f2d018979) | 列头提供状态和数量，整卡进入详情。实验报告用完整页面容纳 K 线、交易明细与假设 |
| [Vercel 账户](https://mobbin.com/explore/screens/663bff42-ea0b-4316-b176-1320079a9cb3) | 参考左上角紧凑的头像和名称组合，按用户要求放到侧栏左下角 |
| [Fey 行情](https://mobbin.com/explore/screens/dc5328bd-98d9-46b1-9b18-7ee5805fb878) | 左侧给曲线和持仓类信息更多宽度，右侧保留可快速浏览的资讯 |
| [Oyster 通知](https://mobbin.com/explore/screens/4139caa6-a5f2-4cff-a6c4-72253aa16a85) | 在同一列表突出未读，时间右对齐，详情按需展开 |
| [ChatGPT 会话导航](https://mobbin.com/explore/flows/c791f834-55e9-4653-ae62-47a752b9b8db) 与 [OpenAI Platform 历史](https://mobbin.com/explore/screens/a25d8e16-1861-48c6-bf09-618378fc42f0) | 参考会话恢复路径。工作区和笔记本的历史分开显示，各自支持搜索 |

## 账户、笔记与会话

| 参考与证据 | 早期原型交互 |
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
