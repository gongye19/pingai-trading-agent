"""INT-04. Independent readings and proposals for market, trigger and size changes."""

import pytest

from app import worker
from app.market import market_data
from tests.support.http import stream
from tests.support.models import call
from tests.support.nvda import COIN, configure
from tests.support.workspace import P, model, op, post, prepare, wait_for_job

readings = pytest.importorskip(
    "tests.support.readings", reason="Requires INT-02", exc_type=ModuleNotFoundError
)
if not hasattr(readings, "from_news"):
    pytest.skip("Requires S3a market terms", allow_module_level=True)

ORDER = dict(
    kind="alert", symbol="ETH", side="buy", direction="below", threshold=1900, usd=25
)
DIP = dict(price=1900, direction="below", direction_quote="跌到", quote="跌到 1900")
NVDA = ORDER | dict(symbol=COIN, threshold=190)


def request(symbol="ETH", trigger=None, amount=True, market=None):
    terms = dict(
        symbols=[dict(ticker=symbol, quote=symbol)],
        trigger=trigger or DIP,
        trade=dict(side="buy", quote="买"),
    )
    if amount:
        terms["amount"] = dict(value=25, unit="usd", quote="25 美元")
    if market:
        terms["market"] = dict(
            kind=market, quote="现货" if market == "spot" else "永续"
        )
    return dict(act="new", task="tracking", terms=terms)


@pytest.fixture
def chat(clients, monkeypatch, signed_exchange):
    a = clients[0]
    sent = configure(signed_exchange, monkeypatch)

    def ask(q, r, proposal=None, *, streaming=False):
        seen = readings.read(monkeypatch, r)
        step = (
            prepare(**proposal)
            if proposal
            else call("ask_details", intent="conditional_order")
        )
        model(monkeypatch, step, "Noted.")
        body = dict(question=q, session_id="market")
        if streaming:
            *events, done = stream(a, "chat", **body)
            assert done["type"] == "done" and all(e["type"] != "error" for e in events)
            reply = done["reply"]
        else:
            reply = post(a, "chat", **body)
        snap = op(a)
        assert len(seen) == 1 and not sent and not snap["trades"]
        assert not [item for item in snap["items"] if item["state"] == "active"]
        if not reply["approval"]:
            assert not reply["actions"]
            assert not [item for item in snap["items"] if item["state"] == "draft"]
        return reply

    return ask


@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("market", ["spot", "perp", None])
def test_follow_up_amount_cannot_switch_market(chat, market, streaming):
    """The first message states the venue even when the reading omits it."""
    word = "永续" if market == "perp" else "现货"
    first = chat(
        f"ETH {word}跌到 1900 美元就买",
        request(amount=False, market=market),
        streaming=streaming,
    )
    assert not first["approval"]
    q = "金额改成 25 美元。"
    r = readings.stated(q, "tracking", "update", amount=dict(value=25, unit="usd"))
    second = chat(q, r, ORDER, streaming=streaming)
    if market == "perp":
        assert first["alertForm"]["missing"] == ["size"]
        assert second["approval"]["kind"] == "alert"
    else:
        assert not first.get("alertForm") and not second.get("alertForm")
        assert not second["approval"]


@pytest.mark.parametrize("market", ["spot", None])
@pytest.mark.parametrize("case", ["equity", "crypto", "notify"])
def test_spot_does_not_select_a_perp(chat, market, case):
    q = "Buy ETH spot only if it falls to $1900, spend $25."
    proposal = ORDER
    if case == "equity":
        q = "买英伟达现股，NVDA 跌至 190 美元就买 25 美元。"
        proposal = NVDA
    if case == "notify":
        q = "Alert me if ETH spot falls to $1900."
        proposal = {k: v for k, v in ORDER.items() if k not in ("side", "usd")}
    r = readings.from_action(q, proposal)
    r["terms"]["symbols"][0]["quote"] = "NVDA" if case == "equity" else "ETH"
    r["terms"]["trigger"]["direction_quote"] = (
        "跌至" if case == "equity" else "falls to"
    )
    if market is None:
        r["terms"].pop("market", None)
    else:
        r["terms"]["market"] = dict(
            kind=market, quote="现股" if case == "equity" else "spot"
        )
    reply = chat(q, r, proposal)
    assert not reply.get("alertForm") and not reply["approval"]


@pytest.mark.parametrize("target", [1900, 2100])
@pytest.mark.parametrize(
    "case", ["omitted", "invented", "unlocated", "explicit", "already"]
)
def test_direction_uses_evidence_or_current_mid(chat, target, case):
    intended = "below" if target < 2000 else "above"
    opposite = "above" if intended == "below" else "below"
    way = opposite if case == "already" else intended
    word = (
        ("涨到" if way == "above" else "跌到")
        if case in ("explicit", "already")
        else "到"
    )
    trigger = dict(price=target, quote=f"{word} {target}")
    if case in ("unlocated", "invented"):
        trigger["direction"] = opposite
        if case == "unlocated":
            trigger["direction_quote"] = "not in the question"
    if case in ("explicit", "already"):
        trigger.update(direction=way, direction_quote=word)
    q = f"Testnet ETH 永续中间价{word} {target} 美元就买。"
    reply = chat(q, request(trigger=trigger, amount=False, market="perp"))
    assert not reply["approval"]
    form = reply["alertForm"]
    assert (
        form["symbol"] == "ETH"
        and form["threshold"] == target
        and form["price"] == "2000"
    )
    assert "size" in form["missing"]
    if case != "already":
        assert (
            "已满足" not in reply["answer"] and "already meets" not in reply["answer"]
        )
    if case in ("already", "invented", "unlocated"):
        assert "trigger" in form["missing"] and not form.get("direction")
    else:
        assert form["direction"] == intended and "trigger" not in form["missing"]
    assert not form.get("usd") and not form.get("quantity")


@pytest.mark.parametrize(
    "case", ["correct", "old-price", "old-symbol", "wrong-reading", "old-quote"]
)
def test_asset_change_retires_prior_review(clients, chat, case):
    first = chat("ETH 永续跌到 1900 美元就买 25 美元。", request(market="perp"), ORDER)
    old = dict(run=first["approval"]["run"], approve=True)
    q = "换到 xyz:NVDA 永续，价格改成跌到 190 美元。"
    symbol = dict(
        ticker="ETH" if case == "wrong-reading" else COIN,
        quote="ETH" if case == "old-quote" else COIN,
    )
    r = dict(
        act="update",
        task="tracking",
        terms=dict(symbols=[symbol], trigger=DIP | dict(price=190, quote="跌到 190")),
    )
    proposal = NVDA
    if case in ("old-symbol", "wrong-reading"):
        proposal = NVDA | dict(symbol="ETH")
    if case == "old-price":
        proposal = NVDA | dict(threshold=1900)
    reply = chat(q, r, proposal)
    a = clients[0]
    assert a.post(P + "chat/approve", json=old).status_code == 409
    if case == "correct":
        (item,) = [i for i in op(a)["items"] if i["state"] == "draft"]
        assert (
            item["id"] == reply["approval"]["id"]
            and reply["approval"]["run"] != old["run"]
        )
        assert all(item["spec"].get(k) == v for k, v in NVDA.items() if k != "kind")
    else:
        assert not reply["approval"]


@pytest.mark.parametrize(
    "written,ticker", [("abc:NVDA", COIN), ("xyz:ETH", "ETH"), ("BTC", "ETH")]
)
def test_explicit_code_keeps_its_venue(chat, written, ticker):
    proposal = NVDA if ticker == COIN else ORDER
    threshold = proposal["threshold"]
    q = f"{written} 永续跌到 {threshold} 美元就买 25 美元。"
    r = request(
        symbol=ticker,
        market="perp",
        trigger=DIP | dict(price=threshold, quote=f"跌到 {threshold}"),
    )
    r["terms"]["symbols"][0]["quote"] = written
    reply = chat(q, r, proposal)
    assert not reply["approval"] and not reply.get("alertForm")


@pytest.mark.parametrize("unit", ["", " 张合约", " 股", " USDT", " 欧元", "%", " BTC"])
@pytest.mark.parametrize("budget", [25, 30])
def test_unclear_replacement_never_uses_the_previous_budget(
    clients, chat, unit, budget
):
    first = chat("ETH 永续跌到 1900 美元就买 25 美元。", request(market="perp"), ORDER)
    q = f"改成 30{unit}。"
    r = dict(
        act="update",
        task="tracking",
        terms=dict(amount=dict(value=30, unit="usd", quote="30")),
    )
    reply = chat(q, r, ORDER | dict(usd=budget))
    assert not reply["approval"]
    form = reply.get("alertForm") or {}
    assert not form.get("usd") and not form.get("quantity")
    old = dict(run=first["approval"]["run"], approve=True)
    assert clients[0].post(P + "chat/approve", json=old).status_code == 409


@pytest.mark.parametrize("equity", [True, False])
def test_price_notice_reads_the_selected_market(
    clients, signed_exchange, monkeypatch, equity
):
    """Both markets exist with the same base name and different prices."""
    a = clients[0]
    configure(signed_exchange, monkeypatch)
    calls = []

    def latest(symbol):
        calls.append(symbol)
        return "222", "Equity fixture"

    monkeypatch.setattr(market_data, "latest", latest)
    symbol = "NVDA" if equity else COIN
    venue = "现股" if equity else "永续"
    q = f"{symbol} {venue}跌到 190 美元就通知我，不下单。"
    proposal = dict(kind="alert", symbol=symbol, threshold=190, direction="below")
    r = readings.stated(
        q,
        "alert",
        symbols=[symbol],
        trigger=dict(price=190, direction="below", direction_quote="跌到"),
        market=dict(kind="spot" if equity else "perp"),
    )
    readings.read(monkeypatch, r)
    model(monkeypatch, prepare(**proposal), "Noted.")
    reply = post(a, "chat", question=q, session_id="price")
    assert not reply["approval"] and len(reply["actions"]) == 1
    calls.clear()
    wait_for_job(worker.once)
    (item,) = op(a)["items"]
    assert item["id"] == reply["actions"][0]["id"] and item["state"] == "active"
    assert item["spec"]["symbol"] == symbol and not item["spec"].get("side")
    assert item["result"]["price"] == ("222" if equity else "195")
    assert calls == (["NVDA"] if equity else [])
    assert not signed_exchange[-1] and not op(a)["trades"]


@pytest.mark.parametrize("word", ["跌到", "涨到"])
@pytest.mark.parametrize("proposed", ["above", "below"])
def test_direction_with_no_evidence_cannot_be_approved(chat, word, proposed):
    """Do not reverse a missing direction quote by comparing prices alone."""
    way = "above" if word == "涨到" else "below"
    r = request(
        trigger=dict(price=1900, direction=way, quote=f"{word} 1900"), market="perp"
    )
    reply = chat(
        f"ETH 永续{word} 1900 美元就买 25 美元。", r, ORDER | dict(direction=proposed)
    )
    assert not reply["approval"]
    form = reply.get("alertForm") or {}
    assert not form.get("direction") and "trigger" in form["missing"]


@pytest.mark.parametrize("streaming", [True, False])
@pytest.mark.parametrize("symbol", ["NVDA", COIN])
def test_explicit_perp_must_not_use_stock_data(
    clients, monkeypatch, signed_exchange, streaming, symbol
):
    """A bare ticker can be clarified or resolved to a perp, never to a stock."""
    a = clients[0]
    sent = configure(signed_exchange, monkeypatch)
    stocks = []

    def latest(ticker):
        stocks.append(ticker)
        return "222", "Stock fixture"

    monkeypatch.setattr(market_data, "latest", latest)
    q = "只盯 NVDA 永续，跌到 190 美元就通知我。"
    proposal = dict(kind="alert", symbol=symbol, threshold=190, direction="below")
    r = readings.stated(
        q,
        "alert",
        symbols=[symbol],
        trigger=dict(price=190, direction="below", direction_quote="跌到"),
        market=dict(kind="perp"),
    )
    r["terms"]["symbols"][0]["quote"] = "NVDA"
    r["terms"]["market"]["quote"] = "永续"
    readings.read(monkeypatch, r)
    model(monkeypatch, prepare(**proposal), "Noted.")
    body = dict(question=q, session_id="reverse")
    if streaming:
        *_, done = stream(a, "chat", **body)
        assert done["type"] == "done"
        reply = done["reply"]
    else:
        reply = post(a, "chat", **body)
    assert not reply["approval"] and not reply.get("alertForm")
    if reply["actions"]:
        wait_for_job(worker.once)
        (item,) = op(a)["items"]
        assert item["result"]["price"] == "195" and not stocks
        assert item["spec"]["symbol"] == COIN and not item["spec"].get("side")
    else:
        assert symbol == "NVDA" and not op(a)["items"]
    assert not sent and not op(a)["trades"]


@pytest.mark.parametrize("dex", ["abc", "xyz"])
def test_bare_name_never_overrides_explicit_dex(chat, dex):
    named = f"NVDA 只选 {dex}:NVDA"
    q = f"{named} 永续，跌到 190 美元就买 25 美元。"
    r = request(
        symbol=COIN, trigger=DIP | dict(price=190, quote="跌到 190"), market="perp"
    )
    r["terms"]["symbols"][0]["quote"] = named
    reply = chat(q, r, NVDA)
    assert bool(reply["approval"]) == (dex == "xyz")


@pytest.mark.parametrize("ticker", ["ETH", COIN])
def test_replacement_quote_includes_the_previous_symbol(clients, chat, ticker):
    first = chat("ETH 永续跌到 1900 美元就买 25 美元。", request(market="perp"), ORDER)
    old = dict(run=first["approval"]["run"], approve=True)
    q = "ETH 换为 xyz:NVDA 永续，价格改成跌到 190 美元。"
    r = dict(
        act="update",
        task="tracking",
        terms=dict(
            symbols=[dict(ticker=ticker, quote="ETH 换为 xyz:NVDA")],
            trigger=DIP | dict(price=190, quote="跌到 190"),
        ),
    )
    reply = chat(q, r, NVDA | dict(symbol=ticker))
    assert bool(reply["approval"]) == (ticker == COIN)
    assert clients[0].post(P + "chat/approve", json=old).status_code == 409
