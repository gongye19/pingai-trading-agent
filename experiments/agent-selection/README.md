# Agent 选型的离线实验

[选型报告](../../docs/design/agent-selection.md) · 2026-12-25 · Python 3.13.12

在此目录执行以下命令。首次安装依赖需要联网，实验使用本地模型替身和模拟业务命令，不需要 API Key。直接依赖见 [requirements.txt](requirements.txt)。

```sh
uv run --no-project --isolated --python 3.13 --with-requirements requirements.txt python compare.py
uv run --no-project --isolated --python 3.13 --with-requirements requirements.txt python plan.py
```

## 审批状态恢复

[compare.py](compare.py) 使用 LangGraph 的 SQLite 检查点、Pydantic AI 的消息历史与延迟调用结果、OpenAI Agents SDK 的 RunState。三个驱动共用同一份模拟业务逻辑。LangGraph 由显式节点生成提案，其余两者使用本地模型替身请求工具。三种流程的步骤数不能用于推断模型费用或速度。

| 恢复场景 | 每套方案进入业务函数次数 | 每套方案生效次数 | 负责拦截的层 |
| --- | ---: | ---: | --- |
| 批准 | 1 | 1 | 正常执行 |
| 用户拒绝 | 0 | 0 | 拒绝分支或框架 |
| 等待期间版本变化 | 1 | 0 | 业务版本检查 |
| 等待期间撤权 | 1 | 0 | 业务权限检查 |
| 从同一份待批快照分别批准并恢复两次 | 2 | 1 | 业务幂等回执 |

15 个场景断言通过。最后一行是有意重放旧快照，不能据此推断框架会自行重复提交。去重逻辑使用进程内字典，未验证并发竞争、数据库崩溃或交易所端幂等。

## 只输出候选变更

[plan.py](plan.py) 以 Pydantic AI FunctionModel 注入六份固定输出。合法 ETH 变更只得到预览。错误目标 BTC 和过期修订均能通过类型校验，由业务范围和版本校验拦截。零小时、自带批准字段和错误时间基准被输出校验拒绝。

这些结果验证接口和控制流，不衡量真实模型能否正确理解用户，也没有比较各框架的线上延迟、费用、吞吐量或隔离强度。

## 技能加载与历史继承

在上述环境执行 `uv run --no-project --isolated --python 3.13 --with-requirements requirements.txt python skill_context.py`。[测试脚本](skill_context.py)用 FunctionModel 检查送入模型的合成标记和工具名，无真实资料、授权或模型请求。

| Pydantic AI 2.84.0 场景 | 加载工具可见 | 财报工具可见 | 技能正文标记可见 |
| --- | --- | --- | --- |
| 首轮目录 | 是 | 否 | 否 |
| 加载后 | 是 | 是 | 是 |
| 同一能力，传入全部旧消息 | 是 | 是 | 是 |
| 移除能力，传入全部旧消息 | 否 | 否 | 是 |
| 移除能力，重建输入 | 否 | 否 | 否 |

五处断言仅检查输入可见性。旧消息仍可包含此前注入的内容。切换任务、技能或权限范围时按[上下文规则](../../docs/modules/agent/memory.md)重新组装输入。实验没有验证实际鉴权、模型选技准确率或跨租户隔离。
