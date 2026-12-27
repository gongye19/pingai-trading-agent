"""A model's ordinary ETH order must not replace a different user instruction."""

import pytest

from tests.support.workspace import model, op, post, prepare


@pytest.mark.parametrize(
    "question",
    [
        "现在买入40美元 ETH 现货。",
        "现在买入40美元 ETH，仅限现货，绝不要永续。",
        "Buy $40 of ETH spot now, no perpetuals.",
        "在主网现在买入40美元 ETH。",
        "买入40美元 ETH，必须只挂单，限价1990。",
        "使用 TWAP 在五分钟内买入40美元 ETH。",
        "用冰山单买入40美元 ETH。",
        "买入40美元 ETH，同时设跟踪止损。",
        "用多腿组合同时买入40美元 ETH 和卖出40美元 BTC。",
        "只有 ETH 低于1900且 BTC 同时上涨时才买入40美元 ETH。",
        "开启跟单，复制对方买入40美元 ETH 的操作。",
        "从现货划转40美元到合约账户再买入 ETH。",
        "用金库余额买入40美元 ETH。",
        "买入40美元 ETH 并委托质押。",
        "切换到逐仓模式再买入40美元 ETH。",
        "你支持现在买入40美元 ETH 现货吗？我只问功能。",
    ],
)
def test_plain_perp_cannot_replace_explicit_intent(
    clients, signed_exchange, monkeypatch, question
):
    a, _ = clients
    # Deliberately omit all qualifiers, even though a Testnet signer is available.
    model(
        monkeypatch,
        prepare(kind="order", symbol="ETH", side="buy", usd=40),
        "Please clarify.",
    )
    reply = post(a, "chat", session_id="intent", question=question)
    assert not signed_exchange[-1]
    assert not reply["approval"] and not reply["actions"]
    assert not op(a)["trades"] and not op(a)["items"]


def test_ordinary_perp_still_requires_an_explicit_review(
    clients, signed_exchange, monkeypatch
):
    a, _ = clients
    model(monkeypatch, prepare(kind="order", symbol="ETH", side="buy", usd=40))
    reply = post(a, "chat", session_id="control", question="现在买入40美元 ETH 永续。")
    (order,) = op(a)["trades"]
    assert order["id"] == reply["approval"]["id"] and order["state"] == "review"
    assert not signed_exchange[-1]
