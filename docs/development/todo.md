# 实现状态与开发待办

[文档首页](../README.md) · [交付目标](delivery-scope.md) · [任务验收摘要](../reference/brief.md) · [明确暂缓](../design/deferred.md) · [变更记录](../../CHANGELOG.md)

2026-12-27 核对。已在 Hyperliquid Testnet 完成[小额往返交易和前端对账](../modules/execution.md#测试网验收记录)。线上交付尚未验收。

| 模块 | 本机已验证 | 限制与后续 |
| --- | --- | --- |
| [交易账户](../modules/execution.md) | Testnet 公开报价、账户查询适配器、订单和撤单复核、签名、部分成交去重、超时对账 | 已实测挂单撤销、买入、只减仓卖出、前端回显。待补同一浏览器聊天确认全链路、重登核对和长时补查 |
| [Agent Tools](../modules/agent/tools.md) | GLM 主 Agent 可调用公开行情工具，并返回最多三个类型化意图，服务端按账号读取或创建待复核记录。支持实验、任务、提醒、策略与测试网交易 | 没有任意网页研究、自动执行授权或主网工具。默认只有 1 个 GLM 并发 |
| [后台任务](../modules/backtesting.md) | PostgreSQL 持久化、独立 worker、租约过期重领、旧结果拒收、退避重试和取消 | 本机需同时运行 worker。补分页、运行健康监控与长期留存治理 |
| [Signals](../modules/signals/README.md) | Yahoo、Hacker News 定时检索，价格和 UTC 开盘涨跌幅提醒，站内未读、历史报告和手动重跑 | X 仅验证模拟响应。尚无跨来源深度归纳和站外推送 |
| [Strategies](../modules/strategies/README.md) | 已有成交的日线实验可发布，持续跟踪并展示盈亏。可单独确认支持合约的 Testnet 订单 | 前向账本与测试网毛盈亏分开。补真实费用、资金费、公司行动及长时联调 |
| [账号与记忆](../modules/agent/memory.md) | 会话、确认记忆、修订撤回、关键词和本地向量检索 | 未注册访客丢失 Cookie 后无法恢复。Notebook、市场动态、悬浮助手仍[暂缓](../design/deferred.md) |

## 交付前

用任务书的四种输入复验澄清与数据能力，补齐 ETH 盘中历史检验。另行准备线上演示、脱敏原始开发记录与一页取舍说明。Railway 尚未部署。

## 验证入口

- [本机启动与试用](../../README.md)包含账号、记忆及两类历史实验的操作步骤。
- `make check` 运行后端检查与离线测试、前端类型检查、测试和构建。`make db-test` 单独验证本机数据库。`make smoke` 验证 API 在线与离线状态。
- 这些自动检查不调用收费模型、不连接钱包，也不能证明真实 Testnet 成交。交易、后台调度和上线验收另见[交付范围](delivery-scope.md)。
