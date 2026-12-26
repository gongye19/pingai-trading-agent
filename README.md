# PingAI Trading Agent

把市场观点整理成可验证的信号和策略，跟踪决策与盈亏。执行范围仅限 Hyperliquid 测试网。

**当前可运行**　中英文交互原型支持从想法生成规则草稿、复核、保存模拟策略及查看样例盈亏。浏览器本地保存修改。仅连接 FastAPI 状态接口，交易关闭。尚无登录、模型、历史行情、实时跟踪或测试网成交。

[项目文档](docs/README.md) · [外部服务与参考项目](docs/reference/external-services.md) · [开发规范](AGENTS.md) · [变更记录](CHANGELOG.md) · [Railway 部署](docs/development/railway.md)

## 从全新克隆启动

需要 Git、Node.js 24、npm、Python 3.13、uv、Make。下列命令适用于 macOS 和 Linux。私有仓库需要 GitHub 读取权限。

```sh
git clone https://github.com/gongye19/pingai-trading-agent.git
cd pingai-trading-agent
make install
```

在仓库根目录打开两个终端，第一个执行 `make api`，第二个执行 `make web`。访问 [前端](http://localhost:3000) 可看到 Overview，点击左下角账户 → Settings 查看 API status，正常值为 Connected · Testnet。[状态接口](http://127.0.0.1:8000/api/v1/status) 返回 testnet 且 trading_enabled 为 false。[OpenAPI](http://127.0.0.1:8000/docs) 可查看接口契约。

默认端口为 3000 和 8000。若 3000 已占用，第二个终端改用 `PORT=3100 make web`，打开 [备用前端地址](http://localhost:3100)。若后端地址不同，将 `frontend/.env.example` 复制为 `frontend/.env.local` 并修改 API_BASE_URL，重启前端。仅服务端读取此变量。开发环境使用本地回环地址。退出各终端按 Ctrl+C。

## 体验工作区

点击左下角账户，在快捷菜单或 Profile 里选择美股、虚拟资产或两者，并可切换简体中文或 English。默认美股和英文。首页按偏好展示自选和市场资讯，下方的策略和信号各占一半。点击策略可查看模拟盈亏曲线。其他页面统一保留两个市场的记录，旧链接仍可打开。偏好仅在当前浏览器保存。

1. **Signals** 输入「每天从 X 找 AI 热点」。核对来源示例、时区和频率，预览后保存任务。可手动预览、暂停、改版、查历史或转入实验。价格提醒在 Add alert。
2. **Strategies → Experiments** 点击整张卡进入独立实验页，或输入「Google 每次下跌 3% 就买入测试一下」。选择比较基准，或补充「和5天前比，回测一年，每笔200美元，持有5天」。确认后查看合成价格的回测、近 30 天对照及成交记录。用 Revise 保留原结果并开始下一次实验。其它研究问题可保存计划或输入事件发生后的收益做描述统计。
3. **Strategies → Board** 在实验、模拟盘、实盘、废弃四列拖动卡片，也可用卡片菜单。完成价格实验后拖到模拟盘并复核发布。仅运行中的虚拟资产模拟卡可申请进入实盘列，确认限额后生成独立的 Hyperliquid 测试网预览，原模拟盘保留。美股仅支持模拟。点击卡片进入详情。
4. **AI Workspace** 在工作区内开始新对话，或通过最近对话和 History 搜索、恢复会话。新对话可引用一条笔记。试着先问「NVDA」，再追问「价格多少」。市场、策略与笔记的对话按来源分开。全局助手独立接收操作指令。
5. **左侧悬浮助手** 拖动标题可移动窗口，Esc 收起，主页面保持原宽度。可试「打开谷歌实验」「查看 AAPL 30 天走势」「保存笔记：下次关注苹果财报」「暂停 NVDA 策略」。查看执行步骤或停止操作。策略暂停需要在原页面确认。当前为本地指令演示，没有通用模型或操作系统控制权。
6. **Activity** 在同一处查看提醒、业务操作和助手回执，切换来源或未读状态。点击记录查看详情。
7. **买卖点** 打开已完成的价格实验或模拟策略的回测区，悬停或点击 K 线查看价格与成交，用左右箭头、滑杆或交易明细定位。B 为买入，S 为卖出。D 表示样本日序号。发布后的交易与历史回测分开。
8. **Notebook** 添加文件、链接或摘录，在正文写观点。用 [[标题]] 或关联按钮连接资料，选中文字后可发起讨论、创建信号或验证策略。确认个人偏好后，可在普通新对话问「我的偏好是什么」。在原笔记中编辑或撤回偏好。
9. **交易账户** 打开 [Trading accounts](http://localhost:3000/#accounts)，对照模拟与 Hyperliquid 测试网示例。试着在「当前委托」搜索 T-2088，核对两次成交和剩余数量。切换到「我的账户」查看未接入状态。无钱包读取或交易能力。
10. 用 ⌘K 或 Ctrl+K 查找实验、任务和策略。左下角账户 → Settings → Reset demo data 确认后重置两个市场的演示记录、笔记、附件及笔记偏好，保留语言、市场和连接设置。请勿输入密钥和敏感信息。

首页 Watchlist 点击标的代码切换单标的曲线，点击价格查看详情，右上角可编辑自选。曲线使用合成数据，默认 1 天，全部为 180 天。Signals 展示可滚动的报告与触发提醒，点消息看详情，点 Manage 管理任务。页面打开时会分批回放有限的示例消息，不会创建后台任务。Market updates 可用中英文对比示例行情，或将问题带入 AI 工作区。Settings 可保存模型服务商、模型名称、钱包公开地址和 Hyperliquid 只读测试网配置草稿。没有实际授权或连接，勿填写凭据。

各页面共用浏览器本地数据，支持刷新恢复。自然语言由有限的本地规则解析。没有后台调度、真实 X 检索、远程沙箱或订单执行。

当前只验收桌面 Web。[后续开发待办](docs/development/todo.md)记录真实服务、授权和数据接入进度。

## 检查

停止本地前端开发进程后运行以下命令。联调测试使用临时端口并自行停止服务。

```sh
make check
make smoke
```

- `frontend/` 负责页面、交互与 HTTP 客户端。单独启动用 `npm ci`、`npm run dev`。
- `backend/` 负责 API 与业务逻辑。单独启动用 `uv sync --locked`、`uv run --locked uvicorn app.main:app --reload`。
- `experiments/` 保留隔离的选型验证，不进入应用依赖或部署镜像。

## 提交与交付

每个可验证改动独立提交，并记录原因。每小时自动推送已暂停，按需手动推送。GitHub Actions 复跑安装、检查和服务联调。推送与部署分开管理。交付范围见[验收摘要](docs/reference/brief.md)。
