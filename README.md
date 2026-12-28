# PingAI Trading Agent

用自己的话提出市场观点，先研究、验证或设置提醒。当前可在本机使用，交易仅限 Hyperliquid Testnet。

[当前集成与未合入内容](docs/development/todo.md#当前集成) · [本机启动](#从全新克隆启动) · [代码导航](docs/design/architecture.md#代码导航) · [文档索引](docs/README.md) · [开发规范](AGENTS.md)

**Railway 工作台**　生产 Web、API 和 Worker 同设 `PINGAI_WORKSPACE_MODE=testnet` 时使用与本机相同的策略管理、运行、跟踪、实验、账户与测试网连接页面。未显式开启时限访客研究。访客数据按会话隔离。同一浏览器配置的普通标签页共享 Cookie，访客 Cookie 默认 30 天。换浏览器、清除 Cookie 或会话过期后可能失去原记录。自选只预填标的代码，市场数据与新闻取自上游，策略和信号只显示当前工作区的记录。本机钱包和历史不随代码发布。当前模型上限按 UTC 日计算，全站 100 次、单用户 10 次[上游请求](docs/development/railway.md#隔离预算与交易边界)。

**本机功能与权限**　以下账户、钱包与交易说明仅适用于本机。研究时无需先绑定钱包。

| 你想做什么 | 需要准备什么 |
| --- | --- |
| AI 研究、定时任务、价格提醒、想法验证、历史回测、查看已有模拟记录 | 无需钱包。本机 AI 对话需要[配置模型](#在本机启用-glm)，后台任务需要 Worker。模拟只记本地账本 |
| 查看余额、持仓、委托和成交 | 在设置 → Connections 填写 Testnet **主账户公开地址**，或在候选流程中连接浏览器钱包，均先只读。可在 Trading Account 查看，不能签名 |
| 下单、撤单、按条件下单或让策略自动交易 | 需本人另行授权专用 Testnet API Wallet。候选支持[浏览器钱包签名](docs/modules/execution.md#浏览器钱包授权)，基线使用[本机手动配置](docs/modules/execution.md#本机签名配置)。即时操作逐次审批。带单任务和自动交易策略需事先审批，启动和恢复时都要有有效授权，触发后可在批准范围内自动送单 |

**不要在聊天或网页中发送任何密钥、私钥或助记词。** 本机允许访客自助授权，签名前核对 Testnet、主账户和代理地址。已有本机手动签名时不能叠加自助代理。授权不等于批准订单。结果未知时不要再次签名。可刷新状态，或确认停用以销毁服务端代理密钥，再到 [Testnet 官方页面](https://app.hyperliquid-testnet.xyz/API)核实并按需撤权。

**[Testnet 能力与验收对照](docs/modules/execution.md#testnet-能力与验收对照)**　`07ee7d6` 仅支持部分永续合约交易。`40ed17b` [聊天原生交易候选](docs/modules/execution.md#原生交易复核与回执)增加 USDC 现货、只挂单和 TWAP。TWAP 已受理不代表已成交。账户操作和高级计划请手动进入 Trading Account。

[账户操作候选](docs/modules/execution.md#本人签名的账户操作)要求本人用浏览器钱包逐次签署 Testnet 站内划转、质押委托与解委托、账户模式变更。`4ef09ee` 另支持向当前绑定地址模拟提现 USDC，以及在现货与质押余额间转入、转出 HYPE。受理后仍须核实到账。金库只读，充值请到官方测试网。禁止 Mainnet 和真实重要账户变更。

**[工作区更新](docs/development/todo.md#工作区优化)**　多会话同时回答、回答中途停止或补充要求、Watchlist 分开保存公开代码和 Hyperliquid Testnet 标的。[行情来源](docs/modules/sources/README.md#当前接入与费用)中 `xyz` 是 Hyperliquid 的 DEX 名称。历史模拟记录与 Testnet 账本分开保存，查看记录不改变执行权限。本机已通过[聊天审批到 Testnet 开仓、平仓与成交回显](docs/modules/execution.md#测试网验收记录)验收，使用临时测试会话，未覆盖用户登录或自动触发。

**[自选搜索与新闻](docs/development/todo.md#自选搜索与新闻)（候选）**　在 Overview 的 Watchlist 输入英文公司名 `Nvidia` 或代码 `NVDA`，点击结果或用方向键选中后按回车，行情核实后加入自选。搜索 `Apple` 时核对代码 `AAPL`，避免选中 `APLE`。Market Updates 默认显示所选公开标的的新闻。点击标题打开原文，或点击「用 AI 分析新闻」在新对话预填问题，编辑后自行发送。切到「涨跌榜」可查看自选涨跌。`hl:xyz:NVDA` 是 Testnet 合约，与股票 `NVDA` 分开搜索和核价。见[来源与失败处理](docs/modules/sources/README.md#自选搜索与新闻)。

[原始任务书核对](docs/development/todo.md#原始任务书核对) · [产品范围与交付验收](docs/development/delivery-scope.md) · [变更记录](CHANGELOG.md) · [Railway 生产手册](docs/development/railway.md)

## 本机双环境

按[三环境发布规约](AGENTS.md#三环境发布)，先在 3101 联调，再由用户在 3100 验收。授权推送到 GitHub main 后，由 Actions 检查并自动发布相同 SHA 到 Railway。两个本机环境独立运行，参见[功能验收与已知限制](docs/development/todo.md#工作区优化)。实际运行版本查各环境的 `REVISION`，与[集成记录](docs/development/todo.md#当前集成)对照。已有双环境的工作树跳过全新克隆步骤。

| 前端端口 | 用途 | 使用注意 |
| --- | --- | --- |
| 3101 | 独立开发快照 | 关闭外部模型与钱包，以快照 `REVISION` 核对版本。仅由 00 更新，角色分支提交不自动刷新 |
| 3100 | 用户验收 | 早期已完成[账户、代理授权与签名、日报、实验和跟踪回放核验](docs/development/todo.md#3100-真实数据验收)，无新增订单。开发与测试不访问 |

**现有工作树默认不要运行 `make db`。** 开发工作树的 `backend/.local/` 已配置独立开发库 55438 和 E5。运行 `make db-test` 前核对实际连接目标，确认是本机开发库 55438 后再用临时 schema 测试。配置不符时停止数据库检查，保留原配置，不切换到体验库。不要在两套环境间复制凭据或重启共享服务。

## 从全新克隆启动

以下步骤仅用于尚未配置上述环境的独立新克隆。新克隆默认检出远程主分支，本机尚未推送的候选功能无法从远程获取。需要 Git、Node.js 24、npm、Python 3.13、uv、Make 和已启动的 Docker。下列命令适用于 macOS 和 Linux。私有仓库需要 GitHub 读取权限。

```sh
git clone https://github.com/gongye19/pingai-trading-agent.git
cd pingai-trading-agent
make install
make db
```

在仓库根目录打开三个终端，依次运行 `make api`、`make web`、`make worker`。Worker 独立运行，停掉它会暂停任务领取与自动对账。直接打开 [Overview](http://localhost:3000/#overview) 或 [AI Workspace](http://localhost:3000/#ai)。[站点根路径](http://localhost:3000/)展示[双语落地页](docs/development/delivery-scope.md#落地页与工作区入口)，进入工作区后才加载业务数据。已有深链仍直达目标。API 连通后仍需单独核对账户的签名权限与交易所授权。[状态接口](http://127.0.0.1:8000/api/v1/status) 返回 testnet 且 trading_enabled 为 false。[OpenAPI](http://127.0.0.1:8000/docs) 可查看接口契约。

默认端口为 3000 和 8000。若 3000 已占用，选择空闲端口运行前端，避开上述保留端口。若后端地址不同，将 `frontend/.env.example` 复制为 `frontend/.env.local` 并修改 API_BASE_URL，重启前端。仅服务端读取此变量。开发环境使用本地回环地址。退出各终端按 Ctrl+C。

## 本地账号与记忆

全新克隆使用 `make db` 启动 PostgreSQL 17 和 pgvector，执行迁移并校验本地多语言 E5 模型。首次运行需要下载镜像和模型。新建实例默认监听 127.0.0.1:55437。卷名为 `pingai-postgres17`，连接配置和模型在未跟踪的 `backend/.local/`。保留连接配置，勿提交、分享或删除数据卷。无数据库配置时仅提供原有浏览器模式。

同一浏览器请固定使用同一主机名。首次访问自动创建访客，登录凭证有效期 30 天。未注册访客清除 Cookie 后无法恢复。切换工作区不合并账号数据。设置页只显示连接与偏好，服务端继续隔离不同工作区。

模型可用时，在 AI Workspace 输入「记住，我希望研究报告先讲风险」。原消息显示保存回执时可按版本撤回。跨会话更正与撤回后的引用边界见[记忆说明](docs/modules/agent/memory.md#长期记忆如何写入)。

## 在本机启用 GLM

从 [配置示例](backend/.env.example) 创建未跟踪的 `backend/.env`，通过 `LLM_API_KEY` 配置智谱通用 API，或只用 `GLM_ENV_FILE` 指向已有的共享配置文件。服务端按进程环境、项目配置、共享文件的顺序读取同名字段。在项目配置里指定 `LLM_MODEL=glm-4.7-flash` 可覆盖共享文件中的模型。修改后重启 API。密钥不要放入前端或对话。

默认使用标准 API。此次本机联调通过 `GLM_PROFILE=coding` 和 `LLM_MODEL=glm-5.4` 单独读取共享文件的 `LLM_CODING_API_KEY`、`LLM_CODING_BASE_URL`。不回退到标准密钥。接口成功响应只验证技术连通性，[智谱套餐说明](https://docs.bigmodel.cn/cn/coding-plan/faq)要求自建应用使用标准 API。请勿将本机套餐配置部署到线上。

打开 [AI Workspace](http://localhost:3000/#ai)，问「Google 每次下跌 3% 就买，帮我回测」，再补充「相对前收盘，过去一年，本金 10000 美元，每次买 100 美元，持有 5 个交易日」。回测期限和交易条件明确后才开始回测，结果在原会话和 Experiments 中查看。尝试把买入条件改成「高于此前三个交易日的收盘均价」，可在实验详情对照交易点与盈亏。详见[回测范围](docs/modules/backtesting.md#本机实现)。

自定义 Python 仅在本机 Monty 内执行，简单百分比条件由 DSL 计算。两者共用回测账本。未接入云沙箱。

**验证观点**　可以直接说「验证过去 90 天 BTC 涨幅是否超过 ETH」。未指定时长时，助手会先询问，默认建议近 30 天。只计算选定的区间，需要比较时可继续说「再看近 30 天」。历史研究与策略回测在 Experiments 查看。一次性条件单在 Tracking 核对，审批卡不展示或请求历史模拟。

**数据与费用**　本机模式下研究 API 限回环访问。GLM 可收到问题、同会话片段、任务与结果摘要、相关记忆以及工具结果，后者可能包含账户地址、持仓与成交。向量计算在本地完成。策略回测日线来自 Yahoo Finance 或 Hyperliquid Testnet。仅本机的主 Agent 和后台研究 Agent 可使用服务端已有的 treg 凭据自动发起[可能计费的查询](docs/modules/sources/README.md)。模型关闭时 AI Workspace 提示离线或提供页面入口，不能代为执行或伪造结果。

**可选研究来源（本机）**　首次启动无需 Alpha Vantage。密钥只交给本机后端，不要在聊天、网页或仓库填写。研究行情、Premium 与仅季度 EPS 开关见[选源与回退](docs/modules/sources/README.md#选源与回退)。[本机抽查](docs/modules/sources/README.md#本机接口实测)已取得美股延迟 15 分钟的数据，实时请求被拒。见[分项验收](docs/development/todo.md#alpha-vantage-优先接入)。公网禁用 Alpha Vantage，Testnet 核价与交易不使用研究报价。

## 体验工作区

**[桌面入口](docs/development/delivery-scope.md#落地页与工作区入口)**　落地页展示研究、回测、Ideas 和 Overview 四张脱敏英文实景。界面默认英文，保留手动选择的语言。浏览器后退会恢复预览和滚动位置，从侧栏返回则回到页首。

**新手指南**　在 Overview 顶栏选择「新手指南」，AI 工作区会预填一条入门问题。可以改写或清空，点击发送后才提问。

### 服务端使用示例

先用前三个例子体验研究和提醒，无需连接钱包。[现场核验](docs/development/todo.md#3100-真实数据验收)无需重复执行。

1. 输入「比较过去 90 天 BTC 和 ETH 的涨幅」。想法验证期间可继续聊天。原会话收到简短结论，数字和来源见想法报告。
2. 输入「每天香港时间 09:00 在 Hacker News 搜索 NVDA」。委托明确且来源可用时任务在后台启动。回到 Signals 核对来源、计划和历史报告。
3. 输入「帮我跟踪英伟达价格，跌了5%告诉我」。这是价格提醒，只通知、不下单。按 [任务分类](docs/development/delivery-scope.md#从对话到交易账户)，价格提醒和定时任务都在 Signals 查看。只有触发后要下单的条件任务才进 Tracking。
4. **[本机策略管理](docs/modules/strategies/README.md#从拖动到持续监控)**　在 Strategies 点卡查看详情。将符合条件的回测拖到 Testnet 后，核对默认参数、绑定账户、签名授权状态与自动交易风险。本人确认一次才启动。无需与 AI 对话或选模式，未授权时不能启动，也不会转为模拟。

**审批提醒**　「ETH 今天相对 UTC 开盘跌 3% 就买 100 美元」是一次性带单条件，批准后触发时可能自动下单。只想了解流程请拒绝审批。在原会话追问「为什么没买」可查看决策依据。发送任何新消息（包括追问）都会使该会话待批的直接订单、带单条件和策略发布审批失效，需重新复核。已启动的任务继续运行，已提交的订单须另行撤单。

### 页面与记录

- **[本机实验与策略](docs/development/delivery-scope.md#实验与策略管理)**　从侧栏 Experiments 进入 Ideas 或策略回测。实验 AI 入口可预填新对话，发送后结合本人历史分析。Tracking 在表格工具栏组合筛选，聊天发起的[杠杆条件单](docs/development/delivery-scope.md#nvda-条件杠杆)仍先澄清再单卡批准。
- **[研究与列表](docs/development/todo.md#工作区优化)**　时效估值与本月市场问题先查资料再判断。Signals 左运行、右暂停，拖动切换。Tracking 区分监控与执行状态。Ideas 仅列问题、结果和时间。
- **[任务删除](docs/development/delivery-scope.md#任务删除)**　在 Signals 或 Tracking 详情二次确认删除，或在聊天中核对目标和数量后逐条确认。删除任务不撤销已送订单。
- [通知与详情](docs/development/todo.md#工作区优化)　点击 Signals 卡片，在详情中操作。铃铛只收业务结果与重要失败，可标已读并跳到对应记录。移除 Activity 入口，保留审计。Notebook 入口标为「开发中」。
- 服务端按账号保存工作区会话、实验、跟踪与订单。新工作区从空列表开始，旧缓存中的预置样例不再展示。保留本人记录与独立模拟账本。

## 检查

在独立工作树中运行检查，避免与本目录正在运行的前端共用构建产物。`make smoke` 使用临时端口并自行停止测试进程。已有双环境时遵循[本机双环境](#本机双环境)说明。

```sh
make check
make db-test  # 仅在已确认的本地测试库运行
make smoke
```

- `frontend/` 负责页面、交互与 HTTP 客户端。单独启动用 `npm ci`、`npm run dev`。
- `backend/` 负责 API 与业务逻辑。单独启动用 `uv sync --locked`、`uv run --locked uvicorn app.main:app --reload`。
- `experiments/` 保留隔离的选型验证，不进入应用依赖或部署镜像。

## 提交与交付

按[协作规范](AGENTS.md#从需求到合并)拆分需求，先关联 Issue 或[本地草稿](docs/development/todo.md#本地任务与证据)。单项验证后提交，按提交号复验。合入 main、推送和部署分别确认。自动推送已暂停。[GitHub Actions](.github/workflows/checks.yml) 在推送和 PR 时执行安装、检查、构建和冒烟，启用数据库的测试需另跑。交付范围见[验收摘要](docs/reference/brief.md)。
