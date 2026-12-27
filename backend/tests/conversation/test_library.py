import pytest

from app.conversation.library import requested


@pytest.mark.parametrize(
    "question",
    [
        "帮我分析已有实验，挖掘可能的新策略或值得进一步验证的想法",
        "帮我分析已有实验，挖掘可能的新策略或值得进一步验证的想法。",
        "Analyze my existing experiments and suggest new strategies "
        "or ideas worth testing.",
        "分析当前的实验，挖掘交易策略，不要交易。",
        "帮分析一下当前目前这些实验 挖掘一下有没有新策略，或者值得实验的内容。",
        "分析一下这些实验",
        "看看目前的实验",
        "分析已有实验，挖掘新的策略和想法",
        "分析当前的实验，不要下单",
        "不要下单、发布或启动监控，只分析这些实验",
        "请跨会话复盘我之前完成的想法和策略回测，比较结果。",
        "帮我看看当前工作区里做过的实验",
        "总结过往的策略回测",
        "Analyze my existing experiments and suggest strategies worth testing.",
        "Review past ideas and backtests across sessions.",
        "Compare the experiments I've run.",
        "Analyze these experiments, do not place orders.",
        "Look at the current experiments. Don't place any orders or publish.",
        "Review my experiments without placing an order.",
        "What did we learn from my backtests?",
    ],
)
def test_explicit_review(question):
    assert requested(question)


@pytest.mark.parametrize(
    "question",
    [
        "帮我验证一个想法，分析过去30天BTC的表现。",
        "分析过去 30 天 ETH 收盘价做策略回测",
        "请回测这个想法，最近一年。",
        "已有实验中哪个可以发布？比较后发布它。",
        "看看之前的实验然后启动监控",
        "不用分析已有实验，只解释什么是回测。",
        "请不要跨会话分析已有实验，只看本会话。",
        "只分析本会话，不用看历史实验。",
        "只看当前对话里的已有实验，分析结果。",
        "Analyze existing experiments in this chat only.",
        "Review my experiments from the current session.",
        "Review past experiments without using other conversations.",
        "No need to analyze my existing experiments.",
        "不要分析历史实验",
        "不要下单，不要分析这些实验",
        "分析这些实验然后下单",
        "分析一下这些想法是否值得做实验",
        "Analyze these experiments and place an order.",
        "Do not analyze these experiments or place orders.",
        "Analyze this idea over the past 30 days",
        "Review my idea",
        "Review previous orders",
        "Review the existing strategy and monitor it",
        "Publish the best of my backtests",
        "Don't show my experiments",
    ],
)
def test_no_implicit_access(question):
    assert not requested(question)
