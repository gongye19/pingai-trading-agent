# 工具调用与持续维护

[Agent 编排](README.md) · [Signal DSL](../signals/dsl.md) · [Strategy DSL](../strategies/dsl.md) · [审批与审计](../permissions.md)

**本机实现**　进入模型流程后由模型选择工具。`8831c09` 由模型用 [`ask_details`](README.md#当前编排与复核方法)请求澄清，服务端核对条款并决定可展示的答复。读工具的结果都会回传给模型，分为四组：
- 行情：`quote`、`price_history`（标明日线来源和被丢弃的行）、`search_symbols`。
- Hyperliquid Testnet：`find_market`、`market_snapshot`、`candles`、`funding_history`、`order_book`，以及账户相关的 `testnet_account`、`testnet_history`（成交、资金费、历史订单、挂单、手续费、净值）和 `order_status`。
- 工作区与计算：`workspace_records`、回测账本 `experiment_ledger`，以及在 Monty 沙箱中计算的 `analyze`。
- 研究工具包括 `news`、`crypto_sentiment`、`defi_overview`、`treasury_yields`。本机 `fundamentals(ticker)` 与个股 `news` 可用 Alpha Vantage。`quote`、`price_history` 和 `search_symbols` 的行情扩展见[选源与回退](../sources/README.md#选源与回退)。
- `web_search`、`news_search`、`x_posts`、`search_trends` 和 `fundamentals` 的 treg 路径可能计费，每轮最多 5 次，每次上限 0.02 美元。与 Alpha Vantage 的每进程请求上限分开计算。

写工具：
- `prepare_action`：危险操作（下单、平仓、止盈止损、改单、撤单、全部撤单、调杠杆、带下单的跟踪任务、发布策略）会暂停本轮运行，在原对话中请求审批。用户批准后执行并继续回答。其他卡片直接返回。
- [条件杠杆](../execution.md#tracking-条件杠杆)　条件买卖中的杠杆是同一 `alert` 的执行条款。对未指定方向的「到价就买」，按[最新 Testnet 中间价与数量表单](../../development/delivery-scope.md#到价方向与数量填选)补齐条件，明确方向优先。缺信息时先澄清，禁止拆成即时 `leverage` 或 `order`。本人批准只启动监控，不能回复已调杠杆或成交。
- `propose_strategy`：先核对用户选择的历史区间，再预取行情并开始回测。
- `validate_idea`：按同一规则核对区间，再交给后台 Agent 验证。
- `suggest_memory`：提出记忆建议。

`prepare_action` 在本轮操作记录已达 4 条时拒绝新增，想法验证上限为 3 项，每次只等待一项审批。主 Agent 和研究 Agent 的读取预算分别由 [reads.py](../../../backend/app/conversation/reads.py) 和 [ideas.py](../../../backend/app/experiments/ideas.py) 设定。主 Agent 读取预算耗尽后隐藏读工具，最后一次请求关闭 GLM 思考并移除历史推理。工具错误分为 `venue_unsupported`、`not_implemented`、`data_issue`、`policy_blocked` 和 `unavailable`，模型据此区分平台不支持和产品未实现。模型没有审批能力，[意图表](../../../backend/app/contracts.py)同时驱动校验和模型看到的参数说明。下表为当前接口。

| /api/v1 路径 | 边界 |
| --- | --- |
| GET operations、account | 当前账号的任务、最近事件、订单回执和未读，或绑定的 Testnet 账户快照 |
| POST wallet、read | 绑定或清除公开地址，按事件或全部标为已读 |
| POST chat | 根据问题与会话 ID 组织上下文。回答、后台任务和待审批请求分别返回 |
| POST prepare | 界面通过同一业务分发器准备卡片，界面直接复核，不创建暂停的 Agent 运行 |
| POST chat/approve | 对暂停的运行批准或拒绝，每次运行只能决定一次，跨账号拒绝，过期返回 409 |
| POST command | 按对象 ID 和 revision 校验状态，拒绝旧卡片 |
| POST trade | 复核单个请求或只读对账。交易参数取自服务端，不能通过确认请求修改 |

同一会话最多提供 12 条已启动或暂停的任务摘要。模型另可通过账户与工作区读取工具获取地址、订单和成交回执。签名密钥不进入模型上下文。

## 桌面工作区的任务和实验

- 用户控制 Tracking 或 Signals 时，由解读给出操作与筛选条件，服务端查出任务并直接给出卡片，模型不调用 `prepare_action` 控制，也不选编号（INT-02 S3b-1）。以下规则仍适用：按工作区核对未删除的提醒与定时研究。Tracking 只含带方向字段 `side` 的条件单，暂停也在内。其余提醒和定时研究归 Signals。类别、标的、数量或版本不一致时澄清。一次最多准备四张卡，逐张确认。删除使用 `prepare_action(kind="delete", target=…)`，再由用户触发 `POST command` 并提交 `id`、`revision` 和 `action="delete"`。仅本人非草稿提醒及研究任务可删除，已结束也可。旧版本、重复删除返回 409，跨账号返回 404。保留通知、审计和已提交的交易。
- 想法与回测的条款以服务端草案为准（INT-02）。区间须有用户原话引文，或由模型用 `offer_terms` 只为缺项给出建议、服务端复述后由用户确认。`propose_strategy` 与 `validate_idea` 的参数必须与草案一致，显式对比基准必须包含在标的中，被拒后本轮不再提供启动工具。持有期、指标周期和检查频率不能当作回测范围。原问题取自草案创建时的提问，只在本人的想法卡片与列表显示，旧记录可缺省。
- 价格提醒和条件单的条款也以服务端草案为准（INT-02 S2）。`prepare_action(kind="alert")` 的标的、触发价、方向、买卖、金额与单位、杠杆、保证金、有效期和频率须与草案一致。金额须带美元或数量单位，按张下单须给出每张实际数量。`ask_details(intent="conditional_order")` 只返回服务端按草案生成的问题或复述，不采用调用里的条款。
- 定时新闻检索同样以服务端草案为准（INT-02 S3a）。`prepare_action(kind="task")` 的检索词、来源、频率或每天时间与时区须与草案一致，不能带标的、买卖、触发价或金额。提醒和条件单的市场为现货时不创建，也不改成永续。明确要永续而标的未在 Hyperliquid 上市，或市场查询失败时，也不创建。条件单表单带 `market: "perp"`。
- 用户明确要求分析已有实验时，会话仅提供 `workspace_experiments()` 与本地 `analyze`。前者复用本轮上下文 `workspaceExperiments`，仅含当前用户最近完成的想法和策略回测各六项，按完成时间倒序。只投影结构化标的、区间、规则和指标，省略原问题、源码、自由文本和逐笔明细。不会读取原会话、记忆、外部行情或账户，也不覆盖原有审批。后续验证需要另行选择区间。

## 会话并发与引导

**会话隔离（#30）。** `GLM_CONCURRENCY` 默认值为 3，可显式配置。同一工作区的不同会话可并发，每个会话同时最多一个回答。

- 普通 `POST /api/v1/chat` 可附 `request_id`（UUID）和 `prior_questions`（字符串列表）。中途补充时，结合此前提问和本次补充作答，按最新更正处理冲突。
- 同一账号、会话和 `request_id` 只处理一次，数据库记录跨进程生效。原样重发返回 409，流式返回错误事件，不会再次调用模型或启动任务。
- `POST /api/v1/chat/stop` 仅停止当前工作区、会话和请求 ID 均匹配的普通回答。旧请求不能停止新回答。停止请求由当前 API 进程按 ID 处理，单进程运行。停止回答不影响审批流程，也不撤销已提交的动作。

## 工具协议

以下是扩展协议提案。工具注册表为每个动作声明输入输出类型、允许对象、读写范围、成本、超时和审批要求。每轮只向 Pydantic AI 注入授权的只读工具和输出类型。模型可直接取证。其他动作由模型返回类型化请求，Python 宿主核验并分发。下表为建议命名。

| 意图 | 可用工具 | 边界 |
| --- | --- | --- |
| 找依据 | knowledge.search、signal.dependencies、strategy.get、execution.explain | 只读，返回版本和证据 ID |
| 补充资料 | research.query、signal.preview | 先校验来源和预算，长任务返回 job_id |
| 持续研究 | signal.schedule、signal.pause、signal.run_once | 区分试跑、启用和暂停，在已批准的任务范围内调度 |
| 实验 | experiment.propose、experiment.run、experiment.compare | 澄清条件、沙箱运行、按运行 ID 比较。仅传产物引用，宿主不执行研究代码 |
| 发布 | strategy.prepare_paper、strategy.prepare_promotion | 创建可核对的申请。批准与实例启动独立于模型 |
| 账户与订单查询 | account.get、order.list、order.status、order.fills | 按已授权账户和网络读取，返回交易所状态与更新时间 |
| 对话交易 | order.prepare、order.prepare_cancel | 模型生成提案。用户明确确认后，由宿主调用执行服务真实提交 Testnet 下单或撤单并跟踪回执 |
| 直接操作 | notes.append、preferences.set_display_timezone、signal.set_alert、strategy.pause_entries | 明确授权和对象，返回实际变更与回执 |
| 修改规则 | signal.propose_change、strategy.propose_change | 只产生候选及实际差异，发布由独立审批服务负责 |

宿主构造用户身份、租户、操作 ID 和版本基线。模型不能选择身份或签发批准。写操作使用稳定的幂等键，同键不同参数直接拒绝。工具返回状态、版本、结果引用和可展示说明。只按实际回执向用户报告。查询循环设时间、次数与费用上限，重复无进展时带着缺口结束。模型超时、输出非法或引用不存在时禁止提交。

### Skill 能拿到哪些工具

可见工具取系统注册的只读工具、当前 Skill 需求、用户授权、角色范围和本轮任务范围的交集。缺少必需工具时返回缺口。每次调用重新校验对象、用途、来源和额度。即使绕过目录直接提交工具名，服务端也要拒绝越界动作。

例如[公司研究](skills/README.md)可申请财报原文和财务序列，不能借此查询账户。用户偏好不能添加端点、获取密钥或启用付费来源。

### 一次工具请求

用户要求将 ETH 草稿每笔金额减半。已读取的 revision 4 显示原值为 100 美元。模型提议下列操作，target_ref 由本轮上下文提供。

```json
{
  "kind": "tool_request",
  "tool": "strategy.propose_change",
  "target_ref": "focus_1",
  "changes": [
    {"op":"set_order_notional","rule_id":"dip-entry","currency":"USD","expected_amount":"100","amount":"50"}
  ]
}
```

宿主把 focus_1 解析为授权范围内的具体策略与修订号，再补入原话来源和操作 ID，组装成[业务命令](../strategies/examples/change-27.json)所示的结构。该链接展示两项操作，本次仅允许金额一项。若修订过期，工具返回冲突及最新可见值。用户确认前不能擅自把新金额再减半。

## 一次补充如何传播

假设 ETH 和 BTC 两条策略都引用美联储语气信号 v1，其有效期为 24 小时。

| 用户补充 | 最小操作 |
| --- | --- |
| 「感觉声明的影响只持续半天，先记下。」 | 保存带来源的观点，关联信号，不改规则 |
| 「只让 ETH 用发布后 12 小时内的判断试试。」 | 先确认 12 小时从原文发布还是从分类可用算起。现有 max_age 从可用时刻计算，不能拿它替代发布时刻。若确认用可用时间，创建 ETH 独立实验，BTC 与信号 v1 不变 |
| 「所有新订阅以后默认只保留 12 小时。」 | 提议信号 v2，展示对观测覆盖的影响。新默认值不迁移既有订阅 |
| 「让 ETH 改用 v2，BTC 保持原样。」 | 固定 ETH 草稿修订和 v2，生成绑定差异，比较过去 30 天，获批后仅切换 ETH |
| 「之后只在标签变化时提醒我。」 | 只改个人 Watch，不影响任何策略 |

若同一请求既改信号又改策略，先构造候选信号，再按其固定版本校验候选策略。预览列出直接与间接消费者、未改变对象、缺失数据和费用。审批绑定整组版本。提交时复核依赖并原子切换所选引用，失败保留旧绑定。任何其他订阅都不能自动迁移。

## 后台事件

计划到期时，按目标和版本重建任务上下文，执行获准的多步研究。新资料到达时，按已有信号定义生成观测。AI 分类任务仅获读取证据和返回候选标签的能力。历史观点被更正时，生成待复核清单。行情到达或规则时钟触发时，独立 Worker 运行已批准的确定性规则。这些流程均不需要重新打开用户聊天。
