# PingAI Trading Agent

用自己的话表达市场观点，选择如何验证、调整和跟踪它。可以只做研究或设置提醒，也可以批准一次交易或持续策略。交易仅限 Hyperliquid 测试网。

**本机可运行**　GLM 工作区支持研究问答、想法验证、定时检索、条件跟踪和策略回测。签名默认关闭，只支持 Hyperliquid Testnet。**批准带订单的跟踪任务或发布策略后，满足条件时可自动送单。** 已实测的[直接交易](docs/modules/execution.md#测试网验收记录)与[仍待验收的自动执行](docs/development/todo.md)分开记录。

[产品范围与交付验收](docs/development/delivery-scope.md) · [产品想法与讨论](docs/design/ideas.md) · [实现状态与待办](docs/development/todo.md) · [项目文档](docs/README.md) · [外部服务与参考项目](docs/reference/external-services.md) · [开发规范](AGENTS.md) · [变更记录](CHANGELOG.md) · [Railway 部署](docs/development/railway.md)

## 从全新克隆启动

需要 Git、Node.js 24、npm、Python 3.13、uv、Make 和已启动的 Docker。下列命令适用于 macOS 和 Linux。私有仓库需要 GitHub 读取权限。

```sh
git clone https://github.com/gongye19/pingai-trading-agent.git
cd pingai-trading-agent
make install
make db
```

在仓库根目录打开三个终端，依次运行 `make api`、`make web`、`make worker`。Worker 独立运行，停掉它会暂停任务领取与自动对账。访问 [前端](http://localhost:3000) 可看到 Overview，点击左下角账户 → 设置齿轮 → Workspace 查看 API status，正常值为 Connected · Testnet，仅表示应用 API 可用。按账户的签名权限与交易所授权需另行核对。[状态接口](http://127.0.0.1:8000/api/v1/status) 返回 testnet 且 trading_enabled 为 false。[OpenAPI](http://127.0.0.1:8000/docs) 可查看接口契约。

默认端口为 3000 和 8000。若 3000 已占用，第二个终端改用 `PORT=3100 make web`，打开 [备用前端地址](http://localhost:3100)。若后端地址不同，将 `frontend/.env.example` 复制为 `frontend/.env.local` 并修改 API_BASE_URL，重启前端。仅服务端读取此变量。开发环境使用本地回环地址。退出各终端按 Ctrl+C。

## 本地账号与记忆

`make db` 启动 PostgreSQL 17 和 pgvector，执行迁移并校验本地多语言 E5 模型。首次运行需要下载镜像和模型。数据库只监听 127.0.0.1:55437。卷名为 `pingai-postgres17`，连接配置和模型在未跟踪的 `backend/.local/`。保留连接配置，勿提交、分享或删除数据卷。无数据库配置时仅提供原有浏览器模式。

同一浏览器请固定使用同一主机名。首次访问自动创建访客，登录凭证有效期 30 天。请在清除 Cookie 或换浏览器前到 **Settings → Profile** 注册，保留当前访客的数据。登录既有账号会切换工作区，不合并访客记录。

在 AI Workspace 输入「记住，我希望研究报告先讲风险」，核对后点击保存。新建会话问「我的研究报告应该怎么开头？」。可展开回复查看引用，在 **Settings → Memory** 搜索、编辑、停用、查看修订或删除。详见[记忆边界](docs/modules/agent/memory.md)。用 `make db-test` 在本地临时 schema 验证。

## 在本机启用 GLM

从 [配置示例](backend/.env.example) 创建未跟踪的 `backend/.env`，通过 `LLM_API_KEY` 配置智谱通用 API，或只用 `GLM_ENV_FILE` 指向已有的共享配置文件。服务端按进程环境、项目配置、共享文件的顺序读取同名字段。在项目配置里指定 `LLM_MODEL=glm-4.7-flash` 可覆盖共享文件中的模型。修改后重启 API。密钥不要放入前端或对话。

默认使用标准 API。此次本机联调通过 `GLM_PROFILE=coding` 和 `LLM_MODEL=glm-5.4` 单独读取共享文件的 `LLM_CODING_API_KEY`、`LLM_CODING_BASE_URL`。不回退到标准密钥。接口成功响应只验证技术连通性，[智谱套餐说明](https://docs.bigmodel.cn/cn/coding-plan/faq)要求自建应用使用标准 API。请勿将本机套餐配置部署到线上。

打开 [AI Workspace](http://localhost:3000/#ai)，确认输入框显示模型名。问「Google 每次下跌 3% 就买，帮我回测」，再补充「相对前收盘，过去一年，本金 10000 美元，每次买 100 美元，持有 5 个交易日」。条件明确后会自动开始回测，结果在原会话和 Experiments 中查看。尝试把买入条件改成「高于此前三个交易日的收盘均价」，可展开检查生成的代码和样例。详见[回测范围](docs/modules/backtesting.md#本机实现)。

自定义 Python 仅在本机 Monty 内执行，简单百分比条件由 DSL 计算。两者共用回测账本。未接入云沙箱。

**历史检验范围**　想法验证按指定时段研究，日线策略回测另有近 30 天对照。短区间回测存在已知问题，ETH 当日条件的盘中历史回放仍待补齐。详见[四类输入的验收进度](docs/development/todo.md#交付前)。

**数据与费用**　研究 API 限本机回环访问。GLM 可收到问题、同会话片段、任务与结果摘要、相关记忆以及工具结果，后者可能包含账户地址、持仓与成交。向量计算在本地完成。日线来自 Yahoo Finance 或 Hyperliquid Testnet。主 Agent 和后台研究 Agent 可使用服务端已有的 treg 凭据自动发起[可能计费的查询](docs/modules/sources/README.md)。缺少数据库或模型配置时使用本地演示，模型调用失败不会生成示例回测。

## 体验工作区

### 验证服务端流程

1. 输入「比较过去 90 天 BTC 和 ETH 的涨幅」。若以想法验证方式运行，可继续聊天，完成后回到原会话或 Experiments 的想法验证区查看结论、数字和来源。
2. 输入「每天香港时间 09:00 在 Hacker News 搜索 NVDA」。保存卡片后首次执行，随后按计划运行。Signals → Tasks 展示来源、链接和历史报告。
3. 输入「每 60 秒检查 ETH，价格高于 1 美元就提醒我」。保存后在 Tracking 查看。持续满足条件时不会重复通知。纯提醒不会下单。
4. 「ETH 今天相对 UTC 开盘跌 3% 就买 100 美元」会生成带订单的一次性跟踪任务。批准后若触发，系统会尝试提交一笔测试网订单，随后结束任务。只想查看流程时请拒绝审批。
5. 单标的策略条件明确后自动回测。已完成且有成交的实验可在详情、看板或原会话申请发布。核对规则、本金和每笔金额。批准后建立独立前向账本，标的受支持、签名可用且通过复核时，后续信号可自动送单。
6. [交易账户](http://localhost:3000/#accounts) 可绑定测试网公开地址，查询余额、委托、持仓与成交。对话直接下单或撤单需逐次批准。以交易所回执核对执行结果，详见[交易边界](docs/modules/execution.md)。

### 其他页面与本地示例

页面可能同时展示服务端记录和浏览器示例。首页自选曲线、本地手动成交、笔记、市场动态和悬浮助手均使用本地演示数据。只有测试网回执能证明交易所成交。

点击左下角账户，在快捷菜单或 Account Settings → Profile 里选择美股、虚拟资产或两者，并可切换简体中文或 English。默认美股和英文。首页按偏好展示自选和市场资讯，下方的策略和信号各占一半。点击策略可查看模拟盈亏曲线。其他页面统一保留两个市场的记录，旧链接仍可打开。偏好仅在当前浏览器保存。

1. **Signals** 在 AI Workspace 说「每天帮我搜集 X 上的 AI 热点」，核对来源、时区、频率后保存。Tasks 管理任务及历次报告，Tracking 查看价格提醒。在首页 Watchlist 点击价格，再选 Track a signal 设置阈值。右上角铃铛汇总任务结果和价格触发，点击定位到对应报告或提醒。按 `/` 搜索当前列表。
2. **Strategies → Experiments** 点击整张卡进入独立实验页，或在 AI Workspace 输入「Google 每次下跌 3% 就买入测试一下」。选择比较基准，或补充「和5天前比，回测一年，每笔200美元，持有5天」。GLM 实验使用历史日线，有独立结果和近 30 天对照，追问可提出新版本。本地示例使用合成价格，可用 Revise 修订。其它研究问题可保存计划或输入事件发生后的收益做描述统计。
3. **Strategies → Board** 看板和实验库各自支持按 `/` 搜索。看板在实验、模拟盘、实盘、废弃四列拖动卡片，也可用卡片菜单。将已完成的示例价格实验拖到模拟盘，在弹窗中核对本金和每次买入金额后发布。模拟盘对应 Hyperliquid Testnet，实盘对应 Mainnet。仅运行中的虚拟资产模拟卡可复核限额并保存独立的实盘草稿，原卡保留。当前只保存本地配置，美股仅支持本地回放。点击卡片进入详情。
4. **AI Workspace** 保留主导航的展开状态，在独立会话栏新建、搜索或切换会话。悬停会话后点击省略号可置顶、重命名或删除。输入框固定在底部，切换会话时各自保留未发送草稿，离开工作区或刷新后清除草稿。新对话可引用一条笔记。试着说「Google 每次下跌 3% 就买入测试一下」，确认后继续问回测假设。实验结果会回到发起会话。本地示例可用「发布到模拟盘，本金 5000，每次买入 125」预填发布配置。市场、策略与笔记的对话按来源分开。全局助手独立接收操作指令。
5. **左侧悬浮助手** 拖动圆形按钮可调整位置，单击展开，拖动标题可移动窗口，Esc 收起，主页面保持原宽度。可试「打开谷歌实验」「查看 AAPL 30 天走势」「保存笔记：下次关注苹果财报」「暂停 NVDA 策略」。查看执行步骤或停止操作。策略暂停需要在原页面确认。当前为本地指令演示，没有通用模型或操作系统控制权。
6. **Activity** 查看操作和回执，按来源筛选。站内通知由铃铛汇总，定时报告在 Signals 查看，价格提醒在 Tracking 查看。
7. **买卖点** 打开已完成的价格实验或模拟策略的回测区，悬停或点击 K 线查看价格与成交，用左右箭头、滑杆或交易明细定位。B 为买入，S 为卖出。D 表示样本日序号。发布后的交易与历史回测分开。
8. **Notebook** 左栏切换 Sources 与 Sessions。每条对话保存独立的资料选择和摘录，支持搜索、置顶、改名和删除。可添加文件、链接和摘录，记录与 AI Workspace 分开。新建或打开笔记时右侧展开文档。用 [[标题]] 或关联按钮连接资料，选中文字后可发起讨论、创建信号或验证策略。笔记中的偏好只用于本地预览，不会写入账号记忆。
9. **交易账户** 打开 [Trading accounts](http://localhost:3000/#accounts)，对照左侧 Testnet 模拟盘和右侧 Mainnet 实盘的连接状态。切换到「示例数据」查看 Testnet 样例。试着在「当前委托」搜索 T-2088，核对两次成交和剩余数量。发布后从策略详情选择「模拟一次成交」，再切换到「我的账户」在独立的本地回放区核对订单、持仓和资金，两个网络的账户均不变。示例操作不访问交易所。
10. 用 ⌘K 或 Ctrl+K 查找实验、任务和策略。左下角账户 → 设置齿轮 → Workspace → Reset demo data 确认后重置两个市场的演示记录、笔记、附件及笔记偏好，保留语言、市场和连接设置。请勿输入密钥和敏感信息。

首页 Watchlist 点击标的代码切换单标的曲线，点击价格查看详情，右上角可编辑自选。曲线使用合成数据，默认 1 天，全部为 180 天。Signals 展示可滚动的报告与触发提醒，点消息看详情，点 Manage 管理任务。展开本地示例仅回放浏览器数据。Market updates 可用中英文对比示例行情，或将问题带入 AI 工作区。Settings 可保存模型服务商、模型名称、钱包公开地址和 Hyperliquid 只读测试网配置草稿。这些偏好不授予签名权限，勿填写凭据。

Workspace 会话、GLM 实验、任务、提醒、策略跟踪和测试网订单按账号保存在 PostgreSQL，由 worker 持续运行。页面设置和演示数据仍保留在浏览器。工作区的导航和本地示例发布仍由本地规则处理。X 检索仅验证过模拟响应。

当前只验收桌面 Web。[后续开发待办](docs/development/todo.md)记录真实服务、授权和数据接入进度。

## 检查

停止本地前端开发进程后运行以下命令。联调测试使用临时端口并自行停止服务。

```sh
make check
make db-test  # 需要先运行 make db
make smoke
```

- `frontend/` 负责页面、交互与 HTTP 客户端。单独启动用 `npm ci`、`npm run dev`。
- `backend/` 负责 API 与业务逻辑。单独启动用 `uv sync --locked`、`uv run --locked uvicorn app.main:app --reload`。
- `experiments/` 保留隔离的选型验证，不进入应用依赖或部署镜像。

## 提交与交付

每个可验证改动独立提交，并记录原因。每小时自动推送已暂停，按需手动推送。GitHub Actions 复跑安装、检查和服务联调。推送与部署分开管理。交付范围见[验收摘要](docs/reference/brief.md)。
