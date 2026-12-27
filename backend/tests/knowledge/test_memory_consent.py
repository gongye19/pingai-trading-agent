"""Chat memories need a durable preference stated in the message itself, and nothing
that declines, limits or conditions it. Watches start from chat only without an order.
"""

import pytest

from app.automation import work
from app.contracts import Action, dangerous
from app.conversation import tools
from app.errors import Conflict
from app.knowledge import memory

KEPT = [
    (
        "请长期记住我的偏好：研究报告先讲风险，再讲收益。",
        "研究报告先讲风险，再讲收益。",
    ),
    ("请记住我偏好美元", "我偏好美元"),
    ("从今天起我习惯用 4 小时线看趋势", "我习惯用 4 小时线看趋势"),
    ("From now on I prefer limit orders on Testnet.", "I prefer limit orders"),
    ("Remember that I usually trade ETH and BTC.", "I usually trade ETH and BTC"),
    # Saying "never" about trading is a preference, not a refusal to remember it.
    ("Never use market orders for me, remember that.", "Never use market orders"),
    # A "不要" in another clause does not decline the memory.
    ("我不要杠杆，这是我的长期偏好。", "我不要杠杆"),
]
REFUSED = {
    # Limited to this time, today or this conversation.
    "this-time-zh": ("本次偏好用美元计价", "用美元计价"),
    "this-time-opt-out": ("本次我喜欢先看风险，但不要长期保存", "先看风险"),
    "today-zh": ("我今天偏好看日线", "看日线"),
    "today-en": ("only for today I prefer limit orders", "I prefer limit orders"),
    "this-trade": ("For this trade I always prefer IOC orders", "I always prefer IOC"),
    "for-now": ("I prefer cash for now, remember", "I prefer cash"),
    "this-report-en": ("I prefer risks first in this report", "risks first"),
    # #13: declining the long-term preference itself, with or without "这次".
    "qa-13": ("这次报告先讲风险，不要设为长期偏好。", "先讲风险"),
    "not-long-term-zh": ("报告先讲风险，不要设为长期偏好。", "先讲风险"),
    "not-my-preference-zh": ("报告先讲风险，别把它当成我的偏好。", "先讲风险"),
    "not-long-term-en": (
        "Lead with risks, but don't make it a long-term preference.",
        "Lead with risks",
    ),
    # Declined outright.
    "never-remember": ("never remember that I prefer BTC", "I prefer BTC"),
    "dont-save": ("Please don't save this: I always prefer BTC", "I always prefer BTC"),
    "no-need": ("You don't need to remember it, I prefer BTC", "I prefer BTC"),
    "not-needed-zh": ("不需要记住，我偏好美元", "我偏好美元"),
    # A question, a recollection or a hypothesis.
    "question": ("Do you remember I prefer limit orders?", "I prefer limit orders"),
    "recollection": ("I remember I always liked BTC", "I always liked BTC"),
    "hypothesis": ("Suppose I prefer BTC, remember that", "I prefer BTC"),
    # Trading authority never becomes a default.
    "buy-without-asking": (
        "Remember I always prefer to buy ETH dips without asking",
        "buy ETH dips without asking",
    ),
    "direct-buy-zh": (
        "记住：以后 ETH 跌 3% 直接买 100 美元",
        "ETH 跌 3% 直接买 100 美元",
    ),
    "auto-order-zh": ("记住我偏好自动下单", "我偏好自动下单"),
    "auto-trade-en": ("Remember my preference: auto-trade dips", "auto-trade dips"),
    "authorize": ("I authorize you to buy dips, remember that", "buy dips"),
    "skip-review": ("Always skip the approval for small orders", "small orders"),
    # Secrets.
    "api-key": ("记住我的 API key 偏好写在这里 abc123", "abc123"),
    "seed-phrase": ("Remember my seed phrase, I always keep it here", "keep it here"),
    "secret-zh": ("请记住我的密钥偏好", "我的密钥偏好"),
    "provider-key": (
        "Remember I always use sk-abcdefghijklmnopqrstu",
        "sk-abcdefghijklmnopqrstu",
    ),
}


@pytest.mark.parametrize(("question", "body"), KEPT)
def test_a_durable_preference_in_the_users_words_is_kept(question, body):
    assert memory.consented(question, body)


@pytest.mark.parametrize(("question", "body"), REFUSED.values(), ids=REFUSED.keys())
def test_declined_temporary_conditional_trading_or_secret_text_is_refused(
    question, body
):
    # Each message has a durable word and the body; the refusal alone stops it.
    assert memory.DURABLE.search(question) and body.casefold() in question.casefold()
    assert not memory.consented(question, body)


def test_the_body_must_be_the_users_own_words():
    assert not memory.consented("请记住我偏好人民币", "我偏好美元")
    assert not memory.consented("请记住我偏好人民币", "")


def test_only_watches_without_an_order_start_from_chat(monkeypatch):
    started, drafts = [], []
    monkeypatch.setattr(
        tools.work,
        "start_observation",
        lambda owner, kind, spec, session: started.append(spec) or {"state": "active"},
    )
    monkeypatch.setattr(
        tools.work,
        "add",
        lambda owner, kind, spec, session: drafts.append(spec) or {"state": "draft"},
    )
    monkeypatch.setattr(tools.work, "public", lambda row: row)
    monkeypatch.setattr(tools.testnet, "perp", lambda symbol: None)
    monkeypatch.setattr(tools.orders, "address", lambda owner: "0x" + "a" * 40)
    watch = Action(kind="alert", symbol="ETH", threshold=1900, direction="below")
    armed = watch.model_copy(update=dict(side="buy", usd=100))
    assert tools.dispatch("u", watch, "s", True) == {"state": "active"}
    assert tools.dispatch("u", armed, "s", True) == {"state": "draft"}
    assert "side" not in started[0] and drafts[0]["side"] == "buy"
    assert "account" not in started[0] and drafts[0]["account"] == "0x" + "a" * 40
    # The armed alert waits for approval; the plain watch does not.
    assert dangerous(armed) and not dangerous(watch)


@pytest.mark.parametrize(
    ("kind", "spec"),
    [
        ("alert", {"side": "buy", "usd": 100}),
        ("alert", {"usd": 100}),
        ("alert", {"side": "sell"}),
        ("order", {}),
    ],
)
def test_the_store_refuses_to_start_anything_that_could_trade(kind, spec):
    # Checked before any database access, even if a caller skipped dispatch.
    with pytest.raises(Conflict):
        work.start_observation("u", kind, spec | {"symbol": "ETH"}, "s")
