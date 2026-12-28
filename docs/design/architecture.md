# 架构总览

[首页](../README.md) · [决策记录](decisions.md)

## 代码导航

[后端](../../backend/app)保留三个可执行入口。 `app.main` 组装 HTTP 服务，`app.worker` 轮询任务和回执，`app.database` 管理连接与迁移。账号身份、公共契约和错误类型由各模块共用。

| 业务 | 代码职责 |
| --- | --- |
| [api](../../backend/app/api) | 对话、审批、运行记录和工作区操作路由。账号、记忆、只读行情的路由随各自模块注册 |
| [conversation](../../backend/app/conversation) | 对话编排、上下文、流式输出、中止、审批与工具调用。通过业务接口读取任务和订单 |
| [market](../../backend/app/market) | 只读行情、历史数据、标的目录和 Testnet 查询传输，不导入签名代码 |
| [execution](../../backend/app/execution) | 账户绑定、交易请求、风控、Testnet 签名和回执核对 |
| [automation](../../backend/app/automation) | 任务租约、提醒、事件、研究数据源与持续策略 |
| [experiments](../../backend/app/experiments) | 想法验证、规则回放和受限计算 |
| [knowledge](../../backend/app/knowledge) | 记忆、撤回和本地向量检索 |

[后端测试](../../backend/tests)按同名目录定位。共享替身、HTTP 调用、工作区和发布样本放在 `tests/support`，数据库用例以 `_db.py` 结尾，统一使用隔离 schema。新增任务不另建守护进程。

[前端路由](../../frontend/app)只保留页面入口、全局基础样式和 HTTP 代理。组件、样式和交互按功能放在 [components](../../frontend/components)，从 [workspace](../../frontend/components/workspace/workspace.tsx) 进入，首页自选在 [overview](../../frontend/components/overview/watchlist.tsx)，提醒与条件单在 [signals](../../frontend/components/signals/monitors.tsx)。[lib/api](../../frontend/lib/api) 集中后端请求，[lib/local](../../frontend/lib/local) 隔离本地预览逻辑，不能充当账户或交易回执。前端测试与功能对应，位于 [tests](../../frontend/tests)。

### 常用调用路径

| 从哪里查起 | 入口与实现 | 回归位置 |
| --- | --- | --- |
| 落地页、进入与返回 | [页面](../../frontend/app/page.tsx) → [按地址加载工作台](../../frontend/components/landing/entry.tsx) → [服务探测](../../frontend/lib/api/workspace-status.ts) | [导航](../../frontend/tests/workspace) |
| Overview 行情 | [自选](../../frontend/components/overview/watchlist.tsx) → [行情客户端](../../frontend/lib/api/market.ts) → [图表与缓存](../../backend/app/market/quotes.py) | [前端](../../frontend/tests/overview) · [后端](../../backend/tests/market) |
| 聊天与进度 | [聊天客户端](../../frontend/lib/api/research.ts) → [聊天路由](../../backend/app/api/research.py) → [对话编排](../../backend/app/conversation/agent.py) → [增量响应](../../backend/app/conversation/streaming.py) | [客户端](../../frontend/tests/chat) · [对话](../../backend/tests/conversation) |
| 操作提案与批准 | [条款核对](../../backend/app/conversation/tracking.py) · [意图复核](../../backend/app/conversation/intent.py) · [审批](../../backend/app/conversation/approvals.py) · [执行](../../backend/app/execution/orders.py) | [审批与执行](../../backend/tests/execution) |
| 后台任务与历史实验 | [Worker](../../backend/app/worker.py) → [任务领取](../../backend/app/automation/work.py) → [实验](../../backend/app/experiments) | [调度](../../backend/tests/automation) · [实验](../../backend/tests/experiments) |
| 身份与存储 | [账号](../../backend/app/accounts.py) · [公网限制](../../backend/app/public_access.py) · [迁移脚本](../../backend/migrations) | [接口](../../backend/tests/api) · [升级与恢复](../development/railway.md#迁移与回退) |

[根目录命令](../../Makefile)调用[本地脚本](../../scripts)。根目录的 [experiments](../../experiments/agent-selection) 只保留框架选型实验，运行中的历史实验由后端负责。[参考资料](../reference/README.md)保留外部文档和来源说明，当前功能范围以[交付验收](../development/delivery-scope.md)为准。

## 当前请求流程

下图概括[对话流程](../development/delivery-scope.md#从请求到回执)。Agent 调用受限的业务命令，服务端核验归属并返回记录。流式文本与任务、记忆和审批的持久化结果分开，断线后先核对记录。想法实验的重试去重范围见[缺陷 #12](../development/todo.md#缺陷与复测)。

Next.js 通过同源代理访问 FastAPI 的 `/api/v1`。服务端从账号和会话重建上下文。[主 Agent](../../backend/app/conversation/agent.py) 选择直接回答、澄清或调用工具。交易、提醒、任务和发布提案在写入前还要通过[意图和权限复核](../modules/agent/README.md#当前编排与复核方法)。前端轮询实验结果和工作区状态，关闭页面后独立 [Worker](../../backend/app/worker.py) 可继续运行。

```mermaid
flowchart TD
    Chat["POST /chat"] --> Agent["主 Agent"]
    Agent --> Clarify["澄清缺项，不创建任务"]
    Agent --> Read["查行情、账户或研究资料"] --> Answer["回答与来源"]
    Agent --> Research["想法验证或回测"] --> Jobs[("work_items")]
    Agent --> Observe["定时检索或纯提醒"] -->|请求明确且校验通过| Jobs
    Agent --> Review["立即交易、带订单的跟踪任务或发布策略"]
    Review --> Wait[("agent_runs 等待审批")]
    Wait -->|拒绝| End["取消请求"]
    Wait -->|批准立即交易| Exec["订单复核与执行"]
    Wait -->|批准跟踪或发布| Jobs
    Jobs --> Worker["Worker 领取到期任务"]
    Worker --> Compute["研究 Agent、回测、检索或条件求值"]
    Compute --> Report["任务结果与事件"]
    Compute -->|已获交易授权且触发| Exec
    Exec -->|签名和风控通过| Venue["Hyperliquid Testnet"]
    Venue --> Receipt["订单回执与后续对账"]
```

[审批](../../backend/app/conversation/approvals.py)只恢复一次暂停的对话。即时交易批准一笔请求，聊天杠杆条件单澄清后批准一次触发。[桌面策略拖动](../modules/strategies/README.md#从拖动到持续监控)直接走服务端 Testnet 预览和本人一次确认，无需调用策略顾问。拖动本身不授权，实际送单仍须通过[执行校验](../modules/permissions.md#当前授权方式)。前向账本和 Testnet 成交分开核对，详见[当前验证范围](../development/todo.md)。

## 产品目标

**工作区行为。** 不同会话独立生成回答，普通请求可[停止或补充引导](../modules/agent/tools.md#会话并发与引导)。Watchlist 经后端读取 [Hyperliquid Testnet 或 Yahoo Finance 行情](../modules/sources/README.md#当前接入与费用)，添加自选无需绑定账户。按[触发动作](../development/delivery-scope.md#从对话到交易账户)区分 Signals 的定时任务、价格提醒和 Tracking 的条件订单。研究与本地模拟独立于钱包。公开地址只提供账户查询，API Wallet 授权和用户审批由执行端分别校验。基线仅本机使用。

[产品范围](../development/delivery-scope.md)按用户想完成的事区分研究、历史检验、一次性跟踪、持续策略和即时交易。它们可以独立发起。查询与研究不需要先建策略，直接交易无需先做回测。只有持续策略的发布依赖已完成且有成交的历史实验。

下图描述目标模块关系，包含尚未落地的知识整合和结构化观测。实际请求以本页上方流程为准。

## 模块边界

```mermaid
flowchart LR
    Sources[数据源] -->|行情与资料| Signal[信号]
    Sources --> Research[想法验证] --> Report[研究报告]
    Report -->|用户选择新假设| Experiment
    Direct[即时交易] -->|逐次批准| Execution
    Watch -->|已批准的一次性订单触发| Execution
    Sources -->|证据| Knowledge[知识与研究]
    Knowledge -->|持续研究目标| Signal
    Knowledge -->|主观假设| Experiment[实验计划]
    Sources -->|历史快照| Replay[沙箱回测]
    Signal -->|有时点的观测| Replay
    Experiment -->|条件明确后运行| Replay
    Replay -->|可复现版本与发布申请| Strategy[策略]
    Signal -->|观测| Watch[独立跟踪与提醒]
    Signal -->|版本化观测| Strategy
    Sources -->|行情| Strategy
    Strategy -->|动作意图| Execution[风控与执行]
    Strategy -->|提出新假设| Experiment
    Execution -->|成交、持仓与盈亏| Review[策略跟踪与复盘]
    Replay --> Review
    Review -->|新想法| Knowledge
```

| 模块 | 拥有的数据 | 对外接口 |
| --- | --- | --- |
| [Agent 编排](../modules/agent/README.md) | 请求上下文、任务阶段和提案引用 | 组织上下文，调用授权工具并跟进回执 |
| [知识与研究](../modules/knowledge.md) | 用户偏好、笔记修订、论据和反例 | 按权限提供上下文与出处 |
| [数据源](../modules/sources/README.md) | 用户连接、来源策略、原始数据修订 | 按能力和时间查询或订阅 |
| [信号](../modules/signals/README.md) | 研究定义、计划、运行历史、观测与提醒 | 按版本、对象、时刻读取观测 |
| [策略](../modules/strategies/README.md) | 规则、变更集、发布版本、评估记录 | 根据输入快照返回判断和可选意图 |
| [实验与回测](../modules/backtesting.md) | 假设修订、运行记录、数据快照、代码与结果 | 隔离回放、核对账本、比较实验，提供可发布性报告 |
| [执行](../modules/execution.md) | 运行授权、额度、订单、成交、持仓及盈亏快照 | 接受意图，发布风控和执行事件，提供策略盈亏 |
| [权限与审计](../modules/permissions.md) | 授权、审批、操作回执 | 在每个入口校验身份、对象和动作 |

模块通过查询、命令和事件协作。各模块只写自己负责的数据。信号不需要知道策略的交易动作。策略求值不依赖具体供应商、模型或交易所。复盘只读历史事实，修改建议重新进入草稿。

**账户与交易分权。** [007 账户操作](../modules/execution.md#本人签名的账户操作)单独走 `/account`，服务端重建限定动作，绑定每次连接生成的标识。审批与签名分开，交易代理无权代签。先记录提交状态再请求交易所，避免断线后重复提交，代价是未知回执需人工核实。

**高级任务候选。** [008 计划](../modules/execution.md#高级自动任务)在现有 Worker 内用独立线程轮询，复用 007 的账户绑定、交易签名、对账与通知。计划保存复核版本、租约和进度，子单沿用 `trade_requests`。先在同一事务写入 `executing` 与 `submitting`，再锁定该次尝试并核验绑定后送单。以停止后续执行换取不重复送单。分腿成交不可整体回滚，轮询也无法覆盖所有瞬时价格。

## 建议部署

当前 Web、API、Worker 独立启动，PostgreSQL 保存会话、审批、任务和回执。API 直接处理即时交易审批，Worker 按到期时间领取任务并定期对账。Worker 内一个独立线程串行处理想法验证，主循环继续检查条件和对账。其他任务仍共享主循环。

**公网候选，待验收。** Railway 边缘只接 Web。Web 校验来源并携服务凭据访问私网 API。API 从浏览器会话确定访客工作区，来源 IP 用于额度控制。API 和 Worker 共用站主模型与持久额度账本，任意 `RAILWAY_` 前缀变量存在时只允许访客研究、提醒、想法验证与历史回测。服务端禁止账户查询、钱包、签名和交易任务，不能只隐藏前端入口。部署和迁移见[生产手册](../development/railway.md)。

目标是让长研究不占用交易检查与对账时间，业务写入与待投递事件同事务提交，消费者按事件 ID 去重。

## 端到端验收

本轮按[交付验收场景](../development/delivery-scope.md#交付前怎样判断通过)核对。以下补充架构验证项，包含后续设计。

- 以已接通的检索源验证关闭页面后仍按期运行。X 缺少授权时报告缺口，不能误报「没有热点」。
- 历史实验的失败、取消和修订均可追溯。
- 从策略实验发起发布，取消不启动，重复确认只生成一个运行实例。仅模拟的实例绝不送单。
- 无策略时可持续跟踪信号。保存新草稿后运行版本不变，批准后切换且额度不重置。
- 每条策略可查看实时净盈亏曲线，回测、本地回放和 Testnet 模拟盘分开展示。
- 用户之间数据隔离。刷新、重新登录、服务重启和请求超时后，状态可恢复且不重复送单。
