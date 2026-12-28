# 本地数据库维护

Docker Compose 用户先看[备份步骤](../guide.md#部署与维护)。源码开发的独立数据库使用本文末尾的命令。两套环境使用不同的卷，操作前请核实目标库。

## 迁移与回退

1. 升级前暂停写入、签名和任务领取，记录当前提交，备份数据库与对应的 `.env`。先在隔离库演练恢复，关闭 Worker，核对行数、归属、约束和版本。账户、订单与签名用合成数据验证。
2. Compose 通过 `make up` 启动一次性迁移服务。源码开发使用 `make db` 初始化独立开发库。[迁移器](../../backend/app/database.py)在事务中加锁，依次执行[版本脚本](../../backend/migrations/)。在 001–003 基础上，004 为每个绑定账户保存一条专用代理记录，换绑级联删除。005 增加用量与任务来源表。确认迁移成功后再恢复业务。
3. 在 `005` 后应用 `006_notifications.sql`。`work_events.notification` 为 NULL 的记录只作审计，新增通知查询和[首次启动](../modules/signals/README.md#关注与未读)索引。核对历史业务结果保留已读状态、纯审计清除未读标记、同一订单每个状态只取首条回执。关联提醒的未读标记合并至首条订单回执。仅模拟策略有保留交易时，每个策略按最近更新时间补一条已读摘要。复跑迁移器核对 `schema_versions` 和摘要无重复，不直接重放 SQL。
4. 含 `935b082` 时继续应用 `007_account_controls.sql`。核对旧绑定获得 `testnet_accounts.binding_id`，`testnet_controls` 持久化复核状态且地址与 nonce 组合唯一。复跑迁移器应保留绑定标识和回执。验证换绑再绑回原地址后旧复核不可用。
5. 含 `280315d` 时再应用 `008_advanced_orders.sql`，复用 007 的 `binding_id`。核对 `advanced_orders`、按工作区与到期时间查询的索引，以及 `trade_requests` 中 `advanced:` 触发标识按用户唯一。复跑迁移器后验证原有计划、绑定和子单关联未变。
6. **009 原问题**　在 008 后应用 `009_idea_question.sql`，为 `work_items` 增加可空的 `idea_question text`。旧行保持 NULL，不从标题、报告或聊天批量推断。新建想法后核对[本人原问题](../modules/backtesting.md#左侧入口与历史)、旧记录可读、跨工作区不可见。通过迁移器复跑，核对列、原值及 `schema_versions` 登记无重复。全部迁移通过后再同步升级 API、Worker 和 Web。
7. 升级后核对服务健康状态、访客隔离和任务队列。失败时先停止写入与 Worker，再切回已验证的版本。结构兼容时保留 `005` 计数和 `006` 新列、索引及迁移登记。旧版不会给新增事件分类，记录回退时间和事件范围，再升级前核对期间的通知与未读状态。已登记的 `006` 不会再次回填。
8. 回退 009 时停写后切回兼容版本，保留 `idea_question`、已有内容和迁移登记。旧代码忽略新列，回退期间新记录可为空。再升级时核对新旧记录，不删列或直接重放 `ALTER TABLE`。
9. 回退 008 先关新入口并停止 Worker 领取计划。逐项核对待执行计划、在途子单及交易回执。保留计划表、唯一索引、触发记录与 007 的绑定标识。再升级前核对回退期间是否过期、撤权或已成交，防止遗留计划意外续跑。
10. 回退 007 时保留 `binding_id`、`testnet_controls`、约束与迁移登记。停用账户写入口，核对 `submitting` 和 `unknown`，到官方测试网核实后再恢复相关操作，不能删记录解除阻塞或重放签名。
11. 若结构不兼容或需完整还原，在隔离新库恢复升级前备份，核对新增数据、用量、取消与撤权，失效旧会话，禁止恢复已销毁的代理权限。
12. 对账已提交和未知状态订单，禁止重放审批或签名。旧 Worker 不领取未知任务。检查访客隔离和重复投递，确认无误后恢复服务。

## 本地数据库与以后迁移

1. 仅源码开发的新克隆用 `make db` 启动独立卷并应用[迁移](../../backend/migrations/)。已有[本机双环境](local-environments.md)的工作树跳过此初始化和下方默认卷的备份示例。脚本仅限本机，不设置外部 DATABASE_URL。升级前停止写入，在受保护目录备份。按 [pg_dump 表名匹配规则](https://www.postgresql.org/docs/17/app-pgdump.html)用带双引号的通配符排除所有 schema 的 `browser_sessions` 数据，避免漏掉搜索路径之外的会话。恢复后须重新登录。未注册访客可能无法找回记录，迁移前先核实恢复路径。
2. 目标库需为空且具备 vector 扩展权限。确认迁移范围后才转移加密备份。以下恢复命令使用预先设置好的目标库连接参数，演练时只指定独立的临时库。不要对现有库执行清空或覆盖。恢复后在隔离目标库复跑迁移，核对工作区保留、旧登录会话为零。

```sh
umask 077
docker exec pingai-postgres17 pg_dump -U postgres -d pingai -Fc --no-owner --no-acl "--exclude-table-data=*.browser_sessions" > "$HOME/pingai.dump"
pg_restore --exit-on-error --no-owner --no-acl -d "${PGDATABASE:?指定空的恢复目标库}" "$HOME/pingai.dump"
```
