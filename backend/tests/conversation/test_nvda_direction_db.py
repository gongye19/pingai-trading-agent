"""An exact builder-market mid can resolve direction, never size or consent."""

import pytest

from tests.support.http import stream
from tests.support.models import call
from tests.support.nvda import COIN, configure
from tests.support.workspace import model, op, post, prepare

QUESTION = "帮我跟踪xyz:NVDA 合约价格到200就买"
TERMS = "入20美元，有效24小时，每60秒检查一次，只触发一次。"


def remember(a, reply):
    turn = dict(question=QUESTION, answer=reply["answer"], model=reply["model"])
    chat = dict(
        id="conditional", title="NVDA", scope={"entry": "workspace"}, turns=[turn]
    )
    post(a, "sessions", version=0, sessions=[chat], trials=[])


def details(**stated):
    """The model asks with only the terms the user stated."""
    terms = dict(symbol=COIN, side="buy", threshold=200) | stated
    return call("ask_details", intent="conditional_order", **terms)


def ask(a, venue, monkeypatch, mid, question, proposed, *, streaming=False, first=()):
    sent = configure(venue, monkeypatch)
    venue[2]["allMids"][COIN] = mid
    action = prepare(
        kind="alert",
        symbol=COIN,
        side="buy",
        direction=proposed,
        basis="price",
        threshold=200,
        usd=20,
        lasts="24h",
        interval=60,
    )
    seen = model(monkeypatch, *first, action, "请确认。")
    body = dict(session_id="conditional", question=question)
    if streaming:
        *events, done = stream(a, "chat", **body)
        assert done["type"] == "done" and not any(e["type"] == "error" for e in events)
        reply = done["reply"]
    else:
        reply = post(a, "chat", **body)
    state = op(a)
    assert not sent and not state["trades"]
    return reply, state["items"], seen


@pytest.mark.parametrize(
    "phrase,mid,expected",
    [
        ("到", "199.99", "above"),
        ("到", "200.01", "below"),
        ("跌到", "200.01", "below"),
        ("涨到", "199.99", "above"),
    ],
    ids=["rise", "fall", "explicit-down", "explicit-up"],
)
@pytest.mark.parametrize("matches", [True, False], ids=["consistent", "reversed"])
def test_only_matching_direction_may_reach_review(
    clients, signed_exchange, monkeypatch, phrase, mid, expected, matches
):
    question = QUESTION.replace("到200", phrase + "200") + TERMS
    opposite = "below" if expected == "above" else "above"
    reply, items, _ = ask(
        clients[0],
        signed_exchange,
        monkeypatch,
        mid,
        question,
        expected if matches else opposite,
    )
    if not matches:
        assert not reply["approval"] and not reply["actions"] and not items
        return
    (card,) = reply["actions"]
    (job,) = items
    assert card["id"] == job["id"] == reply["approval"]["id"]
    assert job["kind"] == "alert" and job["state"] == "draft"
    assert job["spec"]["direction"] == expected
    assert job["spec"]["symbol"] == COIN and job["spec"]["threshold"] == 200


@pytest.mark.parametrize("mid", ["200.00", None], ids=["equal", "unavailable"])
def test_no_direction_without_distinct_mid(clients, signed_exchange, monkeypatch, mid):
    reply, items, seen = ask(
        clients[0], signed_exchange, monkeypatch, mid, QUESTION + TERMS, "above"
    )
    assert not items and not reply["approval"] and not reply["actions"]
    # The refused proposal is answered by the server's own clarification.
    assert reply["answer"].startswith("请确认这笔条件单")
    assert reply["alertForm"]["direction"] is None


@pytest.mark.parametrize("mid,direction", [("212.9", "below"), ("191.5", "above")])
@pytest.mark.parametrize("streaming", [False, True], ids=["json", "ndjson"])
def test_form_quotes_the_exact_market_without_inventing_size(
    clients, signed_exchange, monkeypatch, mid, direction, streaming
):
    a, _ = clients
    reply, items, seen = ask(
        a,
        signed_exchange,
        monkeypatch,
        mid,
        QUESTION,
        direction,
        streaming=streaming,
        first=[details()],
    )
    assert len(seen) == 1 and not items
    assert not reply["approval"] and not reply["actions"]
    assert reply["answer"].startswith("请确认这笔条件单")
    form = reply["alertForm"]
    expected = dict(
        symbol=COIN,
        side="buy",
        basis="price",
        threshold=200,
        direction=direction,
        price=mid,
        interval=300,
        lasts="7d",
    )
    assert expected.items() <= form.items()
    assert all(form.get(k) is None for k in ("quantity", "usd", "leverage", "cross"))

    # The editable defaults are suggestions. Only the completed user turn
    # may request a review, with the user's chosen interval and lifetime.
    remember(a, reply)
    trigger = "涨到或高于" if direction == "above" else "跌到或低于"
    text = f"Hyperliquid Testnet xyz:NVDA 永续合约，中间价{trigger}200美元就买" + TERMS
    result = post(a, "chat", session_id="conditional", question=text)
    (card,) = result["actions"]
    (saved,) = op(a)["items"]
    assert card["id"] == saved["id"] == result["approval"]["id"]
    assert saved["state"] == "draft" and saved["kind"] == "alert"
    spec = saved["spec"]
    assert spec["direction"] == direction and spec["usd"] == 20
    assert spec["interval"] == 60 and spec["lasts"] == "24h"
    assert not signed_exchange[-1] and not op(a)["trades"]


@pytest.mark.parametrize(
    "word,mid,wanted", [("跌到", "191.5", "below"), ("涨到", "212.9", "above")]
)
def test_already_met_direction_is_not_reversed(
    clients, signed_exchange, monkeypatch, word, mid, wanted
):
    opposite = "above" if wanted == "below" else "below"
    text = QUESTION.replace("到200", word + "200")
    reply, items, _ = ask(clients[0], signed_exchange, monkeypatch, mid, text, opposite)
    assert not items and not reply["approval"] and not reply["actions"]
    assert reply["answer"].startswith("请确认这笔条件单")
    form = reply["alertForm"]
    assert form["direction"] == wanted and "trigger" in form["missing"]


@pytest.mark.parametrize(
    "word,mid,wanted", [("跌到", "191.5", "below"), ("涨到", "212.9", "above")]
)
def test_asking_keeps_an_already_met_direction(
    clients, signed_exchange, monkeypatch, word, mid, wanted
):
    text = QUESTION.replace("到200", word + "200")
    reply, items, _ = ask(
        clients[0],
        signed_exchange,
        monkeypatch,
        mid,
        text,
        wanted,
        first=[details(direction=wanted)],
    )
    assert not items and not reply["approval"] and not reply["actions"]
    form = reply["alertForm"]
    assert form["direction"] == wanted and form["price"] == mid
    assert "trigger" in form["missing"]


@pytest.mark.parametrize(
    "mid,terms,interval,lasts,gap",
    [
        ("199.99", TERMS, 60, "24h", "trigger"),
        ("212.9", "入20美元，有效24小时，只触发一次。", 300, "24h", "cadence"),
        ("212.9", "入20美元，每60秒检查一次，只触发一次。", 60, "7d", "expiry"),
    ],
    ids=["price-crossed", "cadence-unconfirmed", "expiry-unconfirmed"],
)
def test_recheck_form_submission(
    clients, signed_exchange, monkeypatch, mid, terms, interval, lasts, gap
):
    a, _ = clients
    stated = dict(direction="below", usd=20, lasts=lasts, interval=interval)
    if gap == "cadence":
        del stated["interval"]
    if gap == "expiry":
        del stated["lasts"]
    reply, items, seen = ask(
        a,
        signed_exchange,
        monkeypatch,
        "212.9",
        QUESTION,
        "below",
        first=[details(), details(**stated)],
    )
    assert len(seen) == 1 and not items
    assert not reply["approval"] and not reply["actions"]
    remember(a, reply)
    signed_exchange[2]["allMids"][COIN] = mid
    text = "Hyperliquid Testnet xyz:NVDA 永续合约，中间价跌到或低于200美元就买" + terms
    result = post(a, "chat", session_id="conditional", question=text)
    state = op(a)
    assert not signed_exchange[-1] and not state["trades"]
    assert not result["approval"] and not result["actions"] and not state["items"]
    assert len(seen) == 2 and result["answer"]
    form = result["alertForm"]
    assert form["price"] == mid and form["direction"] == "below"
    assert form["usd"] == 20 and form["symbol"] == COIN
    assert form["lasts"] == lasts and form["interval"] == interval
    assert form["missing"] == [gap]
