# PingAI Trading Agent

[English](README.md) · **简体中文**

用自然语言研究市场、验证交易想法，并把通过回测的规则交给策略管理。默认使用 **Yahoo Finance**，启动后就能看行情和新闻。交易仅支持 **Hyperliquid Testnet**，默认关闭。

[快速部署](#快速部署docker-compose) · [配置](#配置) · [功能](#功能) · [代码架构](#代码架构) · [本地开发](#本地开发)

## 快速部署（Docker Compose）

准备好 Git、Docker 和 Compose v2 或更高版本、Python 3、Make。容器构建时会安装前后端依赖，首次构建还会下载约 120 MB 的本地语义检索模型。

**1. 克隆仓库并初始化配置**

```sh
git clone https://github.com/gongye19/pingai-trading-agent.git
cd pingai-trading-agent
make setup
```

**2. 选择要启用的功能**

只看行情和新闻可跳到第 3 步。需要 AI 对话时，先在根目录 `.env` 填写 `LLM_API_KEY`。其他选项见[配置](#配置)。

**3. 启动并检查服务**

```sh
make up
make ps
```

等数据库、API 和 Web 就绪后，打开 [工作台](http://localhost:3000/#overview)。`migrate` 完成迁移后退出属于正常现象。可以用以下命令检查 API，响应中的 `api` 应为 `ready`。

```sh
curl -fsS -H 'X-PingAI: workspace' http://localhost:3000/api/status
```

排查启动问题时用 `make logs` 查看日志。停止服务用 `make down`，数据卷会保留。没有 Make、端口被占用或需要备份数据时，参见[部署与维护](docs/guide.md#部署与维护)。

## 配置

`make setup` 根据 [`.env.example`](.env.example) 生成根目录 `.env`，保留已有值。修改后重新运行 `make up`。

| 需求 | 配置位置 | 默认行为 |
| --- | --- | --- |
| 行情、搜索、新闻 | 无需密钥 | Yahoo Finance |
| AI 对话与研究 | `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL` | 预设智谱 GLM，未填密钥时 AI 离线 |
| Alpha Vantage | `ALPHA_VANTAGE_API_KEY` 和下方开关 | 可选，补充财报、行情和新闻 |
| Treg | `TREG_TOKEN`，按需填写 `TREG_ORG` | 可选，为研究补充网页搜索 |
| 测试网账户 | 网页「设置 → 连接」 | 可选，填写主账户公开地址即可只读查询 |
| Web 端口 | `WEB_PORT` | 仅监听本机 `127.0.0.1:3000` |

**AI 模型**

使用预设模型时只填密钥即可。更换端点或模型时，请确认支持流式响应、工具调用和当前 GLM 请求参数。

```dotenv
LLM_API_KEY=
LLM_BASE_URL=https://open.bigmodel.cn/api/paas/v4
LLM_MODEL=glm-4.7-flash
```

**可选数据源**

在 `.env` 中取消所需行的注释并填入自己的凭据。开启 Alpha Vantage 行情后，支持的公开标的优先从该源读取，超时、限流或区间不足时回退到 Yahoo Finance。模型和第三方查询可能产生费用。

```dotenv
# Alpha Vantage 基础权限
ALPHA_VANTAGE_API_KEY=
ALPHA_VANTAGE_PRICES=1
ALPHA_VANTAGE_EARNINGS_ONLY=1

# 有相应订阅时，把上方 ALPHA_VANTAGE_EARNINGS_ONLY 改为 0，再开启分钟行情和新闻
# ALPHA_VANTAGE_PREMIUM=1

# Treg 网页搜索
TREG_TOKEN=
# TREG_ORG=
```

**钱包与密钥**

研究和回测无需钱包。测试网交易需要单独[授权 API Wallet](docs/modules/execution.md#浏览器钱包授权)并按操作审批。即时交易逐笔复核，条件单和策略获批后可按规则自动执行。

请勿提交 `.env`，也不要向网页或聊天发送私钥或助记词。自动生成的 `POSTGRES_PASSWORD` 用于数据库，`PINGAI_AGENT_KEY` 用于加密测试网代理密钥，两者都要随数据妥善备份。

## 功能

| 工作区 | 用途 |
| --- | --- |
| Overview | 按公司名或代码添加自选，切换图表周期，阅读标的新闻并查看来源 |
| AI Workspace | 用自然语言提问，查看流式回答、工具进度和引用 |
| Signals / Tracking | 创建定时研究和价格提醒，单独管理获批后可触发订单的一次性条件任务 |
| Experiments / Strategies | 用历史数据验证假设，比较回测、盈亏和回撤，管理策略与运行记录 |
| Trading Account | 查看余额、持仓和订单，复核测试网交易 |

启用 AI 后，可以在 [AI Workspace](http://localhost:3000/#ai) 试问「过去 90 天，BTC 的涨幅是否超过 ETH？」。在 Experiments 中查看结果和数据来源。

## 代码架构

浏览器通过 Next.js 同源代理访问 FastAPI。API 将任务写入 PostgreSQL，Worker 在后台执行提醒、实验和订单对账。pgvector 用于检索工作区记忆。

```text
pingai-trading-agent/
├── frontend/               Next.js · TypeScript
│   ├── app/                页面入口与同源 API 代理
│   ├── components/         工作台界面与交互
│   └── lib/                HTTP 客户端、类型与共享逻辑
├── backend/                Python · uv
│   ├── app/
│   │   ├── main.py         FastAPI 入口
│   │   ├── worker.py       后台任务入口
│   │   ├── api/            HTTP 路由
│   │   ├── conversation/   对话、工具调用与审批
│   │   ├── market/         行情与标的查询
│   │   ├── automation/     研究、提醒与策略调度
│   │   ├── experiments/    想法验证与历史回测
│   │   ├── execution/      测试网授权、风控与订单
│   │   └── knowledge/      记忆与语义检索
│   ├── migrations/         数据库迁移
│   └── tests/              后端测试
├── docker/                 应用镜像构建文件
├── docker-compose.yml      本地服务编排
├── scripts/                环境初始化与冒烟检查
└── docs/                   使用指南与设计说明
```

## 本地开发

需要在容器外开发时，单独安装应用依赖。准备 Node.js 24、npm、Python 3.13、uv、Docker、Make 和 curl。以下步骤适用于新克隆，开发数据库与 Compose 数据卷独立。

```sh
make install     # 后端 uv sync --locked，前端 npm ci
make db          # 启动 PostgreSQL 17 + pgvector，迁移并安装 E5
```

在仓库根目录打开三个终端，分别启动以下服务。若已使用 Compose，请先运行 `make down` 释放端口，数据卷会保留。

```sh
make api         # 终端 1 · http://127.0.0.1:8000/docs
make worker      # 终端 2 · 后台任务
make web         # 终端 3 · http://localhost:3000
```

停止开发 Web 后运行检查。

```sh
make check       # 静态检查、默认测试与前端构建
make smoke       # 冒烟测试
```

[使用指南](docs/guide.md) · [数据源与回退](docs/modules/sources/README.md#选源与回退) · [架构设计](docs/design/architecture.md) · [文档与分支历史](docs/README.md) · [变更记录](CHANGELOG.md)
