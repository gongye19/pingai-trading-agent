# PingAI Trading Agent

用自己的话提出市场观点，先研究、验证或设置提醒。交易仅限 Hyperliquid Testnet，默认不下单，每笔操作都要本人审批。

[快速部署](#快速部署docker-compose) · [配置](#配置) · [使用指南](docs/guide.md) · [本地开发](#本地开发) · [文档索引](docs/README.md) · [开发规范](AGENTS.md)

**不要在聊天或网页中发送任何密钥、私钥或助记词。** 模型密钥只写在服务端的 `.env`。签名前核对 Testnet、主账户和代理地址，授权不等于批准订单。

## 能做什么

| 你想做什么 | 需要准备什么 |
| --- | --- |
| AI 研究、定时任务、价格提醒、想法验证、历史回测 | 在 `.env` 填写模型密钥。无需钱包 |
| 查看 Testnet 余额、持仓、委托和成交 | 在设置 → Connections 填写主账户公开地址，或连接浏览器钱包，均为只读 |
| 下单、撤单、条件单或策略自动交易 | 本人用浏览器钱包授权专用 Testnet API Wallet，每笔即时操作逐次审批 |

功能、权限边界和使用示例见[使用指南](docs/guide.md)。

## 快速部署（Docker Compose）

需要 Git 和 Docker（Docker Desktop、Colima 或 Docker Engine）以及 Compose v2，即 `docker compose` 插件或独立的 `docker-compose` v2。`make setup` 另需 Python 3。

```sh
git clone https://github.com/gongye19/pingai-trading-agent.git
cd pingai-trading-agent
make setup   # 由 .env.example 生成 .env，并生成数据库密码和钱包加密密钥
# 编辑 .env，填写 LLM_API_KEY。也可以先不填，AI 对话会显示离线
make up      # 构建并后台启动，首次需要下载镜像、依赖和本地向量模型
```

打开 <http://localhost:3000>。站点根路径是落地页，[Overview](http://localhost:3000/#overview) 和 [AI Workspace](http://localhost:3000/#ai) 直达工作区。

| 服务 | 作用 |
| --- | --- |
| `net` | 只负责对外端口 `127.0.0.1:${WEB_PORT}`，供 `web` 和 `api` 共用网络。工作区 API 只接受本机回环请求 |
| `web` | Next.js 页面和 API 代理，可单独重启 |
| `api` | FastAPI 后端，不单独暴露端口，可单独重启 |
| `worker` | 定时任务、提醒、想法验证和订单对账。停掉它会暂停这些后台工作 |
| `db` | PostgreSQL 17 和 pgvector，数据保存在卷 `pingai_pgdata` |
| `migrate` | 每次启动先应用 `backend/migrations`，完成后退出 |

常用命令：

```sh
make ps                # 查看状态
make logs              # 跟随日志
make down              # 停止，数据保留
git pull && make up    # 更新代码后重建并重启
docker compose exec -T db pg_dump -U postgres pingai > backup.sql   # 备份数据库
```

`docker compose down -v` 会删除数据库卷和全部记录，执行前先备份。

没有 `make` 时，复制 `.env.example` 为 `.env`，用 `openssl rand -hex 24` 填写 `POSTGRES_PASSWORD`，用 `openssl rand -base64 32` 填写 `PINGAI_AGENT_KEY`，再运行 `docker compose up -d --build`。

**部署在远程服务器上。** 工作区只接受 `localhost` 访问，在本机建立 SSH 隧道后打开同一地址：`ssh -L 3000:127.0.0.1:3000 <服务器>`。不要把端口直接开放到公网。面向公网的访客模式只支持 Railway，见 [Railway 生产手册](docs/development/railway.md)。

## 配置

所有配置都在仓库根目录的 `.env`，示例和说明见 [.env.example](.env.example)。修改后运行 `make up`，会重建配置有变化的容器。

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| `POSTGRES_PASSWORD` | 是 | 内置数据库密码，只含字母和数字。`make setup` 自动生成。创建数据卷后不要再改 |
| `WEB_PORT` | 否 | 站点端口，默认 `3000` |
| `LLM_API_KEY` | AI 功能需要 | [智谱 GLM](https://open.bigmodel.cn/) 通用 API 密钥 |
| `LLM_BASE_URL`、`LLM_MODEL` | 否 | 默认 `https://open.bigmodel.cn/api/paas/v4` 和 `glm-4.7-flash` |
| `GLM_CONCURRENCY` | 否 | 全站同时进行的模型请求数，1–8，默认 3 |
| `PINGAI_AGENT_KEY` | 交易授权需要 | 加密浏览器钱包授权生成的 Testnet API Wallet 密钥。`make setup` 自动生成，更换后需重新授权 |
| `ALPHA_VANTAGE_*` | 否 | 美股基本面、新闻和研究行情，见[选源与回退](docs/modules/sources/README.md#选源与回退) |
| `TREG_TOKEN`、`TREG_ORG` | 否 | 研究 Agent 的网页搜索，按次计费 |

不要在 `.env` 中加入 `PINGAI_PUBLIC_ORIGIN`、`PINGAI_SERVICE_TOKEN`、`SERVICE_TOKEN` 或 `PINGAI_WORKSPACE_MODE`。即使值为空，也会切换到 Railway 托管模式，本机部署会拒绝启动。

## 本地开发

需要 [uv](https://docs.astral.sh/uv/)（自动安装 Python 3.13 和后端依赖）、Node.js 24 和 Docker。后端依赖由 `backend/pyproject.toml` 与 `backend/uv.lock` 锁定，前端依赖由 `frontend/package-lock.json` 锁定。

```sh
make install   # uv sync --locked 与 npm ci
make db        # 启动开发数据库 127.0.0.1:55437，应用迁移并下载本地向量模型
```

在三个终端分别运行 `make api`、`make web`、`make worker`，打开 <http://localhost:3000>。[状态接口](http://127.0.0.1:8000/api/v1/status)应返回 testnet 且 `trading_enabled` 为 false，[OpenAPI](http://127.0.0.1:8000/docs) 列出接口契约。`make api` 和 `make worker` 读取根目录 `.env`，已有的 `backend/.env` 继续有效。后端不在 `127.0.0.1:8000` 时，将 `frontend/.env.example` 复制为 `frontend/.env.local` 并修改 `API_BASE_URL`。

团队已配置 3100、3101 的工作树按[本机双环境](docs/development/local-environments.md)操作，不要运行 `make db`。

## 检查

```sh
make check     # Ruff、pytest、前端类型检查与单测、生产构建
make db-test   # 仅在已确认的本地测试库运行
make smoke     # 用临时端口启动生产构建并自检
```

在独立工作树中运行检查，避免与正在运行的前端共用构建产物。[GitHub Actions](.github/workflows/checks.yml) 在推送和 PR 时执行安装、检查、构建和冒烟，启用数据库的测试需另跑。

## 目录结构

| 目录 | 内容 |
| --- | --- |
| `backend/` | FastAPI、Agent、Worker、迁移和测试，用 uv 管理 |
| `frontend/` | Next.js 页面、交互和 HTTP 客户端 |
| `docker/` | API、Worker 共用的后端镜像和前端镜像 |
| `scripts/` | `.env` 初始化、开发数据库、冒烟测试和 Railway 发布 |
| `docs/` | 产品范围、架构、模块说明和开发手册，入口见[文档索引](docs/README.md) |
| `experiments/` | 隔离的选型验证，不进入应用依赖或镜像 |

## 参与开发

按[协作规范](AGENTS.md#从需求到合并)拆分需求，先关联 Issue 或[本地草稿](docs/development/todo.md#本地任务与证据)。单项验证后提交，按提交号复验。合入 main、推送和部署分别确认。当前集成状态见[开发待办](docs/development/todo.md#当前集成)，代码入口见[代码导航](docs/design/architecture.md#代码导航)，改动记录见 [CHANGELOG](CHANGELOG.md)。
