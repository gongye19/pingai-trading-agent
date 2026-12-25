# PingAI 投资策略工作空间

记录想法，独立跟踪信号，再把选定的判断转为可回测、可审批、可追溯的策略。

[架构总览](design/architecture.md) · [决策与待确认项](design/decisions.md) · [任务摘要](reference/brief.md) · [Hyperliquid 速查](reference/README.md)

[本地启动](../README.md) · [开发规范](../AGENTS.md) · [变更记录](../CHANGELOG.md) · [Railway](development/railway.md)

**当前可运行本地交互原型，后端仅提供状态检查。** 业务模块文档描述目标能力。 示例均不含交易授权。执行范围仅限 Hyperliquid 测试网，模拟结果单独标识。

| 想了解什么 | 阅读入口 |
| --- | --- |
| 前端原型如何应用设计参考 | [Mobbin 与 Affect UI 调研](design/ui-references.md) |
| AI 如何管理记忆、调用工具和维护规则 | [选型对比](design/agent-selection.md) · [Agent 编排](modules/agent/README.md) · [Skills](modules/agent/skills/README.md) · [记忆](modules/agent/memory.md) · [工具](modules/agent/tools.md) |
| 怎样从零散笔记整理投资观点 | [知识、偏好与研究](modules/knowledge.md) |
| 使用哪些免费来源，怎样授权付费请求 | [数据源网关](modules/sources/README.md) |
| 怎样独立跟踪和组合信号 | [Signal 工作区](modules/signals/README.md) · [Signal DSL](modules/signals/dsl.md) |
| 怎样修改策略、跟踪实时盈亏曲线 | [Strategy 工作区](modules/strategies/README.md) · [Strategy DSL](modules/strategies/dsl.md) |
| 怎样验证过去 30 天的表现 | [回测与复盘](modules/backtesting.md) |
| 如何从条件命中走到测试网成交 | [风控与执行](modules/execution.md) |
| AI 可以直接操作什么 | [操作权限与审计](modules/permissions.md) |
