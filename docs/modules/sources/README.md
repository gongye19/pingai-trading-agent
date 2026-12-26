# 数据源与用户连接

[首页](../../README.md) · [核查记录](../../reference/source-notes.md) · [外部服务与 OpenBB 评估](../../reference/external-services.md#openbb)

**本机现状**　历史实验由[行情模块](../../../backend/app/market_data.py)获取 Yahoo Finance 日线。下文列出数据网关的设计与候选来源，尚未接入实时交易所或付费研究服务。

网关按能力返回带来源、时间、修订和使用许可的数据。调用方不能读取密钥。每次请求都限定用户与用途，默认不调用收费服务。模型推理和托管成本另计。

## 免费数据

[公开演示配置](examples/free-default.json) · [个人研究覆盖项](examples/personal-research.json)

| 场景 | 默认来源 | 使用边界与备选 |
| --- | --- | --- |
| 可交易资产、价格、订单与成交 | [Hyperliquid 测试网](../../reference/hyperliquid/api.md)的 [Info](../../reference/hyperliquid/api/info-endpoint.md)、[WebSocket](../../reference/hyperliquid/api/websocket/subscriptions.md) 和 [Exchange](../../reference/hyperliquid/api/exchange-endpoint.md) | 公开行情免密钥。送单另需测试网授权。按市场及资产 ID 绑定，当前交易所故障时停止新增订单并对账 |
| ETH 等永续合约 30 天回测 | 同一测试网的 candleSnapshot，优先 1h | 检查 720 根已完成小时线、时区及缺口。测试网表现须明确标注。若另做真实市场价格研究，作为独立数据集展示差异 |
| 美股、ETF、主题代理 | 本地个人研究可选择 [Yahoo Finance / yfinance](https://ranaroussi.github.io/yfinance/)。公开 Demo 默认用有展示权的导入行情或明确标注的合成演示 | yfinance 项目声明个人研究用途，不能据此假设可公开再分发。分别保存原始价、复权方式、币种、交易日历。无可靠行情时标为无法完成历史验证，合成演示不计作 30 天历史回测 |
| 央行政策 | [Fed 货币政策 RSS](https://www.federalreserve.gov/feeds/feeds.htm) 发现更新，[FOMC 会议档案](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm)定位历次声明原文 | 仅匹配获准的政策文件，区分声明和会议纪要。RSS 是发现入口，不能代替完整历史和原文 |
| 美股企业公告和财务数据 | [SEC EDGAR Submissions 与 Company Facts](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) | 免密钥，服务端按 [SEC 访问规则](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)配置真实联系标识、限流与缓存。按披露与接收时间生效，区分修订，不假定私企覆盖 |
| 国债利率与宏观修订 | [美国财政部收益率曲线](https://home.treasury.gov/treasury-daily-interest-rate-xml-feed)，可选 [FRED / ALFRED](https://fred.stlouisfed.org/docs/api/fred/series_observations.html) | 财政部公开接口免密钥。FRED [需注册 API Key](https://fred.stlouisfed.org/docs/api/api_key.html)，单列为选配，按 vintage 保留当时可见版本。逐系列核查数据权利 |
| 用户私人研究 | 账户内笔记、用户允许使用的文档和数据 | 默认仅在已授权范围处理。外部研究只收到必要的公开标的、事件和问题，发送私人材料另需同意 |

## 社交研究输入

[每日 X 热点](../signals/README.md)需要用户获准访问的连接或有权处理的导入数据。尚未选定或验证供应商。连接需声明可检索范围、历史深度、采样限制、存储和引用权限、费用及后台用途。来源缺失时只允许保存计划或在明确标注的样本上试跑。帖子内容属于外部证据，不能授予工具权限。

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
