# 前端与流程参考

[文档首页](../README.md) · [策略跟踪](../modules/strategies/README.md) · [Agent 编排](../modules/agent/README.md)

## 落地页与新手指南

**[纯字标与聊天对齐的验收记录](../development/todo.md#桌面与模型验收)。** 落地页参考用户指定的 Cohere 和 Mobbin 视觉方向，保留 Nike 式宽重标题与 Contra 作品墙构图。`/` 以 PingAI 自己的产品画面为主，文字精简到短标题、必要标签和入口。保留中英文切换、可辨认的进入工作区操作、预览放大与键盘操作。工作区延续下方浅色布局。

- **品牌。** 全站只保留首页同款黑白 PINGAI 宽重字标，取消独立 P 图标。核对落地页顶栏、工作区加载页、侧栏展开和收起状态及四张实景预览。字标按比例显示，不截成单字母。收起时不允许回退到 P 图标，导航操作保留可访问名称。
- **桌面窗口。** 用普通、宽屏和低高度窗口分别核对，例如 1280×720、1440×900、1920×1080、2560×1440。连续拖动窗口改变宽高，确认字标、语言切换和进入工作区按钮完整可用，预览按原比例缩放，放大后仍能关闭。窗口较矮时可纵向滚动查看全部内容，无重叠、裁切或横向溢出。
- **语言。** 首次默认英文，保留手动选择。中英文界面共用同一组英文实景图。切换语言后核对缩略图与放大图仍是同一英文画面，标题、按钮和说明随界面语言切换。
- **作品内容。** 使用脱敏实景。`57c8b6e` 候选首次打开默认预览 Overview，向前、向后连续换图时过渡平滑，标题、选中项与放大图一致，后退仍恢复先前选择。研究可见问题、结论和依据。回测须来自同一次已完成的历史实验，蜡烛图、买卖点、盈亏和区间相符，保留回测标识。Ideas 可见问题、结果与时间，Overview 展示实际行情。不得把替身、虚构收益或测试订单当成真实案例。
- **隐私。** 检查缩略图、放大原图、替代文字和资源元数据，移除姓名、头像、账号、地址、余额、会话或订单编号及私人内容。展示预先脱敏的素材，落地页不为预览请求访客工作区数据。
- **双向过渡。** 从落地页进入工作台，再用工作台返回入口回到落地页，检查两向衔接平滑，无闪白、重影或重复导航。用键盘和减少动态效果设置复验，焦点可达，内容无需等待动画才能操作。检查两种语言下的标题、裁切和入口。按[入口验收](../development/delivery-scope.md#落地页与工作区入口)另测前进、后退、刷新和深链。

## Contra 浅色工作台

**桌面工作区（新增交互按[分批记录](../development/todo.md#工作区优化)验收）。** 沿用 Contra 浅色、现有组件和 `629a23e` 的 [Overview](../../frontend/components/overview/home.tsx) 四区布局，桌面上排为 Watchlist、Market Updates，下排为 Strategies、Signals。保留界面蓝灰配色。品牌按[仅保留 PINGAI 字标](#落地页与新手指南)验收。

| 依据 | 已知范围 | PingAI 对应实现 |
| --- | --- | --- |
| [Mobbin · Contra](https://mobbin.com/screens/639c8b71-704e-4e72-aa9e-f2663a9ef25b?utm_source=codex&utm_medium=ai-assistant&utm_source_platform=mcp) | 截图可见浅灰画布、白色面板、浅蓝选中态、紧凑行和细边框。登录后真实交互未验证 | [工作台样式](../../frontend/components/workspace/workbench.css)定义画布 `#f6f7fa`、白色侧栏与对话区、选中底色 `#edf2ff`、细边框 `#e4e7ed`。导航按钮最小高度 37px，悬停、选中与禁用须可分辨 |
| [shadcn/ui · sidebar-07](https://ui.shadcn.com/view/new-york-v4/sidebar-07) | 参考示例实测从 256px 收至 48px，保留图标入口 | [SideNav](../../frontend/components/workspace/navigation.tsx) 在视口至少 1051px 时从 224px 收至 64px。品牌右侧按钮切换，主内容同步让位，当前页保留浅蓝高亮、图标和可访问名称 |
| [AI Elements · Confirmation](https://elements.ai-sdk.dev/components/confirmation) | 参考对话内呈现请求、操作和结果的方式 | [ReviewAction](../../frontend/components/chat/assistant.tsx) 在原消息中选择状态，[ApprovalCard](../../frontend/components/chat/approval-dialog.tsx) 渲染复核内容。能否操作取决于服务端记录和版本 |

## 从入口到结果

序号对应[工作区验收标准](../development/delivery-scope.md#ai-入口如何联通)。组件链接用于定位实现，联调见[工作区优化](../development/todo.md#工作区优化)。

| 需求 | 用户路径与组件 | 状态与边界 |
| --- | --- | --- |
| 1、5、6 | [Workspace](../../frontend/components/workspace/workspace.tsx) → [Sessions](../../frontend/components/chat/session-list.tsx) → [对话区](../../frontend/components/chat/assistant.tsx) | 会话栏默认 170px，最窄 90px。保留独立折叠、拖动、方向键、Home / End、双击复位和窄屏单栏切换。无悬浮助手 |
| 2、3 | [useResearch](../../frontend/components/chat/use-research.ts) → [聊天客户端](../../frontend/lib/api/research.ts) | [普通正文首段与操作结果核准分开验收](../modules/agent/README.md#当前编排与复核方法)。`done` 后才保存完整回答。正文渲染 Markdown，进度按实际调用展示动作、标的（如有）、状态和结果，汇总回复用时，旧记录保留原阶段名。中断提示核对任务或订单记录，模型关闭只提示离线或提供页面入口 |
| 2 | [Agent](../../backend/app/conversation/agent.py) → [MemoryReceipt](../../frontend/components/chat/memory-receipt.tsx) | 普通提醒和定时检索可直接启动，同一会话内相同配置重试保留暂停状态。实验按澄清后的条件运行。明确长期偏好按本轮原话保存，原消息显示内容与撤回。撤回中禁用，成功显示已撤回，版本变更阻止旧操作，失败可重试 |
| 4 | 原消息 → [审批状态判断](../../frontend/lib/chat/sessions.ts) → 批准或拒绝 → 原会话回执 | 仅 `ready` 显示操作。处理中禁用，直接订单签名关闭或账户不符、策略缺执行模式时禁止批准。区分已批准、已拒绝、已失效或处理、暂时无法核实。审批结果未知先查原会话和对应业务记录，批准、送单和成交分别核对 |
| 7、8 | [Signals 与 Tracking](../../frontend/components/signals/monitors.tsx) → [任务记录](../../frontend/components/operations/operations.tsx) | Signals 定时任务和纯价格提醒整卡打开，详情中查看报告或操作。Tracking 只展示带单条件任务。无记录、无匹配、同步中断和数据过期须区分，按状态提供操作 |
| 9 | [想法实验](../../frontend/components/experiments/ideas.tsx) / [策略实验](../../frontend/components/experiments/experiments.tsx) → [看板](../../frontend/components/strategies/board.tsx) | [桌面改版](../development/delivery-scope.md#实验与策略管理)将 Ideas 和策略回测放在同一个 Experiments 入口下。点管理卡片查看详情，拖到 Testnet 直接核对默认参数并确认一次 |
| 10、13 | [偏好与 Connections](../../frontend/components/workspace/profile.tsx) → [TradingAccounts](../../frontend/components/accounts/accounts.tsx) → [TestnetPanel](../../frontend/components/accounts/testnet.tsx) | 去掉 Local account 区块。区分未连接、只读、签名可用、空记录、断线与地址不一致。账户与权限仍由服务端核验。候选[钱包流程](../development/delivery-scope.md#公网访客与钱包)区分手动签名、待签可取消、结果未知可刷新或确认停用后到官网核实、自助启用及撤权 |
| 11 | [主导航](../../frontend/components/workspace/navigation.tsx) → Notebook | 「开发中」标记居中 |
| 12、14 | [SignalBell](../../frontend/components/signals/signal-bell.tsx) → [通知列表](../../frontend/lib/signals/signal-inbox.ts) → 对应业务详情 | 移除 Activity 入口，审计独立保留。铃铛按结果筛选，按时间倒序排列。空列表无占位样例，已读写入失败提示重试 |
| 15 | [工作台样式](../../frontend/components/workspace/workbench.css) → 导航、内容区、消息和弹层 | 默认侧栏宽度与主区边距过渡 220ms，面板进入 210ms。系统开启减少动态效果时，工作台内关闭动画、过渡和平滑滚动 |

## 交互验收

**落地页与 Overview 加速 · [桌面隔离记录](../development/todo.md#工作区优化)。** 按[入口验收步骤](../development/delivery-scope.md#落地页与工作区入口)测试。真实上游性能另验。`15b2619` 的[行情客户端](../../frontend/lib/api/market.ts)已合并同标的同区间的在途请求，但[面板](../../frontend/components/overview/use-market.ts)等整组结果返回后才更新。

- 同一桌面视口、相同自选和固定响应下，对比基线与候选直接打开 `/#overview` 的冷启动和重复进入。记录可操作时间、首条有效行情、全部结果或错误可见时间和请求数。另记 `/` 到落地页可操作及点击到工作区可操作的耗时，标明样本数与失败。
- 混合正常、慢响应、空结果与失败报价，验证可用行情先显示，慢项不阻塞导航，失败项可重试。切换区间或删除自选后迟到结果不得覆盖当前列表。保留来源和报价日期，不能用空壳、示例价格或旧数据冒充首条有效行情。
- **FLOW-02 标的下拉（`e552a6c` 候选）。** 自选在前，热门预览去重。方向键移动，Home / End 到首尾，回车或空格选中，Esc 或移出焦点关闭。高亮不改变当前图表。清空自选后仍能预览，查看热门标的不写入自选，主动添加后才持久保存。
- **切图时延。** 分别计时首次选择和切回缓存标的，从选中到对应区间的有效图表出现。快速切换 `NVDA → hl:xyz:NVDA → NVDA`，再切换区间，倒序返回行情和新闻。按[图表复用边界](../modules/sources/README.md#自选搜索与新闻)核对标题、曲线、涨跌与来源，旧图不得短暂挂在新标题下。
- **[AV-02 桌面验收](../development/todo.md#alpha-vantage-优先接入)。** 同一个 `NVDA` 分别返回盘中行情和日线，核对自选主图、列表及涨跌排行各用自己的实际来源。普通代码尚无结果时标「公开行情」，不能预填供应商。搜索仍在加载或仅有错误时，回车不能误加其他标的。用中英文复核换区间、回退原因及实验报告来源。分别模拟收盘价、延迟 15 分钟、旧缓存与来源回退，核对主图、涨跌排行和聊天，不能把延迟报价标成实时。
- **[OV-02 自选](../modules/sources/README.md#自选搜索与新闻)。** 中英文分别输入 `Nvidia` 和 `NVDA`，点击或用方向键选中后按回车。未选中时直接回车不能把公司名加入自选。公开代码核价失败不保存，成功后核对去重、删除与刷新。搜索 `Apple` 时核对 `AAPL` 与 `APLE`。`BTC` 保留为加密资产，与 `BTC-USD` 去重，`hl:BTC` 可另存。快速改词或改选标的，旧响应不能覆盖新选择。公开搜索与 Testnet 目录分别验证无匹配和单侧失败。重试只请求失败的一侧，手输代码仍可核价。
- **OV-02 新闻。** 选中公开代码后默认看该标的新闻，核对来源、发布方与 UTC 时间。标题在新标签页打开 HTTPS 原文，来源标签悬停可查详情。「用 AI 分析新闻」在新对话预填当前标的，加密资产带全名，未发送时不请求模型。切换股票、ETF、加密资产不串用旧文章。Testnet 提示改选公开标的。区分空列表和可重试的读取失败。切回涨跌榜仍可选中标的。
- **双向重试。** `cb11f69` 的自选主图和涨跌排行共享 1D 行情。让五个标的首次均不可用，从主图重试只刷新选中项，从涨跌排行重试只补不可用项。任一入口成功后，两处同一标的都应恢复，长区间独立读取。
- **旧值。** `f743403` 的 Yahoo 图表在刷新期后先返回缓存并后台更新。超过刷新期 2 分钟标 `stale=true`，满 15 分钟不再沿用。主图与涨跌排行均保留报价时间 `asOf`，旧值另标服务端读取时间 `fetchedAt`，首次见旧值约 10 秒后补查一次，恢复即去掉提示。Testnet 图表的 `fetchedAt` 为空，交易核价不走此缓存。

**桌面回归方法。** 使用固定数据和临时端口，保持缩放、语言和导航状态一致，对比 `15b2619` 与候选的桌面入口和行情。沿用 1400px 桌面视口，分别用键盘和鼠标检查。截图注明版本与状态，遮去账户、个人信息和私有输入。本轮不验移动端。

**桌面进度 · [原步骤已做本机替身验证](../development/todo.md#工作区优化)，三步窗口待验收。** 按用户指定的 [Affect UI 参考](#agent-执行过程)，用固定流式事件复验[对话进度](../../frontend/components/chat/answer.tsx)。只调整消息内步骤，不恢复全局 Activity 入口。

- **Agent Trail**　回答中展开步骤，按开始顺序显示。依次查 BTC、ETH、BTC，让后发请求先返回。每次调用独立成行，开始与结果更新同一行。旧阶段事件与工具事件同时出现时不重复计数，只有旧阶段的历史仍可读。
- **三步窗口**　不足三步按实显示。第 4 步出现时默认可见第 2–4 步，第 12 步出现时可见第 10–12 步。用滚轮和键盘回看第 1 步及中间失败项。回看时新事件不抢滚动位置，回到底部继续跟随。收起再展开仍可查看全部步骤，计数按全程统计。
- **Agent Activity Log**　每行保留可公开的动作、对象、结果和状态。用 12 次并行新闻查询验证三次失败和成功返回 0 篇可区分。请求 24 根 K 线仅返回 23 根时显示 23/24，全部返回时显示 24 根。失败或未结束不冒充零结果。
- **收起与恢复**　汇总步骤数、失败数和本轮用时，结束后默认收起，用鼠标或键盘展开，列表就近滚入可视范围。停止或断流后保留已完成项，未结束项标为未完成。状态有可访问名称，不只靠颜色区分。无事件时只显示回复状态或用时，不虚构进度、总量或模型思考。
- 发送后消息平滑进入，等待与运行中的提示有呼吸和滑光。完成、失败、停止或等待本人审批时停止循环，流式更新不重播入场。新建会话平滑切到空白输入区，上一会话的进度与迟到回复仍归原会话。
- 分别用短答、长答和审批卡检查底部间距。多行输入、收起侧栏和改变窗口宽度后，末行与操作按钮完整可见，底部不贴输入框。向上阅读时不强制滚回。开启减少动态效果后用静态状态和文字保留相同信息。

1. **对话输入与卡片**　聊天内容和输入框在可用对话区内居中，两侧留白均衡。以输入框可见外框为准，助手正文、时间、进度和卡片左边线对齐左外沿，用户气泡右沿对齐右外沿。输入框紧凑，连续输入和换行时上方内容保持稳定。按[并发与引导场景](../development/delivery-scope.md#从请求到回执)验证跨会话并发、停止及补充。用短答、长文、展开进度和审批卡分别核对边线。改变窗口宽度、拖动 Sessions 或收起侧栏后再次比对。卡片分类和状态在上，标题和简短结果在下。Notebook 选择仅在界面生效，发给后端的请求不含所选内容或标识。拖动、键盘调宽、刷新、切换侧栏和减少动画时输入与审批仍可用。
2. **Markdown 与步骤**　分段返回标题、列表、表格、代码块和链接，检查未闭合标记、长行、刷新及断流。禁用可执行内容。参照 `lifestyle-v2`，逐项核对具体工具动作和计时。用含虚构敏感字段的替身事件核对进度，能区分所用工具和动作，不能泄露字段值。流式回答末尾不显示生成光标。无事件不编造过程，不显示模型推理、隐藏提示词、密钥或原始工具参数。移除查看入口后，追问仍能引用当时的数据与业务回执。
3. **实验与策略**　侧栏展开与折叠时均只有一个 Experiments 入口。切换内部 Ideas 和策略回测，核对搜索、通知、返回和刷新定位到正确页面。Ideas 仅 `Idea / Result / Time` 三列。用长问题、空结论和不同时间核对对齐与换行，键盘进入详情后仍可查标的和窗口。实验 AI 入口只预填新对话。检查回测详情来源与区间同级，移除 Strategy board 和附属小字。移动指针核对盈亏与 K 线同轴。按[管理验收](../development/delivery-scope.md#实验与策略管理)检查回测无规则快捷栏，回测和策略页均无盈亏筛选，图表保留。拖入 Testnet 只出现一次确认，不弹出顾问或模式选择。
4. **Signals 与 Tracking**　按[问法对照](../development/delivery-scope.md#从对话到交易账户)核对列表归属。核对 `Signal name` 与 `Track name`，两类详情的 `Content` 摘要应说明实际任务和触发后动作。检查长名称、无到期时间和右下操作区。分别点击标题、空白处和用键盘打开，均进入同一详情，不触发启停。聊天任务卡整卡打开同一详情，待批消息保留批准与拒绝。两类任务均按[详情与对话删除](../development/delivery-scope.md#任务删除)复验。主导航展开时核对 Notebook「开发中」标记居中。
   - **Signals**　从左侧运行列拖至右侧暂停列，再拖回恢复，刷新核对状态、原任务、频率、首次启动和到期时间。用详情操作完成同一流程。取消拖动不变更，拒绝或版本冲突时提示并恢复服务端状态。
   - **Tracking**　参照 Projects 表格的紧凑行、表头与列对齐，检查[工具栏组合筛选](../development/delivery-scope.md#tracking-组合筛选)、长条件、行情缺失和行详情。按回执核对执行状态，触发或结束不能视作成交，失败和未知可分辨。Tracking 详情无历史区，审计和成交仍可追溯。用鼠标和键盘在[数量表单](../development/delivery-scope.md#到价方向与数量填选)切换实际数量与美元名义额，检查单位、校验及最终单卡。对照[条件杠杆样本](../development/delivery-scope.md#nvda-条件杠杆)核对数量、倍数和模式，`cross=false` 须显示逐仓，不能因无 `usd` 隐藏订单。
5. **账户与通知**　确认设置只保留 Connections 与偏好，已有连接可复用。按[可选账户操作](../development/delivery-scope.md#账户操作与高级任务)核对只读提示、独立授权入口和菜单焦点。延迟账户 A 的刷新，切换到 B 或断开后再返回 A 的结果，旧余额、持仓和错误不得覆盖当前状态。工作区先断线、账户请求随后返回 401、403、409 或地址不符时，立即隐藏余额、挂单和请求。普通 503 仅标明过期并禁用操作。单独刷新账户不重载对话或任务。用固定事件逐类核对[第 12、14 项](../development/delivery-scope.md#ai-入口如何联通)。先创建、暂停、取消，核对审计保留且铃铛无新增。再投递业务结果与重要失败，重复投递不重复计数。长列表可滚动，点击定位到对应报告、任务、实验、策略或订单。同一任务连续产出两份报告时，打开较早的通知须定位到当次结果。单条和全部已读后刷新，记录仍在、未读数正确，换号不串数据。
6. **Overview 工作区**　在 Watchlist 分别查找公开代码与 Hyperliquid Testnet 市场。按[行情契约](../modules/sources/README.md#当前接入与费用)分别检查 `hl:BTC`、`hl:xyz:NVDA` 与普通代码 `NVDA`，切换区间后用 Testnet 首根开盘价复算涨跌。无匹配、行情缺失或读取失败时如实提示。优先显示本人保存的自选，手动清空后保持空列表。Market Updates 按当前标的展示新闻，涨跌排行按涨跌幅绝对值排列并显示报价日期。两块都只展示实际行情，空缺或失败时不补样例。Strategies 和 Signals 各展示最多五条，不足五条按实显示。分别点击 View all，进入对应完整列表。

[上一轮联调与复测](../development/todo.md#联调覆盖)仅作回归依据。以下保留早期参考来源，旧原型的浮窗、设置、布局及审批方式已由本页上方的候选说明取代。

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

本轮用户指定 Affect UI 的 Agent Trail 与 Agent Activity Log。沿用已有预览与项目组件，分别参考步骤层次和按时间核对操作的方式。Approval Gates 仅保留为早期参考，审批仍在对话消息内。

| 示例 | 实际核对 | 可借鉴处 |
| --- | --- | --- |
| [Agent Trail](https://www.affectui.com/components/agent-trail) | 当前步骤展开子任务，点按可收起。已完成步骤保留耗时，后续审批有独立标记 | 用真实任务事件说明进展。仅步骤总数可知时显示完成数 |
| [Approval Gates](https://www.affectui.com/components/approval-gates) | 变更卡列出差异和被阻塞步骤。点 Ask for changes 后出现修改框 | 展示具体规则变化及影响范围。要求修改仅生成新预览，重新确认后才可生效 |
| [Agent Activity Log](https://www.affectui.com/components/agent-activity-log) | 按阶段与时间列出工具操作、并行分支和关联对象 | 查询「为什么没成交」时先给结论，再按需查看当时的条件与依据 |

**边界**　Mobbin 的静态帧无法证明悬停、键盘或失败分支。撤权、过期、部分成交、断线和对账仍须按本项目规则验证。Affect UI 的三个示例在原记录中均标为 Pro，证据限于已有预览，未购买或引入组件。
