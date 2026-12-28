# PingAI Trading Agent

PingAI 是一个用自然语言研究市场、验证交易想法和管理策略的工作台。无需钱包就能看行情、查新闻、做历史回测。交易只支持 **Hyperliquid Testnet**，默认关闭。

[使用指南](docs/guide.md) · [架构与代码导航](docs/design/architecture.md) · [Railway 部署](docs/development/railway.md) · [文档索引](docs/README.md) · [变更记录](CHANGELOG.md)

| 功能 | 可以做什么 |
| --- | --- |
| Overview 和 AI Workspace | 搜索公司或代码，管理自选，查看行情与新闻，向 AI 提问并核对来源 |
| Signals 和 Tracking | 定时研究、接收价格提醒，单独管理获批后可触发订单的一次性条件任务 |
| Experiments 和 Strategies | 检验历史假设、比较回测和盈亏，复核策略并跟踪运行状态 |
| Trading Account | 用公开地址只读查询。测试网交易另需专用代理授权，立即下单逐笔审批，自动化任务获批后可按规则执行 |

## 快速部署（Docker Compose）

准备 Git、Docker 和 Compose v2 或更新版本、Make、Python 3。需有仓库读取权限。首次构建会下载镜像、锁定的依赖和约 120 MB 的 E5 语义检索模型。

```sh
git clone https://github.com/gongye19/pingai-trading-agent.git
cd pingai-trading-agent
make setup
# 可选：在生成的 .env 中填入 LLM_API_KEY，启用 AI 对话
make up
make ps
```

等 Web、API 和数据库健康后打开 [localhost:3000](http://localhost:3000/#overview)。迁移容器成功退出是正常状态。用 `make logs` 查看日志，`make down` 停止服务并保留数据。更新时先备份，再运行 `git pull --ff-only` 和 `make up`。

## 配置

`make setup` 从 [配置模板](.env.example) 创建根目录 `.env`。修改配置后运行 `make up`。

- **端口**　默认仅监听 `127.0.0.1:3000`。占用时修改 `WEB_PORT`。远程访问、备份和无 Make 启动见[部署说明](docs/guide.md#部署与维护)。
- **模型**　默认使用智谱 GLM，按需修改 `LLM_BASE_URL` 和 `LLM_MODEL`。未填密钥时仍能打开工作台，AI 显示离线。
- **数据源**　可选配 [Alpha Vantage 和 Treg](docs/modules/sources/README.md#选源与回退)。外部模型与数据查询可能计费。
- **密钥**　自动生成的 `POSTGRES_PASSWORD` 与 `PINGAI_AGENT_KEY` 应和数据卷一起妥善保管。不要提交 `.env`、上传钱包私钥或将密钥写入前端。

## 代码架构

浏览器 → [Next.js Web 与同源代理](frontend/) → [FastAPI](backend/app/main.py) → PostgreSQL 17 + pgvector。[Worker](backend/app/worker.py) 从数据库领取任务，运行提醒、实验和订单对账。[后端模块](backend/app/) 分别负责对话、行情、实验、自动化、执行和记忆。

[Compose](docker-compose.yml) 使用 [docker/](docker/) 中的镜像构建文件。[scripts/](scripts/) 提供环境初始化、冒烟和发布脚本。[experiments/](experiments/) 仅用于独立技术验证。

## 本地开发

开发应用源码另需 Node.js 24、npm、Python 3.13、uv 和 curl。以下命令用于独立新克隆，数据库与 Compose 分开。团队工作树请先看[双环境说明](docs/development/local-environments.md)。

```sh
make install      # 按锁文件安装前后端依赖
make db           # 启动本机开发库 127.0.0.1:55437，执行迁移并安装 E5
```

在三个终端分别运行 `make api`、`make worker` 和 `make web`。打开 [工作台](http://localhost:3000) 或 [API 文档](http://127.0.0.1:8000/docs)。API 和 Worker 可沿用根目录 `.env`。若修改后端地址，按 [前端配置示例](frontend/.env.example) 设置 `frontend/.env.local`。

提交前停掉开发 Web，运行 `make check` 和 `make smoke`。仅对已核实的独立开发库运行 `make db-test`。参见[协作规范](AGENTS.md)和[集成记录](docs/development/todo.md#当前集成)。
