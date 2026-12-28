# 数据源与用户连接

[首页](../../README.md) · [核查记录](../../reference/source-notes.md) · [外部服务与 OpenBB 评估](../../reference/external-services.md#openbb)

## 当前接入与费用

[日线](../../../backend/app/market/market_data.py)可选 Yahoo Finance 或 Hyperliquid Testnet。[研究工具](../../../backend/app/conversation/reads.py)还覆盖市场快照、账户、新闻、恐惧贪婪指数、DefiLlama 和美国国债收益率。定时检索 X 使用按账号配置的令牌，独立于研究 Agent 的 treg 搜索。

**Watchlist 的两种行情来源。** 普通代码由 Yahoo Finance 核价，`hl:` 前缀指定 Hyperliquid Testnet。`hl:xyz:NVDA` 中的 `xyz` 是 Hyperliquid 的 [HIP-3 DEX 名称](../../reference/hyperliquid/api/info-endpoint.md)，属于合约标识。 `GET /api/v1/market/search?q=BTC` 搜索 Hyperliquid Testnet 标的。点选后用完整标识请求 `GET /api/v1/market/chart?symbol=hl:BTC` 或 `GET /api/v1/market/chart?symbol=hl:xyz:NVDA`。Testnet 涨跌以所选区间第一根 K 线的开盘价为基准。Yahoo 代码 `NVDA` 与 `hl:xyz:NVDA` 分别取价，可同时保存。行情可见不代表可交易。精确命中多个同名合约时优先展示近一天成交额较高的市场。成交额读取最多等待 1.5 秒，缺数据时仍可按完整代码选取。

**可能产生费用。** [treg 适配器](../../../backend/app/automation/sources.py)可以读取服务端环境变量或本机 CLI 配置中的凭据。主 Agent 和后台研究 Agent 都可以自行选择网页、新闻、X、趋势及基本面查询。每次运行最多调用 5 次计费工具，每次请求设置 0.02 美元的费用上限，先试免费额度。每次调用没有单独的用户确认弹窗。真实计费链路仍待联调。

## 研究来源与交易依据

对照 [make-some-money 源码](../../reference/external-services.md#本地参考仓库)，Alpha Vantage 仅用于本机即时研究。下表为完整查询流程。[本机 NVDA 抽查](../../development/todo.md#工作区优化)仅覆盖部分接口。

| 用户问题 | 数据来源 | 核对重点 |
| --- | --- | --- |
| NVDA 业务和季度盈利如何 | `fundamentals(ticker)` 优先向 Alpha Vantage 查询 `OVERVIEW` 与 `EARNINGS` | 保留公司概况和最近至多四季每股收益、预期及报告日。只有一项成功时列明缺项。均不可用或未配置时，仅在原有 treg 凭据和预算允许时回退 Finnhub，可能计费 |
| NVDA 有什么近期消息 | `news(query="NVDA", source="Alpha Vantage")` 仅查单个美股代码的 `NEWS_SENTIMENT` | 核对代码、来源、标题、原文链接和发布时间，来源未给时区时不推断。未配置或失败时回退 Yahoo Finance 新闻，标注实际来源和缺口。普通主题检索保留原路径 |
| 股票 `NVDA` 与合约 `hl:xyz:NVDA` 各涨了多少 | 股票走 Yahoo Finance，合约走 Hyperliquid Testnet | 分别展示来源、区间和价格口径。自选、Overview 和历史回测不改用 Alpha Vantage |
| 合约到价了没有，订单是否成交 | Hyperliquid Testnet 的精确合约、中间价、订单和成交回执 | 保留[任务书要求](../../reference/brief.md)的聊天、审批、Testnet 成交与回显链路。无精确合约不得送单，模拟须标明。交易所不可用时不以研究报价代替触发、风控或对账依据 |

**配置和限额。** 优先读取本机后端进程的 `ALPHA_VANTAGE_API_KEY`，未设置时读取 `backend/.env`。未配置则跳过。所有[公网模式](../../development/railway.md#网络与变量)均禁用，含 Railway，误配密钥也不调用。历史实验沿用原有来源，不接入 Alpha Vantage。

**仅季度 EPS。** [本机抽查](../../development/todo.md#研究来源与工作区入口)已验证季度盈利与新闻回退。 [官方文档](https://www.alphavantage.co/documentation/)将 `OVERVIEW` 和 `NEWS_SENTIMENT` 标为 Premium。设置 `ALPHA_VANTAGE_EARNINGS_ONLY=1` 时只向 Alpha Vantage 请求 `EARNINGS`，不查询公司概况和新闻情绪。个股新闻回退 Yahoo Finance，须注明没有 Alpha 情绪评分。未设置时走上表完整流程，能否取得数据取决于各接口权限。

每进程共用过去 60 秒 5 次、每个 UTC 日 25 次的保守上限，按实际外发请求计数，缓存命中不计。一次基本面查询可能用两次。API 与 Worker 各自计数，不能据此推定订阅权益或全站剩余额度。

**暂停范围。** [固定响应测试](../../../backend/tests/automation/test_alpha_vantage.py)覆盖以下两种情况。 上游明确指出某个端点需要 Premium 时，仅暂停该端点一小时，其他端点可继续请求。上游限流或密钥无效时，该进程全部 Alpha Vantage 端点暂停一小时。

**隔离验收。** 分别测试无密钥、公网误配和历史实验，Alpha Vantage 请求数均应为零。用同一组替身对照启用前后近 30 天想法表现、UTC 开盘条件和订单回显，核对行情来源、时间窗口与成交依据不变。用固定替身覆盖成功、限流、超时、空结果和代码不符。失败时只引用实际取得的其他证据，证据不足说明未知。不得向上游发送账户、钱包或私人会话，不在前端、模型上下文、引用链接或日志暴露密钥。

## 数据网关目标

以下为候选来源与目标授权设计。当前工具范围见[实现状态](../../development/todo.md)。

网关按能力返回带来源、时间、修订和使用许可的数据。调用方不能读取密钥。每次请求都限定用户与用途，默认不调用收费服务。模型推理和托管成本另计。

## 免费数据

[公开演示配置](examples/free-default.json) · [个人研究覆盖项](examples/personal-research.json)

| 场景 | 默认来源 | 使用边界与备选 |
| --- | --- | --- |
| 可交易资产、价格、订单与成交 | [Hyperliquid 测试网](../../reference/hyperliquid/api.md)的 [Info](../../reference/hyperliquid/api/info-endpoint.md)、[WebSocket](../../reference/hyperliquid/api/websocket/subscriptions.md) 和 [Exchange](../../reference/hyperliquid/api/exchange-endpoint.md) | 公开行情免密钥。送单另需测试网授权。按市场及资产 ID 绑定，当前交易所故障时停止新增订单并对账 |
| ETH 等永续合约 30 天回测 | 同一测试网的 candleSnapshot，优先 1h | 检查 720 根已完成小时线、时区及缺口。测试网表现须明确标注。若另做真实市场价格研究，作为独立数据集展示差异 |
| 美股、ETF、主题代理 | 本地个人研究可选择 [Yahoo Finance / yfinance](https://ranaroussi.github.io/yfinance/)。公开演示须核实展示权限，缺数据时显示空态，合成行情仅限隔离测试 | yfinance 项目声明个人研究用途，不能据此假设可公开再分发。分别保存原始价、复权方式、币种、交易日历。无可靠行情时标为无法完成历史验证，合成演示不计作 30 天历史回测 |
| 央行政策 | [Fed 货币政策 RSS](https://www.federalreserve.gov/feeds/feeds.htm) 发现更新，[FOMC 会议档案](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm)定位历次声明原文 | 仅匹配获准的政策文件，区分声明和会议纪要。RSS 是发现入口，不能代替完整历史和原文 |
| 美股企业公告和财务数据 | [SEC EDGAR Submissions 与 Company Facts](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) | 免密钥，服务端按 [SEC 访问规则](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)配置真实联系标识、限流与缓存。按披露与接收时间生效，区分修订，不假定私企覆盖 |
| 国债利率与宏观修订 | [美国财政部收益率曲线](https://home.treasury.gov/treasury-daily-interest-rate-xml-feed)，可选 [FRED / ALFRED](https://fred.stlouisfed.org/docs/api/fred/series_observations.html) | 财政部公开接口免密钥。FRED [需注册 API Key](https://fred.stlouisfed.org/docs/api/api_key.html)，单列为选配，按 vintage 保留当时可见版本。逐系列核查数据权利 |
| 用户私人研究 | 账户内笔记、用户允许使用的文档和数据 | 默认仅在已授权范围处理。外部研究只收到必要的公开标的、事件和问题，发送私人材料另需同意 |

## 社交研究输入

[每日 X 热点](../signals/README.md)需要用户获准访问的连接或有权处理的导入数据。X Recent Search 适配器已用模拟响应测试，实际权限待验证。连接需声明可检索范围、历史深度、采样限制、存储和引用权限、费用及后台用途。来源缺失时只允许保存计划或在明确标注的样本上试跑。帖子内容属于外部证据，不能授予工具权限。

## 付费选项

| 供应商 | 接入候选 | 推荐用途与核查状态 |
| --- | --- | --- |
| Bigdata.com | [Research Agent](https://docs.bigdata.com/api-reference/research-agent/research-agent) | 公司、行业、事件的深度研究。流式结果需区分答案、引用、错误和完成，未完成不能自动发布信号 |
| Perplexity | [Agent API](https://docs.perplexity.ai/docs/agent-api/quickstart)、[Finance Search](https://docs.perplexity.ai/docs/agent-api/tools/finance-search)、[后台任务](https://docs.perplexity.ai/docs/agent-api/background-mode) | 公开信息检索、跨来源核验、补充反例。保留原始链接、调用状态与可获得的费用信息 |
| [treg](https://treg.to/llms.txt) | 用户按需指定的外部数据 | 仅开放获准的只读端点，不参与普通研究的自动回退 |

[研究授权示例](examples/research-opt-in.json) · [treg 单次查询示例](examples/treg-opt-in.json)

- 用户单独启用连接并选择用途、允许外发的数据、调用次数、预算与期限。后台刷新另行授权。普通研究缺证据时只可请求用户允许的备选服务。同一原始文件只计一份证据。
- treg 按需启用指定端点，例如 [搜索热度](https://www.searchapi.io/docs/google-trends) 或企业职位检索。先展示上游、查询范围及费用上限，禁止自动转入付费轮询。固定比较范围和口径，搜索热度不能直接代表销量。
- 服务端在授权范围内合并相同请求，原子预留额度。保存请求 ID、上游、数据时间、引用、完成状态及可得费用。结果未知先核对，预算不足或权限撤回时停止新调用。密钥只存服务端，禁止共享演示账户录入真实密钥。
- 必需来源断供时报告缺失。更换默认供应商只影响新建配置。已发布信号的输入口径由[信号版本](../signals/dsl.md)固定。
