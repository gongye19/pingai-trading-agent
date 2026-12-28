# 外部服务与参考项目

[文档首页](../README.md) · [设计参考](../design/ui-references.md) · [数据源与授权](../modules/sources/README.md) · [Agent 选型](../design/agent-selection.md)

更新于 2026-12-27。当前本机接入和验证边界见[实现状态](../development/todo.md)。研究工具可以调用服务端配置的数据源，订单执行仅限 Hyperliquid Testnet。

## 产品与设计

下列项目仅作参考。具体画面、流程与原始链接见 [Mobbin 与 Affect UI 调研](../design/ui-references.md)。

| 来源 | PingAI 借鉴了什么 |
| --- | --- |
| [Mobbin](https://mobbin.com/) | 查找桌面 Web 的截图和连续操作。Origin、Fey 用于行情和自选，Oyster 用于统一动态，Coinbase 用于确认流程 |
| Jira、Plane、Attio、Height | Jira 提供拖拽看板的思路，另三项用于比较列、卡片和详情布局。当前列与授权边界见[策略看板](../modules/strategies/README.md#三列看板) |
| [Vercel](https://mobbin.com/explore/screens/663bff42-ea0b-4316-b176-1320079a9cb3) | 结合[官方菜单截图](https://community.vercel.com/t/how-to-log-out/1069)及用户提供的三张截图，设计左下角账户快捷菜单和整页设置。未采用 Vercel 托管 |
| Railway Projects | 用户提供的项目列表截图。借鉴标题栏右侧的搜索框和新建按钮，沿用本项目浅色主题。与部署选型分开 |
| Codex、Claude Desktop、ChatGPT、OpenAI Platform、Zendesk、Midday、Notion AI | 工作区内的会话历史、基于上下文提问、保存结果。助手由右侧停靠改为左侧浮窗 |
| [Affect UI](https://www.affectui.com/) | Agent Trail、Approval Gates、Activity Log 的步骤、确认与回执。只看过预览，未引入组件 |
| NotebookLM、Obsidian | 资料与观点分开，明确选区和来源，笔记双向关联，参考[三栏工作区](../design/ui-references.md) |
| Hermes Agent、用户提到的「OpenAI Dots」 | 按计划执行复杂研究。Dots 只记录用户给出的交互类比，未核实具体产品或接口 |

## 数据、研究与执行

服务端可用的 treg 凭据可能产生查询费用。具体行为见[当前接入与费用](../modules/sources/README.md#当前接入与费用)。

| 来源 | 当前状态 | 用途与边界 |
| --- | --- | --- |
| [官方 Python SDK](https://github.com/hyperliquid-dex/hyperliquid-python-sdk) 与社区 CLI / MCP | 已安装官方 SDK | 已在 Testnet 验证签名和交易，隔离测试覆盖幂等。社区工具仅供参考 |
| [Hyperliquid Testnet](README.md) | 已实测 | 公开行情、账户、签名下单、撤单、成交与平仓回查。详见[验收记录](../modules/execution.md#测试网验收记录) |
| Fed RSS、FOMC 档案、美国财政部 | RSS 与收益率 XML 已抽查 | 政策更新、原文和利率。抽查结果与日期见[核查记录](source-notes.md) |
| SEC EDGAR、FRED / ALFRED | 计划，未接入 | 公司披露与可追溯历史版本的宏观数据。FRED 需密钥，SEC 需合规联系标识 |
| Alpha Vantage | [本机 NVDA 抽查](../development/todo.md#工作区优化)仅确认季度盈利有数据 | [官方文档](https://www.alphavantage.co/documentation/)将 `OVERVIEW` 与 `NEWS_SENTIMENT` 标为 Premium。[本机研究](../modules/sources/README.md#研究来源与交易依据)不保证所有接口均可用，公网模式一律禁用 |
| Yahoo Finance | 日线和新闻检索已接入 | 按标的读取日线 OHLC 或按主题取新闻链接。未验证商用授权与服务保障 |
| [Hacker News Search](https://hn.algolia.com/api) | 公开查询已实测 | 按主题检索最新故事，保留来源和时间 |
| [X Recent Search](https://docs.x.com/x-api/posts/search-recent-posts) | 可选，模拟响应已测 | 需要用户授权，未验证真实额度和服务权限 |
| [Bigdata.com](https://docs.bigdata.com/api-reference/research-agent/research-agent) | 付费候选 | 公司、行业和事件深度研究。保留引用和完成状态 |
| [Perplexity](https://docs.perplexity.ai/docs/agent-api/quickstart) | 付费候选 | 检索公开信息、补充反例。按原始来源去重 |
| [treg](https://treg.to/llms.txt) | 已有适配器，计费路径待验收 | 模型按预算调用网页、新闻、X、趋势与基本面工具 |
| [OpenBB ODP](#openbb) | 已核对文档及发布包，未安装 | 可选的数据连接器，优先评估 SEC 文件索引 |

## 技术架构与开发

| 项目 | 采用情况与证据 |
| --- | --- |
| Next.js、React、TypeScript、Lucide、Inter | 已用于桌面前端。字体经 npm 包本地加载。见[前端依赖](../../frontend/package.json) |
| Python、FastAPI、Uvicorn | 已用于后端状态服务。uv 管理依赖，Ruff、pytest 与 HTTP 测试客户端用于开发。见[后端依赖](../../backend/pyproject.toml) |
| [Pydantic AI](https://ai.pydantic.dev/) | 后端已接入，负责对话、结构化方案及校验重试 |
| [智谱 GLM](https://docs.bigmodel.cn/) | 标准 API 验证了 glm-4.7-flash。本机另行直连 Coding Plan 接口验证了 glm-5.4 的 DSL 与 Python 回测流程。服务端分开读取凭据。自建应用部署遵循[套餐使用范围](https://docs.bigmodel.cn/cn/coding-plan/faq) |
| [Pydantic Monty](https://github.com/pydantic/monty) | 已用于隔离执行自定义 Python 信号函数，独立于行情下载、记账和策略发布 |
| [E2B Embed](https://github.com/e2b-dev/runtime/blob/main/self-host.md)、[OpenSandbox](https://github.com/opensandbox-group/OpenSandbox) | [私有沙箱选型](#私有沙箱选型已暂缓)。已核对自托管条件，尚未部署 |
| [E2B Cloud](https://e2b.dev/docs/quickstart)、[Vercel Sandbox](https://vercel.com/docs/sandbox/sdk/python) | 已检查 Python SDK，均未接入。隐私优先时不默认外发实验数据 |
| LangGraph、OpenAI Agents SDK | 与 Pydantic AI 做过[离线对照](../../experiments/agent-selection/README.md)。重放时都需要业务层去重 |
| LangChain、Google ADK、Vercel AI SDK、Temporal、pydantic-graph | [编排方案对比](../design/agent-selection.md)，未选为首版独立依赖 |
| Codex SDK / CLI、Claude Code / Agent SDK、OpenCode、DeepSeek Harness、Pi、Hermes Agent | 比较过工具执行、权限、记忆与隔离方式。没有将这些运行时嵌入应用 |
| OpenAI、Anthropic、Google、Ollama 等其他模型服务 | 仅有[设置选项](../../frontend/lib/workspace/preferences.ts)，保存非敏感配置草稿。未验证模型连接 |
| PostgreSQL 17、[pgvector](https://github.com/pgvector/pgvector) | 本地 Docker 运行，保存账号、会话、历史实验、记忆修订和向量。独立 Worker 待实现 |
| [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small)、[Xenova ONNX](https://huggingface.co/Xenova/multilingual-e5-small) | 本地 CPU 生成记忆向量，固定模型版本并校验文件摘要。检索不调用外部向量服务 |
| [GitHub](https://github.com/gongye19/pingai-trading-agent)、GitHub Actions | 已使用私有仓库，已配置[提交和 PR 检查](../../.github/workflows/checks.yml)。自动定时推送已暂停 |
| [Railway](../development/railway.md) | 已准备 Web、API 独立部署配置。尚未创建云服务 |

## OpenBB

**建议先保留为可选连接器，首个验证场景选 SEC 公告。** 评估范围为 [Open Data Platform 5.0.0](https://pypi.org/project/openbb/5.0.0/) 和下列 2.0.0 连接器。核对了官方文档、发布包与源码，未执行数据请求或部署 Workspace。

- **适合尝试**　[SEC 文件模型](https://github.com/openbq-org/OpenBB/blob/bbf1ab2020c2ce025333db56ece2036190fcad9c/openbb_platform/providers/sec/openbb_sec/models/company_filings.py#L97)映射了 EDGAR 的接收时间。可用同一份含修订的 10-K 样本，对照直连与连接器返回的文件编号、接收时区、原文链接和修订关系。只有字段可追溯且减少维护量时才采用。
- **美股行情**　[V5 连接器清单](https://docs.openbb.co/odp/python/extensions/providers)列出 SEC、FRED 和美国财政部，也明确移除了官方 `openbb-yfinance`。保留个人研究的 Yahoo 独立适配方案。财政部连接器能否复现当前每日收益率曲线仍需单独核对。
- **历史回测**　[FRED 序列实现](https://github.com/openbq-org/OpenBB/blob/bbf1ab2020c2ce025333db56ece2036190fcad9c/openbb_platform/providers/fred/openbb_fred/models/series.py#L158-L159)在整理观测值时移除 `realtime_start` 和 `realtime_end`。仅凭这条路径的输出无法还原当时可见的版本。涉及修订的回测保留 ALFRED 原始版本和可用时间。
- **接入位置**　只由数据源网关调用获准的连接器，向 Signal、实验和 Agent 返回项目自己的数据结构，记录真实上游、可用时间、抓取时间及授权。直连 SEC 和经 OpenBB 取得同一文件只算一份证据。交易仍由独立的 Hyperliquid 适配器处理。
- **授权**　[官方许可说明](https://docs.openbb.co/odp/python/faqs/license)区分 V5 的 Apache-2.0 和 V4 的 AGPL-3.0。数据存储、展示和再分发权限逐个上游核实。

## 本地参考仓库

前七项位于同级目录 `ai-finance-ref-repos/`，其余为独立项目。路径相对各仓库根目录。仅列实际查看过且与本项目相关的实现，未引入仓库代码或私有资料。

| 仓库及核对版本 | 查看位置 | 对 PingAI 的启发 |
| --- | --- | --- |
| OpenAlice · `3fe61227` | `src/domain/news/config.ts`、`packages/opentypebb/src/index.ts`、`src/domain/market-data/reference/types.ts` | 按来源配置 RSS。把 OpenBB 兼容逻辑留在内部，业务接口单独表达上游、数据时点和缓存状态 |
| alpha-skills · `f58f80a` | `examples/us_data_yfinance.py` | 批量取价显式选择复权方式 |
| quantdinger · `b3b3c5c` | `backend_api_python/app/data_sources/us_stock.py` | 对照单标的历史查询与不同时间粒度 |
| digital-oracle · `f1383a1` | `digital_oracle/providers/{prices,yahoo,stooq,edgar,treasury}.py` | 统一价格与披露查询。其 Stooq 实现转调 Yahoo，不能当作独立备份 |
| us-equity-data-platform · `b2fbc82` | `src/us_equity_data_platform/vintage.py` | 用 ALFRED 保存历史修订。日级版本无法证明小时级可见性 |
| hermes-agent · `935f2bc48` | `cron/jobs.py`、`cron/scheduler.py` | 将下次调度、单次输出、运行结果和投递错误分开，供 Signal 定时任务参考 |
| ai-hedge-fund · `7499d2f` | `src/main.py` | 对照多分析师汇入风控和组合管理的流程。首版维持单主 Agent，交易风控由业务模块独立校验 |
| ir-intelligence | `docs/DATA_SOURCES.md`、`backend/src/{index.ts,planning/source-policy.ts,gateway/source-gateway.ts,gateway/mock-research-adapter.ts}` | 借鉴来源授权、交叉核验、缓存隔离和请求合并。所查入口使用模拟适配器，不能据此判断付费服务已连通 |
| make-some-money · 2026-12-28 本地源码快照，无 Git 版本 | `equity-discovery-engine/src/findstock/sources/alpha_vantage.py` 与 `equity-monitoring-engine/src/equity_research/` 下的 `alpha_vantage.py`、`alpha_research.py`、`alpha_intraday.py` | 发现模块读取复权日月线、盈利预期及上市状态。监控模块按时点查询公司概况、财报，按代码取新闻，另有盘中行情。PingAI 仅参考公司资料和新闻的标的核对、来源与时间处理，不引入选股或盘中取价流程 |

**维护方式**　新增、替换或停用服务时更新用途、状态、核对日期和证据链接。涉及费用、数据外发或交易权限时同步更新对应模块。依赖精确版本以各自锁文件为准。

## 私有沙箱选型（已暂缓）

服务器就绪后再评估。当前[回测实现](../modules/backtesting.md#本机实现)仅使用本地 Monty 执行自定义 Python，以下服务均未接入。

| 场景 | 候选及条件 |
| --- | --- |
| 本机开发 | [OpenSandbox](https://github.com/opensandbox-group/OpenSandbox) 支持 Docker 和 Python SDK。先在独立环境用合成数据验证。默认 runc 共享内核，多用户运行不可信代码需更强的[隔离运行时](https://open-sandbox.ai/guides/secure-container)与独立网络策略。 |
| 多用户实验 | [E2B Embed](https://github.com/e2b-dev/runtime/blob/main/self-host.md) 自管控制面和 Firecracker 微虚机。优先使用独立 Linux/KVM 主机。[Compose 要求](https://github.com/e2b-dev/runtime/blob/main/embed/compose/README.md)包括 KVM、TUN，arm64 内核至少 6.10，建议 12 GiB 内存、20 GiB 空闲磁盘。当前开发机的 Colima 未暴露 KVM，内核 6.8。 |
| 托管备选 | [E2B BYOC](https://e2b.dev/byoc) 由厂商运维，保留外部控制面。[Vercel Sandbox](https://vercel.com/docs/sandbox) 是托管云微虚机。默认不用于需自托管的用户数据。 |

**上线前验证**

- **边界**　单独定义允许处理明文的环境。当前 GLM 会接收问题、部分历史、相关记忆、方案摘要及可能包含账户信息的工具结果，行情请求也会透露标的。严格私有模式应使用边界内的模型和行情缓存，外部模型、行情、日志和备份默认关闭。若边界仅限用户设备，Railway 不能接收明文。此模式尚未实现。
- **网络**　控制接口限内网，Embed 原生 HTTP 需加密认证通道。预置锁定依赖的镜像。执行时默认拒绝外网、DNS、宿主、内网服务和云元数据访问。分开验证执行环境与控制面流量，关闭外部日志、追踪和[用量上报](https://github.com/e2b-dev/runtime/blob/main/embed/docs/REFERENCE.md#usage-report)（Compose 在首次启动前设 `E2B_USAGE_REPORT=off`）。
- **数据与销毁**　每次实验独立实例和临时文件。仅传获准的脚本及必要数据，不注入聊天、记忆、数据库口令、交易签名或宿主 Docker 套接字。限制时间、资源和输出。验证异常退出与取消后的销毁、快照清理、日志脱敏和跨账号隔离。
- **回测可信度**　一个实验一次批处理，避免逐交易日远程调用。返回按时间排列的信号，由本地校验并统一计算成交和盈亏。能看见完整区间的脚本可能偷看未来，先标为仅研究。用历史前缀重跑检查信号稳定性，不能据此保证无未来数据。发布前仍须在严格逐时点可见的执行环境中复验。
- **验证进度**　已在独立 Python 3.13 环境检查 e2b-code-interpreter 2.11.16 和 vercel 0.13.8 的接口。未部署私有沙箱，也未创建云实例。恢复评估后用合成行情验证均线信号与本地逐日结果一致，另测未来数据、断网、超时、取消及资源回收。
