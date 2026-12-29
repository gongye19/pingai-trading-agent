"""Access depends on the requested capability, never a client-side flag."""

import re

from app.execution import testnet
from tests.support.models import call
from tests.support.proposals import proposal
from tests.support.readings import from_action, read
from tests.support.workspace import P, command, model, op, post, prepare


def test_unbound_research_and_signals_offer_connection_only_for_private_reads(
    clients, monkeypatch
):
    a, _ = clients
    reminder = dict(
        kind="alert", direction="below", threshold=5, basis="utc_open", symbol="ETH"
    )
    task = dict(kind="task", source="Hacker News", query="NVDA")
    # Each is asked in its own words; neither needs a bound account.
    asks = [
        ("Alert me if ETH drops 5% today", reminder, from_action),
        ("Schedule a Hacker News search for NVDA", task, None),
    ]
    for question, action, reading in asks:
        read(
            monkeypatch,
            reading(question, action) if reading else dict(act="new", task="none"),
        )
        model(monkeypatch, prepare(**action), "Started.")
        reply = post(a, "chat", session_id="s", question=question)
        assert not reply.get("access") and not reply["approval"]
        assert [c["state"] for c in reply["actions"]] == ["active"]
    model(monkeypatch, call("testnet_account"), "Connect an address.")
    reply = post(a, "chat", question="What are my positions?")
    assert reply["access"] == "address" and not reply["actions"]
    assert not op(a)["trades"]


def test_local_simulation_never_attaches_an_account(clients, exchange, monkeypatch):
    a, b = clients
    address, cfg, _, submitted = exchange
    body = proposal(a, "ETH")
    live = body | dict(executionMode="testnet")
    assert a.post(P + "prepare", json=live).status_code == 409

    def unexpected(*args):
        raise AssertionError("Local simulation must not consult Testnet eligibility")

    monkeypatch.setattr(testnet, "perp", unexpected)
    local = body | dict(executionMode="simulation", usd=1)
    assert b.post(P + "prepare", json=local).status_code == 404
    draft = post(a, "prepare", **local)
    assert draft["spec"]["executionMode"] == "simulation"
    assert "account" not in draft["spec"]
    assert command(a, draft)["state"] == "active"
    post(a, "wallet", address=address)
    cfg["enabled"] = True
    strategy = op(a)["items"][0]
    assert strategy["spec"]["executionMode"] == "simulation"
    assert not submitted and not op(a)["trades"]


def test_read_only_address_cannot_enable_automatic_orders(
    clients, exchange, monkeypatch
):
    a, _ = clients
    address, _, _, submitted = exchange
    post(a, "wallet", address=address)
    assert a.get(P + "account").json()["equity"] == "500"
    publication = proposal(a, "ETH")
    live = publication | dict(executionMode="testnet")
    model(monkeypatch, prepare(**live), "Authorize an API Wallet.")
    reply = post(a, "chat", question="Run on Testnet")
    assert reply["access"] == "signing" and not reply["approval"]
    for action in [
        publication,
        dict(
            kind="alert",
            symbol="ETH",
            threshold=10,
            direction="above",
            side="buy",
            usd=20,
        ),
    ]:
        draft = post(a, "prepare", **action)
        assert (
            a.post(
                P + "command",
                json=dict(action="start", id=draft["id"], revision=draft["revision"]),
            ).status_code
            == 403
        )
    assert not submitted and not op(a)["trades"]


def test_price_notification_has_no_order_even_if_tool_adds_one(clients, monkeypatch):
    from app.market import markets

    a, _ = clients
    nvda = dict(markets.directory()[0], coin="xyz:NVDA", base="NVDA", dex="xyz")
    monkeypatch.setattr(markets, "directory", lambda: [nvda])
    alert = dict(
        kind="alert",
        direction="below",
        threshold=5,
        basis="utc_open",
        symbol="xyz:NVDA",
    )
    for i, question in enumerate(
        [
            "帮我跟踪英伟达价格，跌了5%告诉我",
            "跌了5%告诉我，不要自动买入",
            "英伟达跌5%只提醒，不买",
            "英伟达跌5%告诉我，不要替我买",
            "英伟达跌5%给我发个通知",
            "英伟达跌5%时提醒一下，不要买",
            "英伟达跌5%告诉我，先不下单",
            "Tell me if NVDA falls 5%, don't buy",
        ]
    ):
        name = next((n for n in ("英伟达", "NVDA") if n in question), None)
        read(
            monkeypatch,
            notice(question, "NVDA", name),
            notice(question, "xyz:NVDA", "xyz:NVDA"),
        )
        model(monkeypatch, prepare(**alert, side="buy", usd=20), "OK")
        # A Testnet derivative must not silently stand in for the stock.
        refused = post(a, "chat", question=question, session_id=f"stock-{i}")
        assert not refused["approval"] and not refused.get("access")
        assert not refused["actions"] and len(op(a)["items"]) == i

        # An explicitly chosen perpetual still creates a notification only: the
        # order the tool adds is refused, and only the plain alert is created.
        model(
            monkeypatch,
            prepare(**alert, side="buy", usd=20),
            prepare(**alert),
            "OK",
        )
        reply = post(
            a, "chat", question="xyz:NVDA " + question, session_id=f"notice-{i}"
        )
        assert not reply["approval"] and not reply.get("access")
        (card,) = reply["actions"]
        assert card["state"] == "active" and card["kind"] == "alert"
        assert card["spec"]["basis"] == "utc_open"
        assert not {"account", "side", "usd", "reduce"}.intersection(card["spec"])
    assert not op(a)["trades"]


def notice(question, ticker, name):
    """The reading of a request to be told about a 5% drop from the UTC open."""
    move = re.search(r"跌了?5%|falls 5%", question)[0]
    trigger = dict(price=5, basis="utc_open", direction="below", quote=move)
    terms = dict(trigger=trigger)
    if name:
        terms["symbols"] = [dict(ticker=ticker, quote=name)]
    return dict(act="new", task="alert", terms=terms)


def test_concurrent_bind_does_not_report_another_address_as_connected(
    clients, monkeypatch
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from psycopg import Connection

    a, _ = clients
    both_unbound = Barrier(2)
    execute = Connection.execute

    def synchronize(db, query, *args, **kwargs):
        if str(query).startswith("INSERT INTO testnet_accounts"):
            both_unbound.wait(timeout=5)
        return execute(db, query, *args, **kwargs)

    monkeypatch.setattr(Connection, "execute", synchronize)
    addresses = ["0x" + digit * 40 for digit in "12"]

    def bind(address):
        return a.post(P + "wallet", json={"address": address}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = dict(zip(addresses, pool.map(bind, addresses), strict=True))
    snapshot = op(a)
    assert responses.pop(snapshot["address"]) == 200
    assert list(responses.values()) == [409]
    assert len([e for e in snapshot["events"] if e["kind"] == "account"]) == 1
