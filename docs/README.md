# PingAI 投资策略工作空间

**[产品范围与交付验收](development/delivery-scope.md)** 说明 PingAI 让用户完成哪些事情、哪些行为需要授权，以及本轮不做什么。先看这里，再查对应实现。

| 要回答的问题 | 查阅位置 |
| --- | --- |
| 如何核对本机与主分支版本 | [当前集成](development/todo.md#当前集成) · [任务与提交对照](development/todo.md#本地任务与证据) |
| 从页面定位到后端、测试和迁移 | [代码导航](design/architecture.md#代码导航) · [常用调用路径](design/architecture.md#常用调用路径) |
| 谁负责拆分、实现、验收与合并 | [01 产品](development/roles/product.md) · [02 核心](development/roles/core.md) · [03 前端](development/roles/frontend.md) · [04 测试](development/roles/qa.md) · [00 集成](development/roles/integration.md) |
| 如何查看各角色的提交历史 | [01 产品](https://github.com/gongye19/pingai-trading-agent/commits/team/product/) · [02 核心](https://github.com/gongye19/pingai-trading-agent/commits/team/core/) · [03 前端](https://github.com/gongye19/pingai-trading-agent/commits/team/frontend/) · [04 测试](https://github.com/gongye19/pingai-trading-agent/commits/team/qa/) · [00 集成](https://github.com/gongye19/pingai-trading-agent/commits/main/) |
| 任务书要求什么，哪些还没验完 | [任务摘要](reference/brief.md) · [当前实现与验收缺口](development/todo.md) |
| 新想法是否已确定，为什么暂缓 | [新想法与讨论](design/ideas.md) · [决策记录](design/decisions.md) · [用户明确暂缓](design/deferred.md) |
| 一条消息如何变成研究、任务或订单 | [请求流程](design/architecture.md#当前请求流程) · [当前授权方式](modules/permissions.md#当前授权方式) |

[快速部署](../README.zh-CN.md#快速部署docker-compose) · [使用指南](guide.md) · [本机双环境](development/local-environments.md) · [开发规范](../AGENTS.md) · [变更记录](../CHANGELOG.md) · [数据库维护](development/database.md) · [Hyperliquid 速查](reference/README.md)

[本机回测](modules/backtesting.md#本机实现)使用 DSL 和 Monty。文档中的工具、调度、审批与交易流程包含目标设计，已实现部分以状态表为准。

| 想了解什么 | 阅读入口 |
| --- | --- |
| 哪些外部服务已经使用，哪些仅作参考 | [外部服务与参考项目](reference/external-services.md) · [OpenBB 评估](reference/external-services.md#openbb) |
| 浅色工作台如何交互和验收 | [Contra 参考、组件与状态](design/ui-references.md) |
| AI 如何管理记忆、调用工具和维护规则 | [选型对比](design/agent-selection.md) · [Agent 编排](modules/agent/README.md) · [Skills](modules/agent/skills/README.md) · [记忆](modules/agent/memory.md) · [工具](modules/agent/tools.md) |
| 怎样从零散笔记整理投资观点 | [知识、偏好与研究](modules/knowledge.md) |
| 使用哪些免费来源，怎样授权付费请求 | [数据源网关](modules/sources/README.md) |
| 在哪里查看定时研究、纯提醒和一次性条件交易 | [Signals 与 Tracking](modules/signals/README.md) · [Signal DSL](modules/signals/dsl.md) |
| 如何复核策略实验、区分 Testnet 与仅模拟、跟踪运行结果 | [Strategy 工作区](modules/strategies/README.md) · [Strategy DSL](modules/strategies/dsl.md) |
| 如何澄清主观假设、留存沙箱结果和重跑 | [Experiments 与回测](modules/backtesting.md) |
| 如何从条件命中走到测试网成交 | [风控与执行](modules/execution.md) |
| AI 可以直接操作什么 | [操作权限与审计](modules/permissions.md) |
