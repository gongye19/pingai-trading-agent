# Railway 生产手册

[三环境发布](../../AGENTS.md#三环境发布) · [访客验收](delivery-scope.md#公网访客与钱包) · [进度与性能](todo.md#公网访客与性能)

**仅访客研究 · 待验收，未部署。** `8af751f` 的[双环境验收](todo.md#工作区优化)仅覆盖本机。生产只开放独立访客工作区、研究、定时研究和纯提醒、想法验证与历史回测。任何以 `RAILWAY_` 开头的环境变量存在即执行此限制，变量值为空也适用。不得以项目名、部署环境名、功能开关或已有凭据扩大范围。本机无此标记时维持原流程。

生产不开放注册登录、交易账户及只读地址查询、钱包绑定与授权、带单 Tracking、策略发布或执行、订单和高级计划。公开研究行情与个人账户数据分开。按[访客验收](delivery-scope.md#公网访客与钱包)核对界面、API、Agent 和 Worker，缺少任何一层证据均不能据此发布。

## 从空项目到生产

仅在 3101 联调、3100 用户验收、用户明确确认生产发布后，由 00 执行。记录完整 SHA、当前和回退版本、迁移版本及配置项名。新建独立项目与生产环境，关闭跟随分支的自动部署。三个应用服务都锁定该验收 SHA，构建或合并改变提交须重新验收。按[单仓库说明](https://docs.railway.com/deployments/monorepo)分别设置服务根目录和从仓库根算起的配置路径，核对[文件配置优先级](https://docs.railway.com/config-as-code/reference)。

| 顺序与服务 | 来源与启动 | 访问与验证 |
| --- | --- | --- |
| 1. Postgres | 新建[官方 PostgreSQL 服务](https://docs.railway.com/databases/postgresql)，独立持久卷和空库。确认镜像包含 pgvector，迁移角色可创建 `vector` 扩展 | 仅私网。检查备份、扩展和迁移版本，不导入本机账号、会话、订单或密钥 |
| 2. api | 根目录 `/backend`，配置 [`/backend/railway.toml`](../../backend/railway.toml)，Railpack、Python 3.13、锁文件依赖。先迁移，再由 Uvicorn 监听 `$PORT` | 显式设 `PORT=8000`，单副本单进程起步。[并发与停止状态](../../backend/app/conversation/chat_turns.py)在进程内。检查 `/api/v1/status` 后另测访客初始化及数据库读写 |
| 3. worker | 同一提交、同一后端根目录，常驻运行 `python -m app.worker`。迁移完成后用 `/backend/railway.worker.toml` 启动，失败最多重试 10 次，不复用 API 的 HTTP 探针 | 无域名，关闭休眠，先一副本。核实[任务领取](../../backend/app/worker.py)、租约、完成回执和重启不重复执行。监测最后心跳和最老待办时长 |
| 4. web | 根目录 `/frontend`，配置 [`/frontend/railway.toml`](../../frontend/railway.toml)，Node.js 24、`npm run build`、`./node_modules/.bin/next start -H 0.0.0.0`，使用 `$PORT`，探针 `/health` 仅检查 Web 存活 | 仅为 Web [生成 HTTPS 域名](https://docs.railway.com/networking/public-networking)。配置站点来源并核对边缘请求头，放行前验证访客隔离 |

### 网络与变量

在各服务的运行环境中注入变量，不依赖本机 `.env`。存在任一 `RAILWAY_*` 变量、`PINGAI_PUBLIC_ORIGIN` 或 `PINGAI_SERVICE_TOKEN` 即按公网模式校验。必要配置不全时 API、Worker 拒绝启动，Web 拒绝业务请求，禁止降级。

存在任一 `RAILWAY_*` 变量时，后端强制为[匿名只读研究](../../backend/app/public_access.py)，关闭账户、钱包、交易、带单、策略发布和对应审批，没有恢复开关。`GET /api/v1/operations` 的 `researchOnly` 为 `true`。此时不需要也不读取 `PINGAI_AGENT_KEY`，下文钱包授权与交易验收仅适用于非 Railway 环境。

同一环境内只允许 Railway 边缘直连 Web，不串接其他公网代理。API、Worker 和数据库都不设公网域名或 TCP 代理。先确定 Web 的唯一 HTTPS 域名，再按下表配置。所有密钥仅供对应服务端进程使用，禁止放入 `NEXT_PUBLIC_*`、浏览器、模型输入、构建输出、错误信息和日志。限制[密封变量](https://docs.railway.com/variables)的构建与部署权限。

| 服务 | 必需或可选配置 |
| --- | --- |
| Web、API、Worker | 同配 `PINGAI_PUBLIC_ORIGIN`（小写 HTTPS 域名来源，不带端口、路径或末尾斜杠）和 `PINGAI_SERVICE_TOKEN`（随机 32–256 个可见 ASCII 字符，不含空格） |
| Web | 仅服务端读取 `API_BASE_URL=http://${{api.RAILWAY_PRIVATE_DOMAIN}}:8000`，目标主机须为 `<服务名>.railway.internal`。运行期验证[私网 DNS](https://docs.railway.com/networking/private-networking/how-it-works)和 API 的 `::` 监听可达，构建阶段不依赖私网 |
| API、Worker | 两端一致设置 `DATABASE_URL=${{Postgres.DATABASE_URL}}`（核实私网）、`GLM_PROFILE=standard`、`LLM_API_KEY` 和下表额度。可选 `LLM_MODEL`。公网模式一律禁用 [Alpha Vantage](../modules/sources/README.md#研究来源与交易依据)，不配置 `ALPHA_VANTAGE_API_KEY`，误配时也不得发起请求。公网禁用 Treg、X 私有付费凭证，不复制本机 Coding 套餐或签名文件 |
| 钱包与交易凭据 | 所有服务均不配置 `PINGAI_AGENT_KEY`、主账户密钥、API Wallet 私钥或本机签名文件。不要导入钱包、授权或交易数据。数据库、服务间认证及站主模型配置仍按上表提供 |

[Railway 请求头规范](https://docs.railway.com/networking/public-networking/specs-and-limits)列出 `X-Real-IP` 作为客户端来源。以下为 PingAI 的业务请求校验，需另测真实边缘对伪造头的处理。

1. 浏览器到 Web 的所有业务 API 请求都要带 `X-PingAI: workspace`。Web 精确匹配配置来源的 Host，写操作要求同源 Origin，读取若携带 Origin 也须同源。业务请求如带 `Sec-Fetch-Site`，只接受 `same-origin`。只接受一个合法 `X-Real-IP`，忽略 `X-Forwarded-For`，缺失、重复或歧义一律拒绝。丢弃用户传来的 `X-PingAI-Service` 和 `X-PingAI-Client-IP`。
2. Web 到私网 API 的每种方法都重新设置 `X-PingAI-Service: <PINGAI_SERVICE_TOKEN>`、`X-PingAI-Client-IP: <单一 IP>`、`Origin: <PINGAI_PUBLIC_ORIGIN>`、`X-PingAI: workspace`。保留路径、方法、查询白名单及 NDJSON 透传。API 独立核验服务、来源和用户。服务凭据不能代替用户身份。
3. [访客身份](../../backend/app/accounts.py)通过 `POST /api/v1/identity` 建立。公网 `pingai_user` Cookie 必须为 `Secure`、`HttpOnly`、`SameSite=Strict`，私有响应不共享缓存。核对 403 拒绝、409 工作区标识与会话不符、429 限额、503 配置缺失，错误时不得新建替代身份或放宽权限。

按 [Railway 健康检查](https://docs.railway.com/deployments/healthchecks)核对 `healthcheck.railway.app`，仅允许访问指定无副作用探针，不放宽业务校验。另验数据库、流式首段、Worker 积压和错误率。仅检查 `trading_enabled=false` 不足以证明账户接口、签名与后台执行均已关闭。[E5](../../backend/app/knowledge/embeddings.py)按[脚本](../../scripts/local-db.py)固定版本与校验值准备资源，缺失时单独核对文本检索，不上传 `.local`。

## 隔离、预算与交易边界

按 **UTC 自然日的模型上游请求次数**计量。API 与 Worker 共用持久账本，后台研究沿用创建任务时的来源。普通 IPv6 按 /64 归组。三个上限分别接受 1–8 位十进制数字，任一为 `0` 即关闭共享模型调用，历史仍可读。接口每分钟限流独立生效。

- 新提问通过停止和并发检查后才预扣首个请求。提前停止不预扣。后续模型调用逐次计数，已预扣后取消或上游失败不退还。
- 交易类请求不得创建可批准的交易卡。额度耗尽时仍可读本人研究历史，不能借审批、重试或旧会话恢复交易。

| 范围 | 默认值 |
| --- | --- |
| 单用户（含访客） | `PINGAI_USER_DAILY_REQUESTS=50` |
| 来源 IP | `PINGAI_IP_DAILY_REQUESTS=150` |
| 全站 | `PINGAI_SITE_DAILY_REQUESTS=500` |

- 并发争抢最后一次额度、切换访客、跨 UTC 日和后台重试均需验收。超限提示恢复时间，历史仍可读。`GLM_CONCURRENCY` 只控制并发，请求数不能保证费用上限。单独配置供应商预算与告警，[Railway 用量限制](https://docs.railway.com/pricing/cost-control)只管平台费用。
- 用两个独立浏览器会话验收。服务端从会话确认归属，IP 仅用于限额。交叉读写、停止、审批、迟到响应、缓存、记忆和 Worker 回执均不得串号。
- 用隔离替身验证直接访问、旧书签、聊天工具和既存后台任务均无法绕过限制。禁止返回账户快照、准备签名或送单。回退版本也须满足同一限制，否则保持关闭。

## 迁移与回退

以下为共用数据库的结构检查。涉及账户、订单和签名的历史迁移用例仅在本机隔离库以合成数据演练，生产保持相关入口与执行关闭。

1. 升级前停新写入、签名和任务领取，记录各服务 SHA，做[卷备份](https://docs.railway.com/volumes/backups)。先在隔离服务演练恢复，禁止 Worker 抢任务。核对行数、归属、约束和版本。
2. 仅 API 在 [Pre-deploy](https://docs.railway.com/deployments/pre-deploy-command) 执行 `python -m app.database`，使用已安装依赖的解释器。此阶段可访问私网，不挂载卷。[迁移器](../../backend/app/database.py)事务加锁，在[基线 001–003](../../backend/migrations/)后依次应用 `004_testnet_agents.sql`（每个绑定账户一条自助代理记录，换绑级联删除）和 `005_public.sql`（`public_usage` 保存限流与额度，`public_job_sources` 保存后台任务的来源标识）。旧任务缺公网来源时不执行。迁移失败不切流，不在云端运行 `make db`。
3. 在 `005` 后应用 `006_notifications.sql`。`work_events.notification` 为 NULL 的记录只作审计，新增通知查询和[首次启动](../modules/signals/README.md#关注与未读)索引。核对历史业务结果保留已读状态、纯审计清除未读标记、同一订单每个状态只取首条回执。关联提醒的未读标记合并至首条订单回执。仅模拟策略有保留交易时，每个策略按最近更新时间补一条已读摘要。复跑迁移器核对 `schema_versions` 和摘要无重复，不直接重放 SQL。
4. 含 `935b082` 时继续应用 `007_account_controls.sql`。核对旧绑定获得 `testnet_accounts.binding_id`，`testnet_controls` 持久化复核状态且地址与 nonce 组合唯一。复跑迁移器应保留绑定标识和回执。验证换绑再绑回原地址后旧复核不可用。
5. 含 `280315d` 时再应用 `008_advanced_orders.sql`，复用 007 的 `binding_id`。核对 `advanced_orders`、按工作区与到期时间查询的索引，以及 `trade_requests` 中 `advanced:` 触发标识按用户唯一。复跑迁移器后验证原有计划、绑定和子单关联未变。
6. **009 原问题**　在 008 后应用 `009_idea_question.sql`，为 `work_items` 增加可空的 `idea_question text`。旧行保持 NULL，不从标题、报告或聊天批量推断。新建想法后核对[本人原问题](../modules/backtesting.md#左侧入口与历史)、旧记录可读、跨工作区不可见。通过迁移器复跑，核对列、原值及 `schema_versions` 登记无重复。全部迁移通过后再同步升级 API、Worker 和 Web。
7. 运行后逐项核对实际部署 SHA、探针、浏览器隔离、额度和队列。失败先停流和 Worker，再按授权回退到上一个已验收的完整 SHA。若首次发布没有回退版本，保持关闭。结构兼容时保留 `005` 计数和 `006` 新列、索引及迁移登记。旧版不会给新增事件分类，记录回退时间和事件范围，再升级前核对期间的通知与未读状态。已登记的 `006` 不会再次回填。
8. 回退 009 时停写后切回兼容版本，保留 `idea_question`、已有内容和迁移登记。旧代码忽略新列，回退期间新记录可为空。再升级时核对新旧记录，不删列或直接重放 `ALTER TABLE`。
9. 回退 008 先关新入口并停止 Worker 领取计划。逐项核对待执行计划、在途子单及交易回执。保留计划表、唯一索引、触发记录与 007 的绑定标识。再升级前核对回退期间是否过期、撤权或已成交，防止遗留计划意外续跑。
10. 回退 007 时保留 `binding_id`、`testnet_controls`、约束与迁移登记。停用账户写入口，核对 `submitting` 和 `unknown`，到官方测试网核实后再恢复相关操作，不能删记录解除阻塞或重放签名。
11. 若结构不兼容或需完整还原，在隔离新库恢复升级前备份，核对新增数据、用量、取消与撤权，失效旧会话，禁止恢复已销毁的代理权限。
12. 对账已提交和未知状态订单，禁止重放审批或签名。旧 Worker 不领取未知任务。核对双访客隔离、无重复投递和生产禁用项后依次恢复 API、Worker、Web。由 00 在[待办](todo.md#公网访客与性能)记录实际结果与缺口。

## 本地数据库与以后迁移

1. 仅全新克隆用 `make db` 启动独立卷并应用[迁移](../../backend/migrations/)。已有[本机双环境](../../README.md#本机双环境)的工作树跳过此初始化和下方默认卷的备份示例。脚本仅限本机，不设置外部 DATABASE_URL。升级前停止写入，在受保护目录备份。按 [pg_dump 表名匹配规则](https://www.postgresql.org/docs/17/app-pgdump.html)用带双引号的通配符排除所有 schema 的 `browser_sessions` 数据，避免漏掉搜索路径之外的会话。恢复后须重新登录。未注册访客可能无法找回记录，迁移前先核实恢复路径。
2. 目标库需为空且具备 vector 扩展权限。确认迁移范围后才转移加密备份。以下恢复命令使用预先设置好的目标库连接参数，演练时只指定独立的临时库。不要对现有库执行清空或覆盖。恢复后在隔离目标库复跑迁移，核对工作区保留、旧登录会话为零。

```sh
umask 077
docker exec pingai-postgres17 pg_dump -U postgres -d pingai -Fc --no-owner --no-acl "--exclude-table-data=*.browser_sessions" > pingai.dump
pg_restore --exit-on-error --no-owner --no-acl -d "$PGDATABASE" pingai.dump
```
