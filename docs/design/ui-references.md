# 前端与流程参考

[文档首页](../README.md) · [策略跟踪](../modules/strategies/README.md) · [Agent 编排](../modules/agent/README.md)

2026-12-25 · 已按确认的参考制作[英文交互原型](../../README.md#体验工作区)。下表记录所查看的 Mobbin 公开流程与 Affect UI 示例。截图只供本地评审。

## 市场分栏 · 2026-12-26

顶部默认选中 US Stocks，Digital Assets 单列数字资产。切换时保留当前模块，单条策略详情返回目标市场的策略列表。总览、搜索、通知和表单均限定当前市场。跨市场的单标的提问可由用户选择带原文转入另一栏。美股仅作模拟展示，不接入永续合约下单。

## 下一版交互目标 · 2026-12-26

保留美股与数字资产分栏。侧栏新增 **Experiments**，与 Signals、Strategies 并列。顶栏主操作随页面变化。旧版「Define a rule」表单只用于核对已识别参数，允许在任意一步用文字补充新想法。

| 入口 | 用户首先看到 | 后续操作 |
| --- | --- | --- |
| [Signals](../modules/signals/README.md) | 一句话描述要持续完成的任务，列表看最新结论及下次运行 | 试跑、看证据、设频率与提醒、暂停、查运行历史 |
| [Experiments](../modules/backtesting.md) | 输入假设或从笔记带入。Agent 逐轮澄清，给出可调整的区间和依据 | 确认后展示真实进展，查看每次结果、改版比较、发布到模拟盘 |
| [Strategies](../modules/strategies/README.md) | 左侧模拟盘与右侧执行实例并排。卡片展示版本、状态与独立曲线 | 拖动打开复核，保留原卡。窄屏与键盘使用等价按钮。交付版右栏标为 Testnet，禁止真实资金 |

## 当前原型 · 已有交互

| 入口 | 首版行为 | 检查重点 |
| --- | --- | --- |
| Overview → Strategies | Origin 式浅色总览，结合 Fey 的紧凑列表。选中一行查看单策略曲线、规则与事件 | 窄屏先看盈亏和列表。按方向键读数。没有成交时显示空状态，回测盈亏独立 |
| AI Workspace → Notebook / Signals | 模糊观点可保存为笔记。明确买入条件可转为信号或策略草稿。展开步骤查看处理依据 | 仅用本地规则识别示例，保留标的、方向和阈值。信号变更不改变策略 |
| Edit rule → Review & backtest | 右栏复核修改前后的值。可返回编辑或放弃，确认后更新本地版本 | 不自动授权。模拟使用 30 个合成交易日，每小时判断一次，每天最多买一次，不计费用和滑点 |
| Activity → 事件详情 | 从信号触发、模拟成交、策略变更查看原因 | 信号触发不等于成交。样例、草稿和本地操作均不发送订单 |

API 仅用于连接状态。价格和盈亏是静态样例，暂停和恢复只更新浏览器内状态。没有后台订阅、真实模型执行或交易所回执。

## 工作区和操作流程

| 来源 | 观察到的界面与顺序 | 对 PingAI 的启发 |
| --- | --- | --- |
| [Origin · Portfolio](https://mobbin.com/explore/screens/233d28d0-9730-4e3b-bbe0-caaed0ae3e5f) | 浅色侧栏、账户摘要、大幅曲线与周期选项，持仓在下方，另有提问入口 | 优先参考主图和明细的层级。我们展示所选策略的累计净盈亏，避免混入账户余额和营销区块 |
| [Fey · Watchlist](https://mobbin.com/explore/screens/64282196-4e6c-4590-a0d1-07bde4e4819b) | 图表和摘要旁有紧凑的关注列表，标的、价格、涨跌按列对齐 | 参考信号列表密度，比较当前值、变化和时效。无需引入整套深色行情终端 |
| [Notion · Asking Notion AI](https://mobbin.com/explore/flows/98e69d00-b9be-4e8c-a6b2-4a4ef85d9f76) | 第 1–3 帧依次为首页输入区、填入问题、带引用的回答和保存入口 | 为模糊观点保留笔记与继续研究的出口，用户决定何时建立信号 |
| [Coinbase · ETH 右栏](https://mobbin.com/explore/flows/9a5d5760-a366-40b3-946a-4a160f7c3359) | 第 1–4 帧输入金额、选择资产并返回。第 5 帧复核。第 6–7 帧分别显示已提交和成功。第 8 帧返回首页 | 优先参考右栏保留主图的做法。策略启用、订单提交、实际成交分别取业务回执 |
| [Coinbase · 弹窗对照](https://mobbin.com/explore/flows/b77827dd-1085-4d6e-90b6-caf726e3327d) | 第 1–5 帧从首页打开交易弹窗，修改金额与标的。第 6–9 帧展示预览、加载、成功和交易详情入口 | 短确认可借鉴。多次修改规则时遮挡主页面，不利于对照回测 |

## Agent 执行过程

| 示例 | 实际核对 | 可借鉴处 |
| --- | --- | --- |
| [Agent Trail](https://www.affectui.com/components/agent-trail) | 当前步骤展开子任务，点按可收起。已完成步骤保留耗时，后续审批有独立标记 | 用真实任务事件说明进展。仅步骤总数可知时显示完成数 |
| [Approval Gates](https://www.affectui.com/components/approval-gates) | 变更卡列出差异和被阻塞步骤。点 Ask for changes 后出现修改框 | 展示具体规则变化及影响范围。要求修改仅生成新预览，重新确认后才可生效 |
| [Agent Activity Log](https://www.affectui.com/components/agent-activity-log) | 按阶段与时间列出工具操作、并行分支和关联对象 | 查询「为什么没成交」时先给结论，再按需查看当时的条件与依据 |

**边界**　Mobbin 的静态帧无法证明悬停、键盘或失败分支。撤权、过期、部分成交、断线和对账仍须按本项目规则验证。Affect UI 的三个示例均标为 Pro，本轮只看预览，未购买或引入组件。
