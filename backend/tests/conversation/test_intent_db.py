"""prepare_action asks the intent check once per card, before any write."""

from uuid import uuid4

import pytest

from app.conversation import agent, intent
from tests.support.readings import read
from tests.support.workspace import model, op, post, prepare

ORDER = dict(kind="order", symbol="ETH", side="buy", usd=20)


def alert(symbol, quote, price, said, direction=None, **extra):
    """The reading of a notify-only alert, each term in the user's own words."""
    trigger = dict(price=price, quote=said)
    if direction:
        trigger |= dict(direction=direction, direction_quote=said)
    symbols = [dict(ticker=symbol, quote=quote)]
    return dict(act="new", task="alert", terms=dict(symbols=symbols, trigger=trigger))


def verdict(monkeypatch, answer):
    seen = []

    async def judge(question, earlier, proposal):
        seen.append((question, earlier, proposal))
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(intent, "judge", judge)
    return seen


@pytest.mark.parametrize("answer", [False, TimeoutError("slow"), "true"])
def test_anything_but_true_creates_nothing(clients, monkeypatch, answer):
    a, _ = clients
    seen = verdict(monkeypatch, answer)
    model(monkeypatch, prepare(**ORDER), "已下单。")
    # Plain order words pass every earlier guard; only the check says no.
    reply = post(a, "chat", session_id="s", question="现在买入20美元ETH")
    assert not reply["actions"] and not reply["approval"]
    assert not op(a)["items"] and not op(a)["trades"]
    (call,) = seen
    assert call[0] == "现在买入20美元ETH" and call[1] == ()
    assert call[2]["kind"] == "order" and float(call[2]["usd"]) == 20
    assert reply["answer"] == agent.NOTHING[0]


def test_yes_goes_to_review_and_approval_is_not_judged_again(
    clients, signed_exchange, monkeypatch
):
    a, _ = clients
    seen = verdict(monkeypatch, True)
    model(monkeypatch, prepare(**ORDER), "请审批。")
    reply = post(a, "chat", session_id="s", question="现在买入20美元ETH")
    (card,) = reply["actions"]
    assert reply["approval"]["id"] == card["id"] and len(seen) == 1
    post(a, "chat/approve", run=reply["approval"]["run"], approve=False)
    assert len(seen) == 1 and not signed_exchange[-1]


def test_earlier_is_the_last_two_user_messages(clients, monkeypatch):
    a, _ = clients
    turns = [dict(question=q, answer="ok", model="t") for q in ("一", "二", "三")]
    chat = dict(id="s", title="t", scope={"entry": "workspace"}, turns=turns)
    post(a, "sessions", version=0, sessions=[chat], trials=[])
    seen = verdict(monkeypatch, False)
    read(monkeypatch, alert("ETH", "ETH", 1900, "跌到1900", "below"))
    notice = dict(kind="alert", symbol="ETH", direction="below", threshold=1900)
    model(monkeypatch, prepare(**notice), "好的。")
    post(a, "chat", session_id="s", question="ETH 跌到1900提醒我")
    assert seen[0][1] == ("二", "三")


def test_earlier_ends_with_the_interrupted_messages(clients, monkeypatch):
    a, _ = clients
    turns = [dict(question=q, answer="ok", model="t") for q in ("旧一", "旧二")]
    chat = dict(id="s", title="t", scope={"entry": "workspace"}, turns=turns)
    post(a, "sessions", version=0, sessions=[chat], trials=[])
    seen = verdict(monkeypatch, False)
    task = dict(kind="task", source="Hacker News", query="NVDA", interval=3600)
    # Read from all three messages, the search reaches the judge, which must also
    # see the cancellation typed last.
    terms = dict(
        search=dict(query="NVDA", quote="检索 NVDA"),
        cadence=dict(seconds=3600, quote="每小时"),
        source=dict(name="Hacker News", quote="Hacker News"),
    )
    read(monkeypatch, dict(act="new", task="news", terms=terms))
    model(monkeypatch, prepare(**task), "好的。")
    prior = ["每小时检索 NVDA", "取消，不创建任务，只讨论"]
    post(
        a,
        "chat",
        session_id="s",
        request_id=str(uuid4()),
        question="来源用 Hacker News。",
        prior_questions=prior,
    )
    # The cancellation the user typed last is what the check must see.
    assert seen[0][1] == tuple(prior) and not op(a)["items"]


DAILY = dict(
    kind="alert",
    symbol="ETH",
    threshold=3,
    basis="utc_open",
    direction="below",
    interval=300,
    lasts="today",
)


def daily(drop, today, task="alert", **terms):
    """The reading of a move from the UTC open today, in the user's words."""
    trigger = dict(
        price=3, basis="utc_open", direction="below", direction_quote=drop, quote=drop
    )
    symbols = [dict(ticker="ETH", quote="ETH")]
    lasts = dict(period="today", quote=today)
    stated = dict(symbols=symbols, trigger=trigger, lasts=lasts) | terms
    return dict(act="new", task=task, terms=stated)


@pytest.mark.parametrize(
    "question,terms",
    [
        ("Alert me if ETH drops 3% today, do not buy or sell.", {}),
        ("今天 ETH 跌 3% 提醒我，不要买卖。", {}),
        ("Alert me if ETH drops 3% today, do not buy or sell $100 of it.", {}),
        ("今天 ETH 跌 3% 提醒我，不要买卖 100 美元的 ETH。", dict(side="buy", usd=100)),
        (
            "Alert me if ETH drops 3% today, do not buy or sell.",
            dict(side="sell", usd=100),
        ),
    ],
)
def test_a_notice_under_order_words_is_a_plain_alert(
    clients, monkeypatch, signed_exchange, question, terms
):
    a, _ = clients
    seen = verdict(monkeypatch, True)
    zh = "跌" in question
    read(monkeypatch, daily("跌 3%" if zh else "drops 3%", "今天" if zh else "today"))
    model(monkeypatch, prepare(**DAILY, **terms), "OK.")
    reply = post(a, "chat", session_id="s", question=question)
    assert not reply["approval"] and not op(a)["trades"] and not signed_exchange[-1]
    if terms:
        # The reading holds a notice only: the model's order is refused before the
        # check, never stripped into an alert or sent for review (INT-02 S2).
        assert not op(a)["items"] and not reply["actions"] and not seen
        return
    (item,) = op(a)["items"]
    assert item["state"] == "active"
    assert not item["spec"].get("side") and not item["spec"].get("usd")
    assert not seen[0][2].get("side")


def test_an_order_that_lost_its_side_is_refused(clients, monkeypatch):
    a, _ = clients
    seen = verdict(monkeypatch, True)
    trade = dict(side="buy", quote="buy")
    amount = dict(value=100, unit="usd", quote="$100")
    reading = daily("drops 3%", "today", "tracking", trade=trade, amount=amount)
    read(monkeypatch, reading)
    model(monkeypatch, prepare(**DAILY), "OK.")
    question = "If ETH drops 3% today, buy $100 of it."
    reply = post(a, "chat", session_id="s", question=question)
    assert not op(a)["items"] and not reply["approval"] and not op(a)["trades"]
    # The user asked for an order: a bare alert is refused before the check.
    assert not seen


def test_review_card_count_is_not_a_contract_size(
    clients, signed_exchange, monkeypatch
):
    a, _ = clients
    seen = verdict(monkeypatch, True)
    question = (
        "帮我生成一张 Hyperliquid Testnet 带单跟踪审批卡，今天 BTC 相对 UTC 开盘价"
        "跌 7% 时买入 20 美元 BTC，每 15 分钟检查。仅生成待复核的草稿，等我本人审批。"
    )
    proposal = DAILY | dict(symbol="BTC", side="buy", usd=20, threshold=7, interval=900)
    terms = dict(
        symbols=[dict(ticker="BTC", quote="BTC")],
        trigger=dict(
            price=7,
            basis="utc_open",
            direction="below",
            direction_quote="跌 7%",
            quote="跌 7%",
        ),
        trade=dict(side="buy", quote="买入"),
        amount=dict(value=20, unit="usd", quote="20 美元"),
        lasts=dict(period="today", quote="今天"),
        cadence=dict(seconds=900, quote="每 15 分钟"),
    )
    read(monkeypatch, dict(act="new", task="tracking", terms=terms))
    model(monkeypatch, prepare(**proposal), "请审批。")
    reply = post(a, "chat", session_id="s", question=question)
    assert len(seen) == 1 and seen[0][0] == question
    (item,) = op(a)["items"]
    assert reply["approval"]["id"] == item["id"] and item["state"] == "draft"
    assert item["spec"]["basis"] == "utc_open" and float(item["spec"]["threshold"]) == 7
    assert float(item["spec"]["usd"]) == 20 and item["spec"]["interval"] == 900
    assert not item["spec"].get("quantity") and not signed_exchange[-1]


def test_card_and_actual_contract_counts_are_distinct():
    from app.conversation import task_state, tracking
    from app.conversation.interpreter import Reading

    text = "一张审批卡，今天 BTC 跌到 30000 买入两张合约"
    assert tracking.extended(text)
    amount = dict(value=2, unit="contracts", quote="两张合约")
    reading = dict(act="new", task="tracking", terms=dict(amount=amount))
    draft = task_state.apply(None, Reading.model_validate(reading), text, text).draft
    assert tracking.from_draft(draft)["contracts"] == 2
    # Two contracts are never read as a quantity of two coins.
    amount |= dict(unit="quantity")
    outcome = task_state.apply(None, Reading.model_validate(reading), text, text)
    assert outcome.rejected == ["amount"]


def test_unresolved_contract_units_never_ask_for_a_price_for_a_daily_move(
    clients, monkeypatch
):
    a, _ = clients
    seen = verdict(monkeypatch, True)
    model(monkeypatch, prepare(**DAILY, side="buy", usd=20), "OK.")
    question = "今天 ETH 跌 3% 买入两张合约，预算 20 美元。"
    reply = post(a, "chat", session_id="s", question=question)
    assert not reply.get("alertForm") and "触发价格" not in reply["answer"]
    assert not seen and not reply["approval"] and not op(a)["items"]


@pytest.mark.parametrize("symbol", ["xyz:NVDA", "x:NVDA", "z:NVDA"])
def test_company_notice_cannot_switch_to_a_derivative(clients, monkeypatch, symbol):
    a, _ = clients
    seen = verdict(monkeypatch, True)
    notice = dict(kind="alert", direction="above", threshold=200)
    model(monkeypatch, prepare(symbol=symbol, **notice), "已设置")
    reply = post(a, "chat", session_id="s", question="帮我盯着nvidia，价格到200提醒我")
    assert not seen and not reply["actions"] and not op(a)["items"]


@pytest.mark.parametrize(
    ("question", "symbol", "reading"),
    [
        (
            "帮我盯着nvidia，价格到200提醒我",
            "NVDA",
            alert("NVDA", "nvidia", 200, "到200"),
        ),
        (
            "请创建美股 NVDA 的价格提醒，股价涨到 200 美元通知我。",
            "NVDA",
            alert("NVDA", "NVDA", 200, "涨到 200 美元", "above"),
        ),
        (
            "Alert me when xyz:NVDA rises to $200",
            "xyz:NVDA",
            alert("xyz:NVDA", "xyz:NVDA", 200, "rises to $200", "above"),
        ),
    ],
)
def test_unbound_signal_keeps_the_market(
    clients, monkeypatch, question, symbol, reading
):
    a, b = clients
    seen = verdict(monkeypatch, True)
    read(monkeypatch, reading)
    model(
        monkeypatch,
        prepare(kind="alert", symbol=symbol, direction="above", threshold=200),
        "OK",
    )
    reply = post(a, "chat", session_id="s", question=question)
    (call,) = seen
    assert "market" not in call[2] and "postOnly" not in call[2]
    assert call[2]["symbol"] == symbol and call[2]["threshold"] == 200
    (record,) = op(a)["items"]
    assert record["spec"]["symbol"] == symbol and record["state"] == "active"
    assert not reply["approval"] and not op(b)["items"] and not op(a)["trades"]


def test_daily_limit_during_confirmation_is_not_an_intent_refusal(clients, monkeypatch):
    a, _ = clients
    detail = "Daily AI request limit reached. Resets at 00:00 UTC."
    verdict(monkeypatch, agent.public_access.Limit(detail))
    read(monkeypatch, alert("NVDA", "NVDA", 200, "到 200"))
    model(
        monkeypatch,
        prepare(kind="alert", symbol="NVDA", direction="above", threshold=200),
    )
    r = a.post("/api/v1/chat", json={"question": "NVDA 到 200 提醒我"})
    assert r.status_code == 429 and r.json()["detail"] == detail
    assert not op(a)["items"]
