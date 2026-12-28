# 数据源与用户连接

[首页](../../README.md) · [核查记录](../../reference/source-notes.md) · [外部服务与 OpenBB 评估](../../reference/external-services.md#openbb)

## 当前接入与费用

[策略回测日线](../../../backend/app/market/market_data.py)可选 Yahoo Finance 或 Hyperliquid Testnet。[研究工具](../../../backend/app/conversation/reads.py)还覆盖市场快照、账户、新闻、恐惧贪婪指数、DefiLlama 和美国国债收益率。定时检索 X 使用按账号配置的令牌，独立于研究 Agent 的 treg 搜索。

**Watchlist 标识。** 普通代码如 `NVDA` 表示公开行情，`hl:` 前缀指定 Hyperliquid Testnet。`hl:xyz:NVDA` 中的 `xyz` 是 Hyperliquid 的 [HIP-3 DEX 名称](../../reference/hyperliquid/api/info-endpoint.md)，属于合约标识。 `GET /api/v1/market/search?q=BTC` 搜索 Hyperliquid Testnet 标的。点选后用完整标识请求 `GET /api/v1/market/chart?symbol=hl:BTC` 或 `GET /api/v1/market/chart?symbol=hl:xyz:NVDA`。Testnet 涨跌以所选区间第一根 K 线的开盘价为基准。普通代码 `NVDA` 与 `hl:xyz:NVDA` 分别取价，可同时保存。行情可见不代表可交易。精确命中多个同名合约时优先展示近一天成交额较高的市场。成交额读取最多等待 1.5 秒，缺数据时仍可按完整代码选取。

**可能产生费用。** [treg 适配器](../../../backend/app/automation/sources.py)可以读取服务端环境变量或本机 CLI 配置中的凭据。主 Agent 和后台研究 Agent 都可以自行选择网页、新闻、X、趋势及基本面查询。每次运行最多调用 5 次计费工具，每次请求设置 0.02 美元的费用上限，先试免费额度。每次调用没有单独的用户确认弹窗。真实计费链路仍待联调。

### 自选搜索与新闻

未保存的自选优先展示本人任务和实验涉及的标的，再用 BTC、ETH、SOL、AVAX、NVDA、AAPL、MSFT、GOOGL、SPY、QQQ 补齐，去重且至多 12 个。保存或主动清空后以个人列表为准。只预置代码，价格与新闻由实时请求或有来源的缓存提供。首页和业务页只展示当前工作区的记录。

[OV-01 至 OV-04](../../development/todo.md#自选搜索与新闻) 候选。运行基线 `0c6f73e` 仅支持 Testnet 目录搜索与公开代码核价，市场资讯显示涨跌。新增只读接口不授予交易权限。

| 用途 | 请求 | 返回内容 |
| --- | --- | --- |
| 按公司名或代码找公开标的 | `GET /api/v1/market/symbols?q=Nvidia` | 每项含 `symbol`、`name`，可选 `type`。选择后查该代码的 1D 行情，不能直接把公司名当代码保存 |
| 当前美股、ETF 或加密资产新闻 | `GET /api/v1/market/news?symbol=NVDA` | 顶层另有 `symbol`。每项含 `title`、`url`、`publisher` 和带时区的 ISO 时间 `published`。区分新闻发布方与提供检索的数据源 |
| Testnet 市场 | `GET /api/v1/market/search?q=NVDA` | 沿用 `markets` 和完整 `hl:` 标识，不能把合约交给上述公开搜索或新闻接口 |

两个新接口均返回 `source`、`venue`（`alpha-vantage` 或 `yahoo`）、`results`，回退时可附 `fallbackReason`。有效查询没有匹配时返回 `200` 和空数组。参数无效或传入 `hl:` 返回 `422`。没有可用来源时返回 `503`，显示可重试的错误。行情、搜索和新闻分别核对实际来源，不能从同一标的的图表推断新闻来源。

**选源。** 本机开启研究行情时，公开搜索优先查 `SYMBOL_SEARCH`。新闻还须启用 Premium 且关闭仅 EPS 模式，优先查 `NEWS_SENTIMENT` 的对应标的。比特币分别按 `CRYPTO:BTC` 和 `BTC-USD` 查 Alpha 与 Yahoo。Alpha 禁用、受限、超时或无有效匹配时，分别使用 Yahoo 搜索或 Yahoo Finance RSS，单次结果不混源。公网只用 Yahoo。Alpha 新闻核对标的标签，Yahoo RSS 明示其他代码时不展示。按 HTTPS 原文链接去重，按发布时间从新到旧最多 20 条，过滤未来新闻和无效链接。

**00 的来源抽查。** Alpha Vantage 与 Yahoo 搜索「英伟达」「苹果」均未命中。建议用英文名或代码，不能承诺中文名称匹配。Alpha 搜索 `Apple` 同时返回 `APLE` 和 `AAPL`，应核对名称和代码后选择。公开目录有同名股票 `BTC`，工作台 `BTC` 仍指比特币，不列出该同名股票。Alpha 的 `time_published` 按 UTC 解释，Yahoo RSS 按原时区换算。

**添加与重试。** 公开搜索与 Testnet 目录独立返回，显式 `hl:` 只查后者。公开标的可从匹配结果或手输代码入口选择，核对 1D 行情时要求代码一致、价格大于零且图表有数据点，不能用同名合约通过核价。浏览器按工作区分别缓存搜索和新闻，成功结果可复用 60 秒，失败可立即重试。新闻响应的 `symbol` 须与当前请求一致，重复链接、异常 URL 和无时区的时间不展示。

**FLOW-02 图表复用边界（`e552a6c` 候选）。** [主图与列表](../../../frontend/components/overview/use-market.ts)只复用当前工作区、完整标的和区间一致的行情。下拉行显示 1D 数据，主图按所选区间读取。只打开菜单不批量拉取热门行情。悬停或键盘定位约 180 毫秒后可预取该项当前区间，预取失败允许点选重试。缺报价时保留可选代码，不填零。新闻或其他标的超时不阻塞主图。刷新失败仅可保留同项旧图并标旧，切换身份后不复用原缓存或在途响应。

## 研究来源与交易依据

[AV-04 本地草稿](../../development/todo.md#alpha-vantage-优先接入)按用户选择，以 00 的本机抽查决定哪些数据可优先尝试。组合版 `376043e` 已通过选源专项复测。

### 本机接口实测

2026-12-28，00 分两次抽查。以下只说明所测请求，不能据此推断其他标的权限、账户总额度或产品已接入。

**更换密钥后，Premium 接口实测。** 美股 `realtime` 明确被拒。普通和延迟批量报价均返回人工示例，禁用两者。

| 标的与接口 | 实际响应 | 验收要点 |
| --- | --- | --- |
| NVDA · `TIME_SERIES_DAILY` 与 `TIME_SERIES_DAILY_ADJUSTED` | `full` 各 6,829 行 | 核对原始与复权口径，不能把返回行数当成实际使用的天数 |
| NVDA · `OVERVIEW`、`EARNINGS`、`NEWS_SENTIMENT` | 公司概况 55 个字段，EPS 111 期，新闻 50 条匹配 | 区分接口样本量和报告展示量。核对标的、报告日与发布时间 |
| NVDA · `GLOBAL_QUOTE` | 默认收盘。`entitlement=delayed` 返回 `Global Quote - DATA DELAYED BY 15 MINUTES`，含 `07. latest trading day` 和 `08. previous close` | 延迟 15 分钟须标明。交易日不能当盘中报价的精确时刻 |
| NVDA · `TIME_SERIES_INTRADAY` | `entitlement=delayed`、`extended_hours=false`、`adjusted=false`、`outputsize=full`。5、30、60 分钟各 1,482、247、114 行，`1. Information` 标明 `DATA DELAYED BY 15 MINUTES` | 仅常规时段、未复权。核对实际跨度，60 分钟样本覆盖不足 30 天时整段回退 |
| BTC · `CRYPTO_INTRADAY` | `full` 请求 5、30、60 分钟各返回 350 行，UTC。5 分钟序列键为 `Time Series Crypto (5min)`。请求 30 分钟实际相隔 15 分钟 | 按时间戳核对粒度。7 天和 30 天均不足，本轮仅考虑 1 天分钟图 |

**更换前的历史实测。** 旧密钥下的拒绝仅适用于当时的请求。

| 实测响应 | 接口与样本 | 可用边界 |
| --- | --- | --- |
| 返回数据 | `TIME_SERIES_DAILY` 的 `compact` 美股和 ETF 各 100 点，`GLOBAL_QUOTE` 返回收盘价 | 100 个交易日样本不保证覆盖指定区间。按报价交易日标收盘，不能标实时 |
| 返回数据 | NVDA 的 `TIME_SERIES_WEEKLY` 和 `TIME_SERIES_WEEKLY_ADJUSTED` 各 1,416 行 | 区分普通与复权周线。不能替代复权日线或补齐日频回测 |
| 返回数据 | `SYMBOL_SEARCH`、`EARNINGS` | 搜索结果需核对市场和币种。季度 EPS 按报告日引用 |
| 返回数据 | `DIGITAL_CURRENCY_DAILY` 的 BTC 美元日线、`CURRENCY_EXCHANGE_RATE` 的 BTC 报价、`FX_DAILY`、`TREASURY_YIELD` | 区分日线、兑换报价和国债收益率。BTC 美元行情不能代替 Testnet 合约价 |
| 拒绝 | 分钟线、日线 `full`、复权日线、`OVERVIEW`、`NEWS_SENTIMENT` | 当时未取得这些数据 |
| 人工示例 | `REALTIME_BULK_QUOTES` 返回 HTTP 200，内容明确标注为示例 | 视为无有效报价，不用于展示、计算或交易 |

### 选源与回退

**本机启用条件。** 本机后端配置密钥且 `ALPHA_VANTAGE_PRICES=1` 时才启用研究行情。另设 `ALPHA_VANTAGE_PREMIUM=1` 启用下表扩展，`ALPHA_VANTAGE_EARNINGS_ONLY=0` 允许查询公司概况和新闻。[生产环境](../../development/railway.md#网络与变量)在测试网模式下单独开启 `PINGAI_HOSTED_ALPHA_VANTAGE=1` 和 `PINGAI_HOSTED_TREG=1`，分别从 API 与 Worker 环境读取。缺少授权时沿用公开行情回退。Web 不持有供应商密钥。Alpha 的限额按进程计算，共用订阅仍受上游总额限制。

| 场景 | Premium 选源与验收重点 |
| --- | --- |
| Agent 与想法验证 | `price_history` 默认 `auto`。普通美股及 ETF 使用 `TIME_SERIES_DAILY_ADJUSTED full`，按 `8. split coefficient` 仅对拆股前的 OHLC 做调整，不计股息，不取复权收盘价。复权前排除当天及未来行，最多保留 2,000 天。加密资产用 `DIGITAL_CURRENCY_DAILY` 美元日线。明确指定 `yahoo` 或 `hyperliquid` 只读该来源 |
| 美股单笔报价 | `quote` 取 `GLOBAL_QUOTE` 延迟行情。盘中须有明确延迟标记且日期为当天，标 `delayed`。休市须匹配最近已结束交易日，标 `close`。两者只带 `tradingDay`，不补 `asOf`。`search_symbols` 只采纳美国市场、美元计价的匹配 |
| Overview 美股分钟图 | `1D / 7D / 30D` 分别请求 5、30、60 分钟常规时段未复权行情，标延迟 15 分钟。`1D` 取最近交易时段，有前收时用它计算涨跌，缺失时用区间首根收盘。`30D` 必须覆盖全段，本次样本不足应回退 Yahoo（`incomplete`） |
| Overview 加密资产分钟图 | 仅 `1D` 使用 UTC 5 分钟线。`7D / 30D` 走 Yahoo（`no_access`），不得把 15 分钟间隔贴成 30 分钟 |
| Overview 长区间 | `90D` 使用对应日线。美股 `5Y` 从仅调整拆股的日线按周聚合，取首开、最高、最低、末收。日线按纽约交易日或 UTC 排除当天，窗口之前须有样本 |
| 公司与新闻 | 即时研究的 `fundamentals` 优先取概况和至多四季 EPS、预期及报告日。部分可用时明示缺项。均不可用时仅在 treg 凭据和预算允许时回退 Finnhub，可能计费。`news` 自动模式对单个大写美股代码优先取 Alpha，丢弃未来新闻，回退 Yahoo 时注明缺情绪评分。指定 Yahoo 或 Hacker News 只查该来源。历史窗口不取 Alpha 新闻与公司资料 |
| 策略回测、提醒与交易 | [冻结报告](../backtesting.md)保留原 Yahoo 或 Testnet 数据。提醒及自动策略沿用原核价路径。`hl:xyz:NVDA` 等 Testnet 合约、触发、风控与对账只认交易所对应市场、中间价和回执，缺价禁止用研究行情代替 |

**未开 Premium。** 沿用 `e65b012` 的选源规则。美股日线取 `compact`，5 年图取 `TIME_SERIES_WEEKLY_ADJUSTED` 的原始 OHLC，复权收盘只辅助识别拆股。盘中图走 Yahoo，美股 Alpha 报价仅用休市收盘。`ALPHA_VANTAGE_EARNINGS_ONLY=1` 只限制公司与新闻查询，见[原有抽查](../../development/todo.md#研究来源与工作区入口)。BTC 兑换报价、外汇日线和 Alpha 国债收益率只测到接口可读，`treasury_yields` 沿用美国财政部数据。

**研究预取。** 公司估值问题先找美股代码，名称匹配后再查价，分别列出搜索与报价来源。一轮预取最多两次 Alpha 请求。首次搜索已回退时，报价沿用 Yahoo。指数月度表现和主题新闻仍用 Yahoo。美债收益率曲线取自美国财政部。

**分钟图校验。** 按序列键、间隔和时区校验。美股须带 15 分钟延迟标记，剔除最近 15 分钟内的 K 线。盘中末根距当前不得超过 40 分钟，收盘后须覆盖纽约 16:00。常规时段外、时段内缺根、缺工作日、隔夜开盘与前收比值超出 0.55–1.8，或 7 天、30 天窗口前无样本，均整段回退。未识别节假日与提前收盘，可能因此回退。

**自动回退。** Alpha 行情连接超时 2 秒、读取超时 4 秒。超时、限流、权限不足、错标的或币种、异常 OHLC、过期、重复日期、覆盖不足或未处理的拆股跳变，整段改查 Yahoo，不拼接或缩短区间。只读取对应粒度的序列键。加密日线不接受标为其他币种的价格。带 `message` 的人工示例拒用。无可靠结果时说明缺口。

**展示与追溯。** 图表按区间读取 `venue` 和 `priceType`，旧响应可读 `source`。图表的 `close` 表示日线或周线收盘，`delayed` 表示美股延迟 15 分钟，`latest` 表示最新可得值，Yahoo 标可能延迟，Alpha 加密分钟图标加密资产盘中。Testnet 单笔报价为 `mid`。分钟图 `asOf` 取末根时间，美股日周图按最后交易日纽约 16:00 记时，仅作为日期基准。桌面按交易日显示，不将它当作当天实际休市时刻。加密日线的 UTC 次日零点归到前一个交易日。`fetchedAt` 是读取时间。`stale` 单独标记缓存旧值。Yahoo 有 `fallbackReason` 才标回退，原因支持悬停或键盘聚焦查看。见[桌面验收](../../design/ui-references.md#交互验收)。

**请求保护。** 多个程序共用额度。3100 的进程保护值为 `ALPHA_VANTAGE_PER_MINUTE=30`、`ALPHA_VANTAGE_PER_DAY=3000`，分别按过去 60 秒和 UTC 日计算。缺省或无效时按 5 和 25。API 与 Worker 各进程分开计数，缓存命中不计，不能据此推算上游剩余额度。本机分钟预算随请求滑出 60 秒窗口恢复，日预算按 UTC 换日。

**OV-01 限流恢复（候选）。** 每进程 `ALPHA_VANTAGE_CONCURRENT` 默认允许 2 个并发请求。最多等 3 秒，排队超时不扣本地额度。取得名额后重查全局暂停与端点权限，通过后才计入分钟和日预算。收到回复并处理暂停后才释放名额，排队请求同样受限。上游明确秒限时暂停 5 秒，分钟限流或 HTTP 429 暂停 60 秒，日限、密钥无效或整体订阅受限暂停 1 小时。仅某端点要求 Premium 时单独暂停该端点 1 小时。保留较长暂停和对应原因（`limit` 或 `no_access`）。暂停结束后，下一次未命中缓存的读取才会重试。搜索和新闻列表与价格分开缓存，同键并发合并，失败可缓存 60 秒。Yahoo 搜索和新闻分别缓存 10 分钟和 5 分钟。手动重试不能绕过服务端缓存或限流。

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
