# Agent 架构选型

[架构总览](architecture.md) · [Agent 工作流](../modules/agent/README.md) · [离线实验](../../experiments/agent-selection/README.md)

2026-12-25 · 第 08 轮比较，第 10 轮确认首版采用 Pydantic AI。按现有 Python 后端、多用户在线 Demo、独立 Signal 与交易策略的需求评估。文中的 dsh 指 DeepSeek Harness，Pi 分开考察核心库与编程助手。

2026-12-26 · 针对定时研究、沙箱实验与双栏发布进行了[场景复核](../modules/agent/README.md)。保留当前选型，增加任务恢复和隔离执行要求。实际效果仍待验证。

## 首版选择

首版采用 **Pydantic AI + Python 应用服务 + PostgreSQL + 独立 Worker**。模型生成可验证的提案，用户批准的是具体业务差异。对话审批状态保存在 `agent_runs`，用户决定后恢复原运行，由业务服务执行获批请求，模型根据回执继续回答。Agent 内部编排先用 Pydantic AI 与 Python，复杂分支可用同生态的 pydantic-graph。独立的图编排与编程运行时按需评估。

第 07 轮的 LangGraph + Codex Python SDK 方案可行。它同时引入图检查点、Codex 会话和业务版本。对于「仅修改 ETH 的信号窗口」这类请求，真正需要恢复的是变更内容、依赖和授权。完整编程运行时提供的文件编辑、命令执行与工作目录在这个路径上没有必要，还要隔离其权限。

## 同一组业务问题

| 场景 | 采用的边界 | 验证方式 |
| --- | --- | --- |
| 只记观点，或只改个人提醒 | 不生成策略变更，按对象授权 | 比较允许写入字段与实际差异 |
| ETH 与 BTC 共用一个信号，只改 ETH | 修改本地引用，固定基础版本和时间语义 | 拒绝合法但越界的 BTC 参数 |
| 等待期间改版、撤权或重复确认 | 复核权限与版本，事务内消费一次性批准和幂等键 | [三套框架的恢复实验](../../experiments/agent-selection/README.md) |
| 付费研究慢，用户同时要求暂停 | 研究保存 job_id，暂停走短命令，互不阻塞 | 旧结果只能作对照，不能替代新提案 |
| 模型不可用或信号缺失 | 确定性 Worker 按已批准规则运行，失效的必要信号阻止新开仓 | 检验停止、保护性退出、对账和恢复 |

## 应用层与工作流候选

按结构化提案、审批恢复、接入现有 Python 服务和额外运维负担比较。以下判断是项目取舍，只有标明实验的三套框架做了本地恢复测试。

| 候选 | 可以直接利用 | 在 PingAI 的取舍 |
| --- | --- | --- |
| [Pydantic AI](https://ai.pydantic.dev/output/) | 类型化输出、[依赖注入](https://ai.pydantic.dev/dependencies/)、[延迟调用](https://ai.pydantic.dev/deferred-tools/)、[离线模型替身](https://ai.pydantic.dev/testing/) | **首选**。与现有 Python DSL 和工具参数共用类型。业务审批可脱离模型会话。长流程调度仍需宿主处理 |
| [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/human_in_the_loop/) | 函数工具、交接、审批中断、RunState 与[会话](https://openai.github.io/openai-agents-python/sessions/) | **最接近的备选**。若以 OpenAI 托管能力或 Agent 协作为主可优先考虑。需区分会话、运行状态和业务事实 |
| [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) / [LangChain](https://docs.langchain.com/oss/python/langchain/human-in-the-loop) | 图节点、检查点、人工中断、工具中间件 | 长研究流程的优先编排选项。只有异步任务加一次确认时，保存业务提案即可。引入图后仍需逐个处理副作用重放 |
| 直接模型 API + Pydantic | 只需模型客户端、输出类型和命令处理 | 单次分类最简单。多轮取证、工具上下文、重试和测试替身由自己维护，适合做对照基线 |
| [Google ADK](https://google.github.io/adk-docs/agents/workflow-agents/) / [Vercel AI SDK](https://ai-sdk.dev/docs/agents/overview) | 前者适合组合多个专职 Agent，后者便于在 TypeScript 管理工具与流式交互 | 若拆分多 Agent 或迁移 TS 后端再评估。当前保持一套 Python 业务权限与类型 |
| [Temporal](https://docs.temporal.io/develop/python) | 持久工作流、活动和超时 | 适合跨服务、多日、需补偿和可靠重试的任务。额外服务成本需有真实需求支撑 |

## 通用 Agent 与编程运行时

| 候选 | 真实集成方式 | 最合适的位置及代价 |
| --- | --- | --- |
| [Codex SDK](https://developers.openai.com/codex/sdk/) / [CLI](https://developers.openai.com/codex/noninteractive/) | Python SDK 控制本地 app-server，CLI 支持非交互结构化输出 | 开发、隔离的研究脚本、测试生成。要管理子进程、配置、文件和凭据。与 OpenAI Agents SDK 属于不同产品 |
| [Claude Code / Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview) | Python 和 TS 可使用编程工具循环、[权限规则与钩子](https://code.claude.com/docs/en/agent-sdk/permissions) | 适合需要文件、命令和多步研究的隔离任务。工具许可无法表达账户风险与策略版本审批 |
| [OpenCode](https://opencode.ai/docs/build/sdk/) | 可嵌入 JS 宿主，也可经客户端访问服务，提供[工具权限](https://opencode.ai/docs/permissions/) | 适合多模型开发实验和轨迹回放。引入到 Python 在线路径要维护宿主或服务边界 |
| [DeepSeek Harness / dsh](https://github.com/deepseek-ai/deepseek-harness) | 插件化运行时，[Python SDK](https://github.com/deepseek-ai/deepseek-harness/blob/master/python/sdk/README.md) 通过 stdio 控制子进程 | 若产品本身要承载插件和工作区，值得评估。当前需额外治理插件、会话目录与运行时 |
| [Pi Agent Core](https://github.com/earendil-works/pi/tree/main/packages/agent) / [Pi 编程助手](https://github.com/earendil-works/pi) | 核心库可只装配自选工具，支持状态与事件流。完整助手另有 SDK 和 RPC | **若改为 TypeScript 后端，优先试核心库**。保留 Python 时需跨运行时调用，进程和租户隔离仍由宿主管理 |
| [Hermes Agent](https://github.com/NousResearch/hermes-agent) | [跨会话记忆](https://hermes-agent.nousresearch.com/docs/user-guide/features/memory/)、技能、定时任务、消息入口 | 适合作为私人研究助手或通知入口。借鉴摘要和检索机制，交易偏好和授权保留在用户可审查的业务库 |

## 直接交易与自定义实验需要编程 Agent 吗

2026-12-26 已选[方案 B](../modules/backtesting.md)。建议先用 Pydantic AI 主 Agent 调用模型生成 Python 与测试，由独立 Worker 提交沙箱并回传诊断。是否增加专用编程 Agent 取决于脚本修复和验证效果。截至 2026-12-27，已接入本地 Monty 和 Hyperliquid Testnet，尚未引入独立编程运行时。

| 场景 | 首版实现 | 工作量主要来自 |
| --- | --- | --- |
| 查账户、下单、改单、撤单 | Agent 查询和澄清，展示有类型的提案。确认后由 Python 执行服务调用官方 SDK，定期回查交易所状态 | 一次性授权、并发去重、部分成交、超时和断线对账 |
| 定时信号、持续策略 | 数据库记录版本和下一次执行时间，独立 Worker 调度。需理解文本时才调用模型 | 重启恢复、数据时效、避免重复触发 |
| 可组合的实验 | 主 Agent 将自然语言转成可验证的规则，回测器复用时间对齐、下单和记账逻辑 | 避免未来数据，保证回测与运行语义一致 |
| 超出现有规则的研究 | 有数据时在独立沙箱计算自定义观测，返回带时间戳的结果和测试，交由统一回测器验证。缺数据则先保留假设和采集计划 | 代码隔离、历史证据和结果复现 |

[Pydantic AI 延迟工具](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/)可挂起等待确认。[Code Mode](https://pydantic.dev/docs/ai/harness/code-mode/)可作为组合只读工具的候选，项目尚未验证该能力及其版本兼容性。若新实验频繁需要多文件编写、运行、读报错和修复，再对照测试 Codex SDK 或 Claude Agent SDK。研究任务只获得脱敏的只读输入，无交易工具、钱包凭据和生产库写权限。生成的脚本不能直接成为在线策略。

重跑[离线实验](../../experiments/agent-selection/README.md)确认，旧批准重放两次会两次进入业务函数，由业务去重后只生效一次。此实验使用模型替身和进程内状态，未测试交易所或两种编程 SDK。

## 什么情况下改变选择

- 若研究任务需要按图节点恢复、调试和重放，且现有业务任务和 Pydantic 生态难以表达，再用 LangGraph 管理该子流程。检查点只保存引用，不接管策略发布或订单。
- 若仅保留单次结构化生成，比较直接 API 与 Pydantic AI 的维护成本。若大量使用托管工具和跨 Agent 交接，比较 OpenAI Agents SDK。
- 真实用户要做任意数据处理或编写回测脚本时，另设一次性隔离环境。只读脱敏输入，输出经校验后作为研究资料返回。不能从研究进程直达交易服务。

**上线前验证**　用同一模型、同一工具集合和相同匿名场景比较正确对象与字段命中率、越权拦截、误改、工具调用数、首响应及总耗时、每次成功任务费用。另测并发批准、跨用户访问和进程中断。当前没有真实模型质量和成本排名。
