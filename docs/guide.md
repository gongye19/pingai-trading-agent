# 使用指南

[快速部署](../README.md#快速部署docker-compose) · [文档索引](README.md) · [Railway 生产手册](development/railway.md)

## 部署与维护

本机推荐按 [README](../README.md) 运行 `make setup` 和 `make up`。没有 Make 时在仓库根目录执行以下命令。使用独立版 Compose 时将 `docker compose` 换成 `docker-compose`。

```sh
python3 scripts/setup.py
docker compose up -d --build
docker compose ps -a
curl -fsS http://localhost:3000/health
curl -fsS -H 'X-PingAI: workspace' http://localhost:3000/api/status
```

- `db` 提供 PostgreSQL 和 pgvector。`migrate` 应以 0 退出。后台任务需要 `worker` 持续运行。只有 `net` 映射端口，Web 与 API 共用它的回环网络。Web 存活和 API 就绪须分别检查。
- 端口占用时，在根目录 `.env` 修改 `WEB_PORT` 并重新运行 `make up`。访问地址和检查命令使用同一端口。远程主机可用 `ssh -L 3000:127.0.0.1:3000 user@host` 后访问本机 3000。公网部署请按 [Railway 手册](development/railway.md) 配置服务端代理。
- 多个克隆在同一台机器上运行时，给每个克隆设置不同的 `COMPOSE_PROJECT_NAME` 和 `WEB_PORT`，启动和关闭时保持一致。未指定项目名时默认共用 `pingai` 项目。
- 首次构建需要能访问容器镜像仓库、npm、Python 依赖源和 Hugging Face。若 E5 下载失败，检查网络后重试。不要跳过校验。
- 升级前备份数据库和对应的 `.env`，妥善保管。以下命令在仓库外写入本地备份。停机用 `make down`，加 `-v` 会删除数据卷。

```sh
(umask 077 && docker compose exec -T db pg_dump -Fc -U postgres pingai > "$HOME/pingai-$(date +%Y%m%d-%H%M%S).dump")
```

## 功能与权限

打开 [Overview](http://localhost:3000/#overview) 即可查行情。搜索公司名 `Nvidia` 或代码 `NVDA`，核对结果后点选或用方向键和回车添加。普通代码与 `hl:` 开头的测试网合约分别取价。切换标的会更新新闻，点击 AI 分析只预填草稿。数据覆盖范围见[行情和新闻](modules/sources/README.md#自选搜索与新闻)。

研究、历史回测和纯提醒无需钱包。查看交易账户时，在设置 → Connections 输入测试网主账户公开地址，或通过浏览器钱包连接。只读连接不提供签名权限。

- **交易授权**　请核对 Arbitrum Sepolia（421614）、主账户和代理地址。使用[浏览器钱包授权](modules/execution.md#浏览器钱包授权)时，授权代理与批准交易分开。已有[本机手动签名](modules/execution.md#本机签名配置)时不能叠加代理。
- **订单与账户**　[即时交易](modules/execution.md#原生交易复核与回执)逐笔复核。带单跟踪和自动策略获批后可能自行下单。[账户操作](modules/execution.md#本人签名的账户操作)需本人签名。支持范围见 [Testnet 对照](modules/execution.md#testnet-能力与验收对照)。
- **防止重复提交**　结果未知时先刷新并核对回执。停用代理后在 [Hyperliquid Testnet](https://app.hyperliquid-testnet.xyz/) 核实撤权。不要在网页或对话中提交任何私钥或助记词。

## Railway 工作台

生产 Web、API 和 Worker 同设 `PINGAI_WORKSPACE_MODE=testnet` 时使用与本机相同的策略管理、运行、跟踪、实验、账户与测试网连接页面。未显式开启时限访客研究。访客数据按会话隔离。同一浏览器配置的普通标签页共享 Cookie，访客 Cookie 默认 30 天。换浏览器、清除 Cookie 或会话过期后可能失去原记录。自选只预填标的代码，市场数据与新闻取自上游，策略和信号只显示当前工作区的记录。本机钱包和历史不随代码发布。PingAI 托管站点的模型上限按 UTC 日计算，全站 100 次、单用户 10 次[上游请求](development/railway.md#隔离预算与交易边界)。

## 本地账号与记忆

Docker Compose 部署自带 PostgreSQL 17、pgvector 和本地 E5 模型，数据在卷 `pingai_pgdata`，见 [README](../README.md#快速部署docker-compose)。以下为源码开发：全新克隆使用 `make db` 启动 PostgreSQL 17 和 pgvector，执行迁移并校验本地多语言 E5 模型。首次运行需要下载镜像和模型。新建实例默认监听 127.0.0.1:55437。卷名为 `pingai-postgres17`，连接配置和模型在未跟踪的 `backend/.local/`。保留连接配置，勿提交、分享或删除数据卷。

同一浏览器请固定使用同一主机名。首次访问自动创建访客，登录凭证有效期 30 天。未注册访客清除 Cookie 后无法恢复。切换工作区不合并账号数据。设置页只显示连接与偏好，服务端继续隔离不同工作区。

模型可用时，在 AI Workspace 输入「记住，我希望研究报告先讲风险」。原消息显示保存回执时可按版本撤回。跨会话更正与撤回后的引用边界见[记忆说明](modules/agent/memory.md#长期记忆如何写入)。

## 在本机启用 GLM

在根目录 `.env` 填写 `LLM_API_KEY`，配置智谱通用 API，Docker Compose 与 `make api`、`make worker` 共用此文件，见 [配置示例](../.env.example)。源码开发仍可使用未跟踪的 `backend/.env`（[示例](../backend/.env.example)），或只用 `GLM_ENV_FILE` 指向已有的共享配置文件。服务端按进程环境（含根目录 `.env`）、`backend/.env`、共享文件的顺序读取同名字段。在项目配置里指定 `LLM_MODEL=glm-4.7-flash` 可覆盖共享文件中的模型。修改后重启 API 和 Worker，Docker 部署运行 `make up`。密钥不要放入前端或对话。

新克隆默认使用标准 API。请确认所选模型和套餐允许你的使用方式。不同环境的凭据单独配置。生产环境变量见[网络与变量](development/railway.md#网络与变量)。

打开 [AI Workspace](http://localhost:3000/#ai)，问「Google 每次下跌 3% 就买，帮我回测」，再补充「相对前收盘，过去一年，本金 10000 美元，每次买 100 美元，持有 5 个交易日」。回测期限和交易条件明确后才开始回测，结果在原会话和 Experiments 中查看。尝试把买入条件改成「高于此前三个交易日的收盘均价」，可在实验详情对照交易点与盈亏。详见[回测范围](modules/backtesting.md#本机实现)。

自定义 Python 仅在后端 Monty 沙箱内执行，简单百分比条件由 DSL 计算。两者共用回测账本。未接入云沙箱。

**验证观点**　可以直接说「验证过去 90 天 BTC 涨幅是否超过 ETH」。未指定时长时，助手会先询问，默认建议近 30 天。只计算选定的区间，需要比较时可继续说「再看近 30 天」。历史研究与策略回测在 Experiments 查看。一次性条件单在 Tracking 核对，审批卡不展示或请求历史模拟。

**数据与费用**　本机模式下研究 API 限回环访问。GLM 可收到问题、同会话片段、任务与结果摘要、相关记忆以及工具结果，后者可能包含账户地址、持仓与成交。向量计算在本地完成。策略回测日线来自 Yahoo Finance 或 Hyperliquid Testnet。配置并启用 Treg 后，主 Agent 和后台研究 Agent 可使用服务端已有的 treg 凭据自动发起[可能计费的查询](modules/sources/README.md)。模型关闭时 AI Workspace 提示离线或提供页面入口，不能代为执行或伪造结果。

**可选研究来源（本机）**　首次启动无需 Alpha Vantage。密钥只交给本机后端，不要在聊天、网页或仓库填写。研究行情、Premium 与仅季度 EPS 开关见[选源与回退](modules/sources/README.md#选源与回退)。[本机抽查](modules/sources/README.md#本机接口实测)已取得美股延迟 15 分钟的数据，实时请求被拒。见[分项验收](development/todo.md#alpha-vantage-优先接入)。Railway 需另行开启相应的托管数据源。Testnet 核价与交易不使用研究报价。

## 体验工作区

**[桌面入口](development/delivery-scope.md#落地页与工作区入口)**　落地页首先展示 Overview，另有研究、回测和 Ideas 脱敏英文预览。界面默认英文，保留手动选择的语言。浏览器后退会恢复预览和滚动位置，从侧栏返回则回到页首。

**新手指南**　在 Overview 顶栏选择「新手指南」，AI 工作区会预填一条入门问题。可以改写或清空，点击发送后才提问。

### 服务端使用示例

先用前三个例子体验研究和提醒，无需连接钱包。[现场核验](development/todo.md#3100-真实数据验收)无需重复执行。

1. 输入「比较过去 90 天 BTC 和 ETH 的涨幅」。想法验证期间可继续聊天。原会话收到简短结论，数字和来源见想法报告。
2. 输入「每天香港时间 09:00 在 Hacker News 搜索 NVDA」。委托明确且来源可用时任务在后台启动。回到 Signals 核对来源、计划和历史报告。
3. 输入「帮我跟踪英伟达价格，跌了5%告诉我」。这是价格提醒，只通知、不下单。按 [任务分类](development/delivery-scope.md#从对话到交易账户)，价格提醒和定时任务都在 Signals 查看。只有触发后要下单的条件任务才进 Tracking。
4. **[策略管理](modules/strategies/README.md#从拖动到持续监控)**　在 Strategies 点卡查看详情。将符合条件的回测拖到 Testnet 后，核对默认参数、绑定账户、签名授权状态与自动交易风险。本人确认一次才启动。无需与 AI 对话或选模式，未授权时不能启动，也不会转为模拟。

**审批提醒**　「ETH 今天相对 UTC 开盘跌 3% 就买 100 美元」是一次性带单条件，批准后触发时可能自动下单。只想了解流程请拒绝审批。在原会话追问「为什么没买」可查看决策依据。发送任何新消息（包括追问）都会使该会话待批的直接订单、带单条件和策略发布审批失效，需重新复核。已启动的任务继续运行，已提交的订单须另行撤单。

### 页面与记录

- **[实验与策略](development/delivery-scope.md#实验与策略管理)**　从侧栏 Experiments 进入 Ideas 或策略回测。实验 AI 入口可预填新对话，发送后结合本人历史分析。Tracking 在表格工具栏组合筛选，聊天发起的[杠杆条件单](development/delivery-scope.md#nvda-条件杠杆)仍先澄清再单卡批准。
- **[研究与列表](development/todo.md#工作区优化)**　时效估值与本月市场问题先查资料再判断。Signals 左运行、右暂停，拖动切换。Tracking 区分监控与执行状态。Ideas 仅列问题、结果和时间。
- **[任务删除](development/delivery-scope.md#任务删除)**　在 Signals 或 Tracking 详情二次确认删除，或在聊天中核对目标和数量后逐条确认。删除任务不撤销已送订单。
- [通知与详情](development/todo.md#工作区优化)　点击 Signals 卡片，在详情中操作。铃铛只收业务结果与重要失败，可标已读并跳到对应记录。移除 Activity 入口，保留审计。Notebook 入口标为「开发中」。
- 服务端按账号保存工作区会话、实验、跟踪与订单。新工作区从空列表开始，旧缓存中的预置样例不再展示。保留本人记录与独立模拟账本。
