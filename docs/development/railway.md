# Railway 小规模邀请试用

[本机启动](../../README.md) · [产品验收](delivery-scope.md#共用检查与交付) · [实测记录位置](todo.md#邀请试用与性能)

**设计基线 `38ded0f`，未部署、未开放。** 目标是让试用者凭邀请进入自己的工作区，用站方提供的模型做研究、提醒、回测和本地模拟。无需自备模型密钥或钱包。第一批关闭交易签名，另行授权的 Testnet 验收独立进行。以下为拟实施方案，Railway 官方文档核对日期为 2026-12-27。

## 首次体验与邀请

1. 站主限定首批名额，逐人发放一次性、可过期、可撤销的邀请码。试用者用邀请码、用户名和密码一次完成注册并登录。已兑换的用户直接登录。说明哪些输入和工具结果会发给模型、额度和数据保留期。无需先配置模型、连接账户或阅读部署说明。
2. 首次登录直接进入 AI Workspace。点[推荐问题](delivery-scope.md#推荐问题与首次体验)只填入可编辑草稿，发送后才调用模型。结果回到原会话，可从卡片看详情。再次登录恢复本人工作区。
3. 邀请只存摘要，后端在同一事务内校验有效期、名额和使用状态，创建账号并核销。重复或并发兑换只能成功一次。禁用试用账号后使会话失效，停止领取其新任务，保留用量和审计记录。邀请码不放在 URL、分析事件或日志中。

**现状缺口。** [账号服务](../../backend/app/accounts.py)的 `POST /identity` 会自动创建访客。试用环境须先关闭此行为和无邀请注册，未登录只允许访问登录、兑换与必要的健康检查。未获准时禁止模型、行情、工具、队列及业务数据访问，服务不可用时禁止降级成可用的访客工作区。本机访客流程保持独立。

## 从空项目到首批邀请

先补齐代码缺口、确认试用人数、到期日、费用上限和数据清理时间，再单独取得部署授权。新建独立 Railway 项目和试用环境，先建空服务，关闭自动部署，再关联同一已核准提交。按[单仓库说明](https://docs.railway.com/deployments/monorepo)分别设置根目录与从仓库根算起的配置路径。[文件配置优先于面板](https://docs.railway.com/config-as-code/reference)，部署前逐项核对实际生效值。

| 顺序与服务 | 来源与启动 | 访问与验证 |
| --- | --- | --- |
| 1. Postgres | 新建[官方 PostgreSQL 服务](https://docs.railway.com/databases/postgresql)，独立持久卷和空库。确认镜像包含 pgvector，迁移角色可创建 `vector` 扩展 | 仅私网。检查备份、扩展和迁移版本，不导入本机账号、会话、订单或密钥 |
| 2. api | 根目录 `/backend`，配置 [`/backend/railway.toml`](../../backend/railway.toml)，Railpack、Python 3.13、锁文件依赖。先迁移，再由 Uvicorn 监听 `$PORT` | 显式设 `PORT=8000`，单副本单进程起步。[并发与停止状态](../../backend/app/conversation/chat_turns.py)在进程内。检查 `/api/v1/status` 后另测登录及数据库读写 |
| 3. worker | 同一提交、同一后端根目录，常驻运行 `python -m app.worker`。待补 Worker 专用配置路径，不能复用 API 的 TOML，否则会启动 Uvicorn 并等待 HTTP 探针 | 无域名，关闭休眠，先一副本。核实[任务领取](../../backend/app/worker.py)、租约、完成回执和重启不重复执行。监测最后心跳和最老待办时长 |
| 4. web | 根目录 `/frontend`，配置 [`/frontend/railway.toml`](../../frontend/railway.toml)，Node.js 24、`npm run build`、`npm start`，监听 `0.0.0.0:$PORT` | 先验证访问控制，再仅为 Web [生成 HTTPS 域名](https://docs.railway.com/networking/public-networking)。用未受邀浏览器验证拒绝后再发邀请 |

### 网络与变量

- 三个应用服务和数据库在同一环境。API 与 Worker 使用 `DATABASE_URL=${{Postgres.DATABASE_URL}}`，核实解析到私网。Web 仅在服务端配置 `API_BASE_URL=http://${{api.RAILWAY_PRIVATE_DOMAIN}}:8000` 和独立的服务鉴权凭据，API 配置对应的校验凭据。API、Worker 和数据库不设公网域名或 TCP 代理。[私网 DNS](https://docs.railway.com/networking/private-networking/how-it-works)在运行期可用。新环境支持双栈，旧环境可能仅 IPv6。现 API 绑定 `::`，须从 Web 实测解析和连接，监听地址与地址族匹配后才放行。
- [Web 代理](../../frontend/app/api/v1/%5B...path%5D/route.ts)限制本机 Host 和回环目标，[API](../../backend/app/main.py)拒绝非回环来源。只改变量会返回 403。试用配置须精确允许站点 Host、HTTPS Origin 和固定私网目标，保留路径、方法、查询白名单及 NDJSON 透传。Web 验证浏览器来源，覆盖客户端传来的服务凭据，API 校验服务身份并独立验证用户。不能凭 `X-PingAI`、私网来源或工作区头授权。Cookie 设 Secure、HttpOnly、SameSite，私有响应禁止共享缓存。
- [Railway 健康检查](https://docs.railway.com/deployments/healthchecks)需允许 `healthcheck.railway.app` 访问指定无副作用探针。当前 Web 探测 `/`，[首页状态请求](../../frontend/lib/api/status.ts)只检查 API 进程。HTTP 200 或 `trading_enabled=false` 均不能证明工作区可用、Worker 正常或每个账号都不能签名。另设持续告警，核对流式首段、数据库、队列积压和错误率。
- 仅 API 和 Worker 分别注入站主的标准 API 配置 `GLM_PROFILE=standard`、`LLM_MODEL` 和密封的 `LLM_API_KEY`。[对话](../../backend/app/conversation/agent.py)和[后台想法验证](../../backend/app/experiments/ideas.py)都要读取它。Web、浏览器、公共变量、用户设置和日志均不得拿到密钥。[密封变量](https://docs.railway.com/variables)仍可被构建和部署读取，限制构建来源和部署权限，轮换后重启两项服务。检查浏览器请求、静态资源、错误页和日志均无密钥。禁用本机 Coding 套餐、共享环境文件、X 令牌和未批准的计费工具。
- [E5](../../backend/app/knowledge/embeddings.py)依赖本地模型文件。按[本机脚本](../../scripts/local-db.py)固定版本与校验值，在构建阶段准备资源或明确验收仅文本检索。不要上传整个 `.local`。

## 隔离、预算与交易边界

| 上线前必须补齐 | 验收条件 |
| --- | --- |
| 身份与数据隔离 | 服务端从有效会话取 owner，工作区头只做一致性检查。双浏览器 A/B 及同浏览器换号，交叉读取、修改、停止和审批均拒绝。核对聊天流、缓存、记忆、通知、任务、回执和 Worker 写回均归本人，迟到响应不得串号 |
| 限流与预算 | 兑换和登录按来源、账号限速，聊天与工具按账号限频、限并发，另设全站上限。站主上线前明确每人每日和全站每日费用上限、重置时区及告警线，缺配置时关闭付费路径。API 与 Worker 共用持久额度账本，按请求或任务执行 ID 原子预留、按实际用量结算，重复回执去重。后台任务每次运行重新校验。超额时拒绝新增付费调用、提示恢复时间，历史仍可读。验证两人并发争抢最后额度、取消和失败后的结算 |
| 共享模型风险 | 当前 `GLM_CONCURRENCY` 和单轮工具次数只限制局部并发及调用量。另设供应商费用上限与紧急停用开关。[Railway 用量限制](https://docs.railway.com/pricing/cost-control)管平台费用，计算硬上限会停服务，不能替代模型预算。告警和审计不记录原始问题、令牌或签名材料 |
| 普通邀请 | 只开放研究、提醒、实验和仅模拟。缺权限时在服务端拒绝交易命令、审批恢复和 Worker 送单。实例后续也不得自动升级。公开地址最多只读，不证明地址所有权 |
| 可选 Testnet | 另行批准后才允许指定账号参与。禁止加载站主或全站通用签名密钥。现有[本机签名文件](../../backend/app/execution/testnet.py)不迁移。云端需先实现按 owner、网络、已验证主账户隔离的密钥托管、撤权和审计。模型与前端不接触私钥。启动、恢复和提交时重新核验代理归属、审批版本、金额、期限与风控。B 填 A 的地址或引用 A 的审批、任务、订单均不得调用 A 的签名器，换绑、撤权和旧请求重放同样拒绝 |

## 迁移与回退

1. 建库后只由 API 的 [Pre-deploy](https://docs.railway.com/deployments/pre-deploy-command) 执行一次 `python -m app.database`，确认使用已安装依赖的 Python。该阶段可访问私网，在独立容器运行，不挂载卷。[迁移器](../../backend/app/database.py)在事务内加锁、按文件登记版本。当前 [001–003](../../backend/migrations/) 覆盖账号与记忆、任务与订单、审批与想法。邀请、额度等新增结构必须随实现交付迁移。重复执行核对 `schema_versions` 不重复写入。API 启动不会自动迁移，禁止用 `make db` 初始化云端。
2. 升级前关闭新写入、签名和任务领取，保存当前部署版本和配置清单，做[卷备份](https://docs.railway.com/volumes/backups)。先在同项目同环境恢复到独立服务演练，隔离 Worker，核对行数、归属、约束和版本。迁移失败不切流，确认旧库与旧版兼容后才能恢复服务。
3. 回退时先停新版本及 Worker。结构兼容才回退应用并保留数据，否则恢复升级前备份到新库，核对切换后的新增数据、用量和撤权记录，失效旧会话。先对账已提交或状态未知的订单，禁止重放审批。旧 Worker 不得领取不认识的任务。验证双账号、无重复投递及签名关闭后依次恢复 API、Worker、Web。

**开放决定由 00 记录。** 邀请和隔离、服务鉴权、额度控制、Worker 独立部署、备份恢复及[首次体验与性能](todo.md#邀请试用与性能)缺证据时不发邀请。仅模拟试用通过也不构成 Testnet 授权。

## 本地数据库与以后迁移

1. 仅全新克隆用 `make db` 启动独立卷并应用[迁移](../../backend/migrations/)。已有[本机双环境](../../README.md#本机双环境)的工作树跳过此初始化和下方默认卷的备份示例。脚本仅限本机，不设置外部 DATABASE_URL。升级前停止写入，在受保护目录备份。以下命令排除浏览器登录令牌，恢复后须重新登录。要保留的访客请先注册账号。
2. 目标库需为空且具备 vector 扩展权限。确认迁移范围后才转移加密备份。以下恢复命令使用预先设置好的目标库连接参数，演练时只指定独立的临时库。不要对现有库执行清空或覆盖。

```sh
umask 077
docker exec pingai-postgres17 pg_dump -U postgres -d pingai -Fc --no-owner --no-acl --exclude-table-data=browser_sessions > pingai.dump
pg_restore --exit-on-error --no-owner --no-acl -d "$PGDATABASE" pingai.dump
```
