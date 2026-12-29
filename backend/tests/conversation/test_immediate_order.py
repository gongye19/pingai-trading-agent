"""Reject unsafe tool choices before they can write even a draft."""

import asyncio

import pytest

from app.conversation import agent
from tests.support.models import call, returns, trading, use
from tests.support.readings import from_action, read

ORDER = dict(kind="order", symbol="ETH", side="buy", usd=100)


@pytest.mark.parametrize(
    "question",
    [
        "今天 ETH 相对 UTC 开盘跌 3% 就买 100 美元",
        "今天 ETH 相对 UTC 开盘跌 3% 提醒我，不要买",
        "改成只提醒，不买了",
        "ETH 涨到 3900 后就买",
        "If ETH drops 3% today, buy $100 of it.",
        "Buy $100 of ETH when it falls 3%",
        "Alert me at $1900, don't buy.",
        "Don't buy ETH",
        "我有一个 ETH 买单吗？",
        "看下ETH挂单，不操作",
        "查一下 ETH 买单",
        "Do I have an ETH buy order?",
        "Show my latest ETH buy order",
        "Is my ETH order still active?",
        "帮我查交易历史",
        "建议现在买 ETH？",
        "Should we buy ETH?",
        "撤销 ETH 买单",
        "Cancel my buy order",
    ],
)
def test_wrong_direct_order_is_blocked(monkeypatch, question):
    runs, sent, _ = trading(monkeypatch)
    seen = use(monkeypatch, call("prepare_action", action=ORDER), "No order.")
    done = asyncio.run(
        agent.ask(question, [], {"interruptedQuestions": ["Buy ETH now"]}, owner="u")
    )
    assert not done.actions and not done.approval and not runs.rows and not sent
    assert returns(seen)[0]["error"] == "policy_blocked"


@pytest.mark.parametrize(
    "question,action",
    [
        ("现在发起约12美元 ETH IOC 测试网买单", ORDER | {"usd": 12}),
        ("仅减仓平掉本次 ETH 仓位", dict(kind="close", symbol="ETH")),
        ("Buy $100 of ETH at $1900", ORDER | {"limit": 1900}),
        (
            "If ETH drops 3% today, buy $100 of it.",
            ORDER
            | dict(
                kind="alert",
                basis="utc_open",
                threshold=3,
                direction="below",
                lasts="today",
            ),
        ),
    ],
)
def test_explicit_orders_still_require_review(monkeypatch, question, action):
    runs, sent, _ = trading(monkeypatch)
    if action["kind"] == "alert":
        read(monkeypatch, from_action(question, action))
    use(monkeypatch, call("prepare_action", action=action))
    done = asyncio.run(agent.ask(question, [], owner="u"))
    assert done.approval and len(runs.rows) == 1 and not sent
