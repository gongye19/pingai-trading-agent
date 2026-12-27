# PingAI Trading Agent

用自己的话表达市场观点，选择如何验证、调整和跟踪它。可以只做研究或设置提醒，也可以批准一次交易或持续策略。交易仅限 Hyperliquid 测试网。

**本机可运行**　GLM 工作区支持研究问答、想法验证、定时检索、条件跟踪和策略回测。签名默认关闭，只支持 Hyperliquid Testnet。**批准带订单的跟踪任务或允许 Testnet 执行的策略后，满足条件时可自动送单。** [历史实测](docs/modules/execution.md#测试网验收记录)覆盖脚本复核、测试网成交与账户页回显。聊天审批到成交的整条路径仍待[本轮验收](docs/development/todo.md#交付前)。

[产品范围与交付验收](docs/development/delivery-scope.md) · [产品想法与讨论](docs/design/ideas.md) · [实现状态与待办](docs/development/todo.md) · [项目文档](docs/README.md) · [外部服务与参考项目](docs/reference/external-services.md) · [开发规范](AGENTS.md) · [变更记录](CHANGELOG.md) · [Railway 部署](docs/development/railway.md)

## 本机双环境

按 00 交接，两个环境当前基线均为 `629a23e`。以下使用说明按基线编写。[本轮需求与待验项](docs/development/todo.md#工作区优化)另列。已有双环境的工作树跳过全新克隆步骤。

| 前端端口 | 用途 | 使用注意 |
| --- | --- | --- |
| 3100 | 用户体验 | 00 已完成[账户、代理授权与签名、日报、实验和跟踪回放核验](docs/development/todo.md#3100-真实数据验收)，无新增订单。开发与测试不访问 |
| 3101 | 独立开发快照 | 关闭外部模型与钱包，以快照 `REVISION` 核对版本。仅由 00 更新，角色分支提交不自动刷新 |

**现有工作树默认不要运行 `make db`。** 开发工作树的 `backend/.local/` 已配置独立开发库 55438 和 E5。运行 `make db-test` 前核对实际连接目标，确认是本机开发库 55438 后再用临时 schema 测试。配置不符时停止数据库检查，保留原配置，不切换到体验库。不要在两套环境间复制凭据或重启共享服务。

## 从全新克隆启动

以下步骤仅用于尚未配置上述环境的独立新克隆。需要 Git、Node.js 24、npm、Python 3.13、uv、Make 和已启动的 Docker。下列命令适用于 macOS 和 Linux。私有仓库需要 GitHub 读取权限。

```sh
git clone https://github.com/gongye19/pingai-trading-agent.git
cd pingai-trading-agent
make install
make db
```

在仓库根目录打开三个终端，依次运行 `make api`、`make web`、`make worker`。Worker 独立运行，停掉它会暂停任务领取与自动对账。访问 [前端](http://localhost:3000) 可看到 Overview。API 连通后仍需单独核对账户的签名权限与交易所授权。[状态接口](http://127.0.0.1:8000/api/v1/status) 返回 testnet 且 trading_enabled 为 false。[OpenAPI](http://127.0.0.1:8000/docs) 可查看接口契约。

默认端口为 3000 和 8000。若 3000 已占用，选择空闲端口运行前端，避开上述保留端口。若后端地址不同，将 `frontend/.env.example` 复制为 `frontend/.env.local` 并修改 API_BASE_URL，重启前端。仅服务端读取此变量。开发环境使用本地回环地址。退出各终端按 Ctrl+C。

## 本地账号与记忆

全新克隆使用 `make db` 启动 PostgreSQL 17 和 pgvector，执行迁移并校验本地多语言 E5 模型。首次运行需要下载镜像和模型。新建实例默认监听 127.0.0.1:55437。卷名为 `pingai-postgres17`，连接配置和模型在未跟踪的 `backend/.local/`。保留连接配置，勿提交、分享或删除数据卷。无数据库配置时仅提供原有浏览器模式。

同一浏览器请固定使用同一主机名。首次访问自动创建访客，登录凭证有效期 30 天。未注册访客清除 Cookie 后无法恢复。切换工作区不合并账号数据。移除 Local account 区块是本轮界面目标，服务端账号隔离保持不变。

模型可用时，在 AI Workspace 输入「记住，我希望研究报告先讲风险」。原消息显示保存回执时可按版本撤回。跨会话更正与撤回后的引用边界见[记忆说明](docs/modules/agent/memory.md#长期记忆如何写入)。

## 在本机启用 GLM

从 [配置示例](backend/.env.example) 创建未跟踪的 `backend/.env`，通过 `LLM_API_KEY` 配置智谱通用 API，或只用 `GLM_ENV_FILE` 指向已有的共享配置文件。服务端按进程环境、项目配置、共享文件的顺序读取同名字段。在项目配置里指定 `LLM_MODEL=glm-4.7-flash` 可覆盖共享文件中的模型。修改后重启 API。密钥不要放入前端或对话。

默认使用标准 API。此次本机联调通过 `GLM_PROFILE=coding` 和 `LLM_MODEL=glm-5.4` 单独读取共享文件的 `LLM_CODING_API_KEY`、`LLM_CODING_BASE_URL`。不回退到标准密钥。接口成功响应只验证技术连通性，[智谱套餐说明](https://docs.bigmodel.cn/cn/coding-plan/faq)要求自建应用使用标准 API。请勿将本机套餐配置部署到线上。

打开 [AI Workspace](http://localhost:3000/#ai)，确认输入框显示模型名。问「Google 每次下跌 3% 就买，帮我回测」，再补充「相对前收盘，过去一年，本金 10000 美元，每次买 100 美元，持有 5 个交易日」。条件明确后会自动开始回测，结果在原会话和 Experiments 中查看。尝试把买入条件改成「高于此前三个交易日的收盘均价」，可展开检查生成的代码和样例。详见[回测范围](docs/modules/backtesting.md#本机实现)。

自定义 Python 仅在本机 Monty 内执行，简单百分比条件由 DSL 计算。两者共用回测账本。未接入云沙箱。

**近 30 天表现**　观点研究在主区间旁提供同方法的近 30 天对照。UTC 开盘条件可在 Tracking 或对话内审批卡查看 4 小时 K 线历史模拟。两者与日线策略回测分别核验，见[验收进度](docs/development/todo.md#交付前)。

**数据与费用**　研究 API 限本机回环访问。GLM 可收到问题、同会话片段、任务与结果摘要、相关记忆以及工具结果，后者可能包含账户地址、持仓与成交。向量计算在本地完成。日线来自 Yahoo Finance 或 Hyperliquid Testnet。主 Agent 和后台研究 Agent 可使用服务端已有的 treg 凭据自动发起[可能计费的查询](docs/modules/sources/README.md)。模型关闭时 AI Workspace 提示离线或提供页面入口，不能代为执行或伪造结果。

## 体验工作区

### 服务端使用示例

以下是操作示例。3100 已完成的[现场核验](docs/development/todo.md#3100-真实数据验收)无需重复执行。

1. 输入「比较过去 90 天 BTC 和 ETH 的涨幅」。若以想法验证方式运行，可继续聊天，完成后回到原会话或 Experiments 的想法验证区查看结论、数字和来源。
2. 输入「每天香港时间 09:00 在 Hacker News 搜索 NVDA」。委托明确且来源可用时任务在后台启动。回到 Signals 核对来源、计划和历史报告。
3. 输入「每 60 秒检查 ETH，价格高于 1 美元就提醒我」。在 Tracking 查看条件和状态。持续满足条件时不会重复通知，纯提醒不会下单。
4. 「ETH 今天相对 UTC 开盘跌 3% 就买 100 美元」会生成带订单的一次性跟踪任务。批准后若触发，系统会尝试提交一笔测试网订单，随后结束任务。只想查看流程时请拒绝审批。
5. 策略实验条件明确后自动回测。本人已完成且有回测成交的策略实验可申请发布。复核规则、本金、单笔金额及模式。仅模拟不会自动升级为 Testnet 送单。新看板的[拖动发布流程](docs/modules/strategies/README.md#从拖动到持续监控)待验。
6. 在 Connections 查看已有 Testnet 连接，在 Trading accounts 核对余额、委托、持仓和成交。账户查询不授予交易权限，详见[交易边界](docs/modules/execution.md)。

**审批提醒**　在原会话追问「为什么没买」可查看决策依据。发送任何新消息（包括追问）都会使该会话待批的直接订单、带单条件和策略发布审批失效，需重新复核。已启动的任务继续运行，已提交的订单须另行撤单。

### 页面与记录

- Experiments 独立展示想法与策略实验。Strategies 查看发布后的跟踪实例，Activity 按来源回查操作，铃铛定位到报告或提醒。
- Notebook 中栏切换 Chat 和 Sessions，左栏勾选资料。Notebook 会话、摘录和工作区对话各自独立。
- 服务端按账号保存工作区会话、实验、跟踪与订单。基线仍含浏览器预置记录，不能用于证明真实运行或成交。本轮[移除样例与界面验收](docs/development/delivery-scope.md#ai-入口如何联通)保留本人记录与独立模拟账本。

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

每个可验证改动独立提交，并记录原因。每小时自动推送已暂停，按需手动推送。GitHub Actions 复跑安装、检查和服务联调。推送与部署分开管理。交付范围见[验收摘要](docs/reference/brief.md)。
