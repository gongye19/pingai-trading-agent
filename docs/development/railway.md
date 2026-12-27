# Railway 部署准备

[启动说明](../../README.md) · [开发规范](../../AGENTS.md)

当前已提交部署配置，尚未创建云服务。现有 Web 代理仅允许本机主机名及回环 API，后端也限制回环来源。下表是部署目标，直接使用表中的私网地址还无法访问工作区。未来部署需要 Web、API、独立 worker 和支持 pgvector 的 PostgreSQL。配置文件路径从仓库根目录填写，详见 [Railway 单仓库部署](https://docs.railway.com/guides/monorepo)和[配置文件说明](https://docs.railway.com/reference/config-as-code)。

| 服务 | Root Directory | Config File | 环境变量 | 健康检查 |
| --- | --- | --- | --- | --- |
| api | `/backend` | [`/backend/railway.toml`](../../backend/railway.toml) | `PORT=8000` | `/api/v1/status` |
| web | `/frontend` | [`/frontend/railway.toml`](../../frontend/railway.toml) | `API_BASE_URL=http://api.railway.internal:8000` | `/` |

1. 两个服务均使用 Railpack。先部署 api，开启[私有网络](https://docs.railway.com/guides/private-networking)，核实实际域名与端口。若名称不同，调整 web 的服务端变量。只有 web 生成公开域名。
2. 选择已通过 CI 的提交。首次准备阶段关闭自动部署，避免推送直接改变在线演示。部署前核对环境和费用，禁止配置主网钱包或把敏感变量暴露给浏览器。
3. 在账户设置的工作区查看 API 状态，再核对 `/api/v1/status` 的 `network` 为 `testnet`、`trading_enabled` 为 `false`。页面 HTTP 200 仅代表前端可用。异常时回退到上一个验证过的部署并复查。
4. 当前研究代理只接受回环地址。迁移前需配置受信的 Web 域名、私网 API、服务间鉴权、HTTPS Secure Cookie 和登录限流。不能直接放开现有代理。上线前还需单独配置模型服务，勿上传本机环境文件。

## 003 升级与恢复

[003 迁移](../../backend/migrations/003_agent_runs.sql)新增等待审批的 `agent_runs`，并让 `work_items` 接受 `idea`。按下文停写、备份并运行迁移命令，核对 `schema_versions` 以及两个表的约束。测试库可用 `make db-test` 验证重复迁移、审批拒绝和重复决定。仅启动 API 不会自动执行迁移。

回退前停止新审批、签名和任务领取，先核对已提交或状态未知的订单。保留新增记录，必要时将升级前备份恢复至独立新库。旧版 Worker 无法识别想法验证任务，切换前应隔离新版任务，不能用旧快照重新执行已批准操作。

## 002 升级与恢复

升级前停止 API 和 worker，按下节做受保护备份。002 新增 work_items、work_events、testnet_accounts 和 trade_requests，不改写原工作区。先迁移再启动 API、worker 和 Web。回退前停止新任务及签名，对所有提交中或未知订单留存编号并先查交易所。可回退应用并保留新增表，必要时从升级前备份恢复至独立新库。禁止用旧快照重发已确认订单。密钥文件不进备份或代码仓库。

## 本地数据库与以后迁移

1. 仅全新克隆用 `make db` 启动独立卷并应用[迁移](../../backend/migrations/)。已有[本机双环境](../../README.md#本机双环境)的工作树跳过此初始化和下方默认卷的备份示例。脚本仅限本机，不设置外部 DATABASE_URL。升级前停止写入，在受保护目录备份。以下命令排除浏览器登录令牌，恢复后须重新登录。要保留的访客请先注册账号。
2. 目标库需为空且具备 vector 扩展权限。确认迁移范围后才转移加密备份。以下恢复命令使用预先设置好的目标库连接参数，演练时只指定独立的临时库。不要对现有库执行清空或覆盖。

```sh
umask 077
docker exec pingai-postgres17 pg_dump -U postgres -d pingai -Fc --no-owner --no-acl --exclude-table-data=browser_sessions > pingai.dump
pg_restore --exit-on-error --no-owner --no-acl -d "$PGDATABASE" pingai.dump
```

3. API 私有环境配置同一目标库的 `DATABASE_URL`，在 backend 目录运行 `uv run --locked python -m app.database`。构建时按[本地脚本](../../scripts/local-db.py)的固定版本和校验值准备 E5 文件，不要在云端运行本地 Docker 启动脚本。
4. 核对账号数、工作区内容、记忆和修订，验证登录、跨账号隔离、语义检索与交易关闭后才切换。迁移失败时保留原库并切回原版本。若已产生新写入，先停写并核对差异。迁移脚本按文件在事务内登记，已提交的结构变更通过升级前备份还原到新库回滚。
