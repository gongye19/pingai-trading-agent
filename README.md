# PingAI Trading Agent

把市场观点整理成可验证的信号和策略，跟踪决策与盈亏。执行范围仅限 Hyperliquid 测试网。

**当前可运行**　英文交互原型支持从想法生成规则草稿、复核、保存模拟策略及查看样例盈亏。浏览器本地保存修改。仅连接 FastAPI 状态接口，交易关闭。尚无登录、模型、历史行情、实时跟踪或测试网成交。

[项目文档](docs/README.md) · [开发规范](AGENTS.md) · [变更记录](CHANGELOG.md) · [Railway 部署](docs/development/railway.md)

## 从全新克隆启动

需要 Git、Node.js 24、npm、Python 3.13、uv、Make。下列命令适用于 macOS 和 Linux。私有仓库需要 GitHub 读取权限。

```sh
git clone https://github.com/gongye19/pingai-trading-agent.git
cd pingai-trading-agent
make install
```

在仓库根目录打开两个终端，第一个执行 `make api`，第二个执行 `make web`。访问 [前端](http://localhost:3000) 可看到 Overview，点击 Demo mode 查看 API status，正常值为 Connected。[状态接口](http://127.0.0.1:8000/api/v1/status) 返回 testnet 且 trading_enabled 为 false。[OpenAPI](http://127.0.0.1:8000/docs) 可查看接口契约。

默认端口为 3000 和 8000。若 3000 已占用，第二个终端改用 `PORT=3100 make web`，打开 [备用前端地址](http://localhost:3100)。若后端地址不同，将 `frontend/.env.example` 复制为 `frontend/.env.local` 并修改 API_BASE_URL，重启前端。仅服务端读取此变量。开发环境使用本地回环地址。退出各终端按 Ctrl+C。

## 体验工作区

默认打开 US Stocks（美股），顶部可切换至 Digital Assets（数字资产）。两栏分别保存策略、信号、笔记和关注列表。数字资产沿用原有本地记录。

1. 在 AI Workspace 选择 NVDA 下跌示例，或输入「今天英伟达跌 3%，买入 100 美元」。展开步骤，查看规则和合成数据回测。模糊想法可用 Save note 存入 Notebook。
2. 选择 Review strategy，调整金额，复核后保存。新策略显示 No fills yet。打开已有策略可查看样例曲线、修改版本、暂停并回看 Activity。
3. 在 Signals 独立跟踪价格条件。用 ⌘K 或 Ctrl+K 查找策略和笔记。Demo mode → Reset demo data 仅清除当前市场的本地修改，请勿输入真实密钥或私密信息。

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
