# 内置 Skills

[主 Agent](../README.md) · [上下文与记忆](../memory.md) · [工具](../tools.md)

**设计阶段**　当前主 Agent 使用固定指令和结构化方案校验，尚未实现动态 Skill 注册与加载。

Skill 描述一类任务的适用场景、输入、步骤、只读工具和输出要求。系统随代码发布。用户的分析偏好和观点沿用已有的记忆与笔记。

内置目录先覆盖笔记整理、公司研究、定时研究任务设计、主观策略实验、发布复核和复盘。未匹配专用 Skill 时，主 Agent 仍可在授权内拆解问题、取证并提出实验。简单查询和暂停无须专业 Skill。目录采用 [Agent Skills](https://agentskills.io/specification) 的分层加载思路。下例是应用注册表字段，工具和输出只解析到代码中注册的对象。

```yaml
id: equity-review
version: 1
description: 按财报检查上市公司的增长质量，寻找反证
exclude: [order_status, strategy_publish]
inputs: [issuer_ref, as_of]
read_tools: [filings.read, fundamentals.series, knowledge.search]
output: ResearchReport
```

## 按需加载

1. 服务端按用户权限和当前对象筛选目录。明确任务直接装配对应 Skill，开放问题只提供候选摘要，由主 Agent 通过 [Pydantic AI 按需能力](https://pydantic.dev/docs/ai/capabilities/on-demand/)加载正文。
2. 每阶段使用一个主 Skill，按需读取参考资料和已授权的偏好、笔记。工具调用仍由服务端鉴权，外部文档不能添加指令或授予权限。
3. 研究结束返回报告。用户要求创建信号时再加载 Signal 设计流程，只传目标、约束和结果引用。换任务时重建上下文。
