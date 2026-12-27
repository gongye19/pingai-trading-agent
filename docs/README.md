# PingAI 投资策略工作空间

**[产品想法与讨论](design/ideas.md)** 用于整理新需求。**[实现状态与待办](development/todo.md)** 记录当前能力、验证范围与已知缺口。

AI Workspace 可直接查资料，或把想法验证和策略回测交给后台。普通提醒和定时检索需保存卡片。即时交易、附带订单的跟踪任务与策略发布需本人批准。后两者批准后可在条件满足时自动向 Testnet 提交订单。详见[请求流程](design/architecture.md#当前请求流程)。

[产品流程与架构](design/architecture.md) · [暂缓范围](design/deferred.md) · [决策与待确认项](design/decisions.md) · [任务摘要](reference/brief.md) · [Hyperliquid 速查](reference/README.md)

[本地启动](../README.md) · [周二交付范围](development/delivery-scope.md) · [开发待办](development/todo.md) · [开发规范](../AGENTS.md) · [变更记录](../CHANGELOG.md) · [Railway](development/railway.md)

[本机回测](modules/backtesting.md#本机实现)使用 DSL 和 Monty。文档中的工具、调度、审批与交易流程包含目标设计，已实现部分以状态表为准。

| 想了解什么 | 阅读入口 |
| --- | --- |
| 哪些外部服务已经使用，哪些仅作参考 | [外部服务与参考项目](reference/external-services.md) · [OpenBB 评估](reference/external-services.md#openbb) |
| 前端原型如何应用设计参考 | [Mobbin 与 Affect UI 调研](design/ui-references.md) |
| AI 如何管理记忆、调用工具和维护规则 | [选型对比](design/agent-selection.md) · [Agent 编排](modules/agent/README.md) · [Skills](modules/agent/skills/README.md) · [记忆](modules/agent/memory.md) · [工具](modules/agent/tools.md) |
| 怎样从零散笔记整理投资观点 | [知识、偏好与研究](modules/knowledge.md) |
| 使用哪些免费来源，怎样授权付费请求 | [数据源网关](modules/sources/README.md) |
| 怎样定时执行研究任务、产出信号 | [Signal 工作区](modules/signals/README.md) · [Signal DSL](modules/signals/dsl.md) |
| 如何在四列看板发布模拟盘、复核实盘草稿和跟踪盈亏 | [Strategy 工作区](modules/strategies/README.md) · [Strategy DSL](modules/strategies/dsl.md) |
| 如何澄清主观假设、留存沙箱结果和重跑 | [Experiments 与回测](modules/backtesting.md) |
| 如何从条件命中走到测试网成交 | [风控与执行](modules/execution.md) |
| AI 可以直接操作什么 | [操作权限与审计](modules/permissions.md) |
