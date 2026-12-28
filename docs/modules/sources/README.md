# 数据源与用户连接

[首页](../../README.md) · [核查记录](../../reference/source-notes.md) · [外部服务与 OpenBB 评估](../../reference/external-services.md#openbb)

## 当前接入与费用

[策略回测日线](../../../backend/app/market/market_data.py)可选 Yahoo Finance 或 Hyperliquid Testnet。[研究工具](../../../backend/app/conversation/reads.py)还覆盖市场快照、账户、新闻、恐惧贪婪指数、DefiLlama 和美国国债收益率。定时检索 X 使用按账号配置的令牌，独立于研究 Agent 的 treg 搜索。

**Watchlist 标识。** 普通代码如 `NVDA` 表示公开行情，`hl:` 前缀指定 Hyperliquid Testnet。`hl:xyz:NVDA` 中的 `xyz` 是 Hyperliquid 的 [HIP-3 DEX 名称](../../reference/hyperliquid/api/info-endpoint.md)，属于合约标识。 `GET /api/v1/market/search?q=BTC` 搜索 Hyperliquid Testnet 标的。点选后用完整标识请求 `GET /api/v1/market/chart?symbol=hl:BTC` 或 `GET /api/v1/market/chart?symbol=hl:xyz:NVDA`。Testnet 涨跌以所选区间第一根 K 线的开盘价为基准。普通代码 `NVDA` 与 `hl:xyz:NVDA` 分别取价，可同时保存。行情可见不代表可交易。精确命中多个同名合约时优先展示近一天成交额较高的市场。成交额读取最多等待 1.5 秒，缺数据时仍可按完整代码选取。

**可能产生费用。** [treg 适配器](../../../backend/app/automation/sources.py)可以读取服务端环境变量或本机 CLI 配置中的凭据。主 Agent 和后台研究 Agent 都可以自行选择网页、新闻、X、趋势及基本面查询。每次运行最多调用 5 次计费工具，每次请求设置 0.02 美元的费用上限，先试免费额度。每次调用没有单独的用户确认弹窗。真实计费链路仍待联调。

## 研究来源与交易依据

[AV-04 本地草稿](../../development/todo.md#alpha-vantage-优先接入)按用户选择，以 00 的本机抽查决定哪些数据可优先尝试。运行版 `e996268` 仅在基本面和个股新闻工具中使用 Alpha Vantage。以下扩展待组合验收。

### 本机接口实测

2026-12-28，00 使用同一配置抽查。结果仅适用于所测请求，不能推断订阅等级、剩余额度、其他标的权限或产品已接入。

| 实测响应 | 接口与样本 | 可用边界 |
| --- | --- | --- |
| 返回数据 | `TIME_SERIES_DAILY` 的 `compact` 美股和 ETF 各 100 点，`GLOBAL_QUOTE` 返回收盘价 | 100 个交易日样本不保证覆盖指定区间。按报价交易日标收盘，不能标实时 |
| 返回数据 | NVDA 的 `TIME_SERIES_WEEKLY` 和 `TIME_SERIES_WEEKLY_ADJUSTED` 各 1,416 行 | 区分普通与复权周线。不能替代复权日线或补齐日频回测 |
| 返回数据 | `SYMBOL_SEARCH`、`EARNINGS` | 搜索结果需核对市场和币种。季度 EPS 按报告日引用 |
| 返回数据 | `DIGITAL_CURRENCY_DAILY` 的 BTC 美元日线、`CURRENCY_EXCHANGE_RATE` 的 BTC 报价、`FX_DAILY`、`TREASURY_YIELD` | 区分日线、兑换报价和国债收益率。BTC 美元行情不能代替 Testnet 合约价 |
| 拒绝 | 分钟线、日线 `full`、复权日线、`OVERVIEW`、`NEWS_SENTIMENT` | 不承诺盘中、长日线、复权日线、公司概况或新闻情绪可从该来源取得 |
| 人工示例 | `REALTIME_BULK_QUOTES` 返回 HTTP 200，内容明确标注为示例 | 视为无有效报价，不用于展示、计算或交易 |

### 选源与回退

`price_history` 默认 `source="auto"`，启用时先试 Alpha。明确指定 `yahoo` 或 `hyperliquid` 只读对应来源。自动选源时单次查询只取一个来源，不拼接。Alpha 行情请求连接超时 2 秒、读取超时 4 秒。超时、限流、无权限、无有效数据、标的或币种不符、过期、覆盖不足或疑似拆股时，整段改查 Yahoo Finance。无可靠结果时说明缺口。

| 场景 | 选源与验收重点 |
| --- | --- |
| Agent 查价与搜索 | `quote` 精确命中 Testnet 合约时取其中间价。普通美股在纽约周一至周五 09:30（含）至 16:15（不含）走 Yahoo，其他时段仅接受最近已结束工作日的 `GLOBAL_QUOTE` 收盘，标 `priceType=close` 和 `asOf`。`search_symbols` 优先取美国市场、美元计价的 `SYMBOL_SEARCH` 结果 |
| Agent 与想法验证的 `price_history` | 普通美股和 ETF 取 `compact` 日线，加密资产取美元日线。美股按纽约时间、加密资产按 UTC 排除当天。窗口前须有样本，重复日期、异常 OHLC 或间隔过大时整段回退。用 30 天和 180 天对照，100 点不够时不得缩短区间 |
| 策略回测、提醒、自动策略 | 不走新选源。回测按计划选 Yahoo 或 Testnet，重开[冻结报告](../backtesting.md)不得重取或替换数据。提醒和执行沿用原核价路径 |
| Overview 普通代码 | `1D / 7D / 30D` 需要盘中数据，直接走 Yahoo。`90D` 尝试美股、ETF 或加密资产美元日线。`5Y` 美股尝试 `TIME_SERIES_WEEKLY_ADJUSTED`，展示原始 OHLC，复权收盘仅辅助识别拆股。Alpha 图表涨跌对比首根收盘 |
| 公司与新闻 | `fundamentals(ticker)` 有季度数据时列出至多四季 EPS、预期和报告日，缺公司概况时明示。两项均不可用时，仅在 treg 凭据和预算允许时回退 Finnhub，可能计费。个股 `news` 回退 Yahoo Finance 时保留标题、链接与发布时间，注明无 Alpha 情绪评分 |
| `hl:xyz:NVDA`、触发与成交 | 仅用 Hyperliquid Testnet 精确市场、中间价、委托与成交回执。交易所不可用时禁止用研究报价替代触发、风控、签名下单或对账依据。无精确合约不得送单，模拟须标明 |

**只测到接口可读。** 普通周线、BTC 兑换报价、外汇日线和 Alpha 国债收益率未用于上述选源。`treasury_yields` 沿用美国财政部数据。

**展示与追溯。** 查价和日线进度保留来源与已知回退原因。图表按区间读取 `venue`（`alpha-vantage`、`yahoo` 或 `hyperliquid-testnet`），旧响应可读 `source`。Alpha 标收盘，非旧值的 Yahoo 标可能延迟。Yahoo 返回 `fallbackReason` 才标回退，悬停或用读屏查看原因。`stale` 单独标记旧值。核对 `asOf` 报价时间与 `fetchedAt` 读取时间，重试不能把旧报价标成新成交。见[桌面验收](../../design/ui-references.md#交互验收)。

**配置和限额。** 本机后端优先读取进程中的 `ALPHA_VANTAGE_API_KEY`，其次为 `backend/.env`。无密钥或[公网模式](../../development/railway.md#网络与变量)（含 Railway）不请求。候选版 `ALPHA_VANTAGE_PRICES=1` 单独开启研究行情。`ALPHA_VANTAGE_EARNINGS_ONLY=1` 只约束基本面与新闻，跳过 `OVERVIEW` 和 `NEWS_SENTIMENT`，见[原有抽查](../../development/todo.md#研究来源与工作区入口)。

每进程按实际外发请求计数，缓存命中不计。`ALPHA_VANTAGE_PER_MINUTE` 与 `ALPHA_VANTAGE_PER_DAY` 只接受正整数，缺省或无效时分别按过去 60 秒 5 次、每 UTC 日 25 次限制。API 与 Worker 分开计数。明确提示端点需 Premium 时仅暂停该端点一小时，限流或密钥无效时暂停该进程全部 Alpha 请求一小时。

**隔离验收。** 用[固定响应](../../../backend/tests/automation/test_alpha_vantage.py)核对成功、并发、超时、额度耗尽、人工示例与空结果。无密钥、公网误配、指定 Testnet 与订单核对均应有零次 Alpha 请求。不得向上游发送账户、钱包或私人会话，密钥不进入前端、模型上下文、引用链接或日志。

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
