"""Railway serves anonymous research only, whatever an earlier mode left behind."""

import asyncio
import re
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from app import database, worker
from app import public_access as access
from app.automation import work
from app.conversation import agent, tools
from app.errors import Forbidden
from app.execution import advanced_queue, agent_keys, orders
from app.main import RESEARCH, app
from app.market.hyperliquid import info as transport
from tests.api.test_public import HEADERS, configure
from tests.support.http import stream
from tests.support.models import call
from tests.support.proposals import proposal
from tests.support.readings import from_action
from tests.support.readings import read as read_as
from tests.support.workspace import P, model, op, post, prepare, wait_for_job

ORDER_ALERT = dict(
    kind="alert", symbol="ETH", side="buy", usd=20, direction="above", threshold=100
)
PRICE_ALERT = dict(kind="alert", symbol="ETH", direction="above", threshold=100)
CLOSED = {
    "/register",
    "/login",
    "/wallet",
    "/wallet/agent",
    "/wallet/agent/prepare",
    "/wallet/agent/confirm",
    "/wallet/agent/disable",
    "/account",
    "/account/controls",
    "/account/inspect",
    "/account/prepare",
    "/account/confirm",
    "/trade",
    "/chat/approve",
    "/advanced/preview",
    "/advanced/list",
    "/advanced/confirm",
    "/advanced/cancel",
    "/strategy/performance",
    "/strategy/advice",
}


def hosted(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setenv("RAILWAY_ANY_FLAG", "")  # Presence matters, not the value.
    monkeypatch.delenv("PINGAI_AGENT_KEY", raising=False)
    monkeypatch.setattr(agent, "config", lambda: ("fixture", "fixture", ""))


def browser(local=None):
    """A visitor behind the proxy, optionally holding an existing session cookie."""
    client = TestClient(app, base_url="https://api.internal", headers=HEADERS)
    if local:
        client.cookies.set("pingai_user", local.cookies["pingai_user"])
    return client


@pytest.fixture
def site(clients, exchange, monkeypatch):
    # Startup needs no wallet key. A working one must not help either.
    hosted(monkeypatch)
    exchange[1]["agentKey"] = "0x" + "1" * 64
    with browser() as web:
        post(web, "identity")
        yield web


def test_every_route_is_open_or_closed_on_purpose():
    paths = set(app.openapi()["paths"]) - {"/api/v1/status"}
    closed = {p for p in paths if not RESEARCH.fullmatch(p)}
    assert closed == {"/api/v1" + p for p in CLOSED}
    for path in ("/api/v1/register/", "/api/v1/runs/a/b", "/api/v1/advanced", "/docs"):
        assert not RESEARCH.fullmatch(path)


def test_only_a_railway_variable_selects_the_mode(monkeypatch):
    assert not access.research_only()
    configure(monkeypatch)
    assert access.enabled() and not access.research_only()
    access.require_accounts()
    monkeypatch.setenv("RAILWAY_NEW_FLAG", "")
    monkeypatch.setenv("PINGAI_RESEARCH_ONLY", "false")
    assert access.research_only()
    with pytest.raises(Forbidden):
        access.require_accounts()


def test_closed_routes_refuse_before_reading_the_body(site):
    for path in CLOSED:
        for method in ("GET", "POST"):
            res = site.request(method, P[:-1] + path, content=b"{")
            assert res.status_code == 403, path
            assert "Research only" in res.json()["detail"]


def test_gateway_still_comes_first(site):
    bad = {"x-pingai-service": "unknown"}
    assert "proxy" in site.get(P + "operations", headers=bad).json()["detail"]
    assert "proxy" in site.post(P + "login", headers=bad).json()["detail"]


@pytest.mark.parametrize(
    "action",
    [
        ORDER_ALERT,
        ORDER_ALERT | dict(usd=None, quantity="0.01", leverage=5, cross=False),
        dict(kind="order", symbol="ETH", side="buy", usd=20),
        dict(kind="close", symbol="ETH"),
        dict(kind="cancel_all"),
        dict(kind="leverage", symbol="ETH", leverage=3),
        dict(kind="twap", symbol="ETH", side="buy", usd=100, minutes=30),
    ],
)
def test_no_action_reaches_an_order(site, exchange, action):
    body = {k: v for k, v in action.items() if v is not None}
    res = site.post(P + "prepare", json=body)
    assert res.status_code == 403 and "Research only" in res.json()["detail"]
    assert not op(site)["items"] and not exchange[-1]


@pytest.mark.parametrize("mode", [None, "simulation", "testnet"])
def test_strategies_cannot_be_published(clients, exchange, monkeypatch, mode):
    a, _ = clients
    body = proposal(a, "ETH") | ({"executionMode": mode} if mode else {})
    hosted(monkeypatch)
    with browser(a) as web:
        res = web.post(P + "prepare", json=body)
        assert res.status_code == 403 and "Research only" in res.json()["detail"]
        assert not op(web)["items"]


def test_price_alert_runs_and_notifies_without_an_order(site, exchange):
    draft = post(site, "prepare", **PRICE_ALERT)
    body = dict(id=draft["id"], revision=draft["revision"], action="start")
    assert post(site, "command", **body)["state"] == "active"
    wait_for_job(worker.once)
    data = op(site)
    assert data["researchOnly"] is True
    assert data["items"][0]["result"]["hit"] and data["notifications"]
    assert not data["trades"] and not data["signing"] and data["address"] is None
    assert not exchange[-1]


def test_chat_cannot_use_a_tool_to_trade_or_read_an_account(
    site, exchange, monkeypatch
):
    order = prepare(kind="order", symbol="ETH", side="buy", usd=20)
    seen = model(monkeypatch, order, "暂不支持交易。")
    reply = post(site, "chat", session_id="s", question="现在买入20美元ETH")
    assert not reply["approval"] and not reply["actions"] and "access" not in reply
    assert "Research only" in str(seen[1])
    owner = UUID(post(site, "identity")["id"])
    for read in (
        lambda: tools.account_view(owner),
        lambda: tools.testnet_history(owner, "fills"),
        lambda: tools.order_status(owner, 1),
    ):
        with pytest.raises(Forbidden):
            read()
    assert not exchange[-1]


@pytest.mark.parametrize("streamed", [False, True], ids=["json", "stream"])
@pytest.mark.parametrize(
    "question,expected",
    [
        ("帮我跟踪xyz:NVDA 合约价格到200就买", "不提供下单和带单跟踪"),
        ("Buy one NVDA contract if it hits 200", "without orders or order tracking"),
    ],
    ids=["zh", "en"],
)
def test_conditional_order_gets_one_short_answer(
    site, exchange, monkeypatch, question, expected, streamed
):
    # The model reads the request; the server writes the research-only answer.
    asks = call("ask_details", intent="conditional_order", side="buy", threshold=200)
    seen = model(monkeypatch, asks, "可以设置提醒。")
    if streamed:
        reply = stream(site, "chat", session_id="s", question=question)[-1]["reply"]
    else:
        reply = post(site, "chat", session_id="s", question=question)
    assert expected in reply["answer"] and not re.search(r"[?？]", reply["answer"])
    assert not reply["approval"] and not reply["actions"] and not reply.get("alertForm")
    assert len(seen) == 1 and not op(site)["items"] and not exchange[-1]
    # The offered alternative is an ordinary request, not a refused continuation.
    turn = dict(question=question, answer=reply["answer"], model="fixture")
    chat = dict(id="s", title="t", scope={"entry": "workspace"}, turns=[turn])
    post(site, "sessions", version=0, sessions=[chat], trials=[])
    follow = post(site, "chat", session_id="s", question="xyz:NVDA 到200提醒我")
    assert follow["answer"] == "可以设置提醒。" and len(seen) == 2


def test_transport_refuses_account_queries_before_the_network(monkeypatch):
    monkeypatch.setenv("RAILWAY_PROJECT_ID", "fixture")
    sent = []

    def fake(*args, **kwargs):
        sent.append(kwargs["json"])
        raise TimeoutError

    monkeypatch.setattr("app.market.hyperliquid.httpx.post", fake)
    for params in ({"user": "0x1"}, {"vaultAddress": "0x1"}):
        with pytest.raises(Forbidden):
            transport("clearinghouseState", **params)
    assert not sent
    with pytest.raises(TimeoutError):  # Public market data still goes out.
        transport("allMids")
    assert sent == [{"type": "allMids"}]


@pytest.fixture
def legacy(clients, signed_exchange):
    """One local workspace with a wallet and every kind of unfinished order work."""
    a, _ = clients
    address, _, info, sent = signed_exchange
    owner = UUID(post(a, "identity")["id"])
    tracked = post(a, "prepare", **ORDER_ALERT)
    start = dict(id=tracked["id"], revision=tracked["revision"], action="start")
    post(a, "command", **start)
    watch = work.add(owner, "alert", {**PRICE_ALERT, "interval": 60})
    strategy = work.add(
        owner, "strategy", dict(symbol="ETH", executionMode="testnet", account=address)
    )
    with database.connect() as db:
        db.execute(
            "UPDATE work_items SET state='active' WHERE id=%s", (strategy["id"],)
        )
        db.execute(
            """INSERT INTO trade_requests(id,owner,address,draft,state,expires,updated)
            VALUES(%s,%s,%s,%s,'submitting',now(),now()-interval '1 day')""",
            (uuid4(), owner, address, Jsonb(dict(action="order", symbol="ETH"))),
        )
        db.execute(
            """INSERT INTO advanced_orders(owner,address,binding,spec,state,expires)
            SELECT owner,address,binding_id,'{}','active',now()+interval '1 hour'
            FROM testnet_accounts WHERE owner=%s""",
            (owner,),
        )
        work.event(db, owner, uuid4(), "trade", "Testnet · old", notification={})
        work.event(db, owner, tracked["id"], "alert", "old hit", notification={})
        work.event(db, owner, watch["id"], "alert", "plain hit", notification={})
    return a, owner, dict(tracked=tracked["id"], strategy=str(strategy["id"]))


@pytest.mark.parametrize("kind", ["order", "alert"])
def test_old_approval_cannot_resume_into_a_trade(
    clients, signed_exchange, monkeypatch, kind
):
    a, _ = clients
    address, _, _, sent = signed_exchange
    action = dict(kind="order", symbol="ETH", side="buy", usd=20)
    question = "现在买入20美元ETH"
    if kind == "alert":
        action = ORDER_ALERT | dict(direction="below", threshold=1900, lasts="today")
        question = "今天跌到1900买入20美元ETH"
        read_as(monkeypatch, from_action(question, action))
    seen = model(monkeypatch, prepare(**action), "done")
    approval = post(a, "chat", session_id="s", question=question)["approval"]
    owner = UUID(post(a, "identity")["id"])
    hosted(monkeypatch)
    before = saved()
    with browser(a) as web:
        for approve in (True, False):
            body = dict(run=approval["run"], approve=approve)
            res = web.post(P + "chat/approve", json=body)
            assert res.status_code == 403 and address not in res.text
    assert saved() == before and len(seen) == 1
    # The same decision below HTTP still cannot send or start anything.
    token = access.source.set("fixture")
    try:
        if kind == "alert":
            with pytest.raises(Forbidden):
                asyncio.run(agent.resume(owner, UUID(approval["run"]), True))
        else:
            done = asyncio.run(agent.resume(owner, UUID(approval["run"]), True))
            assert address not in str(done.actions) + done.answer
    finally:
        access.source.reset(token)
    assert saved() == before and not sent


def saved():
    with database.connect() as db:
        return [
            db.execute(f"SELECT * FROM {t} ORDER BY id").fetchall()
            for t in ("work_items", "trade_requests", "advanced_orders")
        ]


def test_worker_leaves_old_order_work_untouched(legacy, exchange, monkeypatch):
    hosted(monkeypatch)
    before = saved()
    assert not worker.once() and not advanced_queue.once()
    orders.due_reconciliation()
    assert saved() == before and not exchange[-1]


def test_old_order_work_is_hidden_and_cannot_restart(legacy, exchange, monkeypatch):
    a, owner, ids = legacy
    local = op(a)
    assert local["researchOnly"] is False and local["address"] and local["trades"]
    before = saved()
    revisions = {row["id"]: row["revision"] for row in before[0]}
    hosted(monkeypatch)
    with browser(a) as web:
        data = op(web)
        assert [i["spec"].get("side") for i in data["items"]] == [None]
        assert not data["trades"] and data["address"] is None and not data["signing"]
        titles = [n["title"] for n in data["notifications"]]
        assert titles == ["plain hit"] and data["unread"] == 1
        assert exchange[0] not in str(data)
        assert "Testnet" not in str(data["events"])
        for key in ids.values():
            body = dict(id=str(key), revision=revisions[UUID(str(key))])
            for action in ("run", "start", "pause", "resume", "cancel", "delete"):
                res = web.post(P + "command", json=body | dict(action=action))
                assert res.status_code == 403 and exchange[0] not in res.text
            for kind in ("pause", "resume", "run", "delete"):
                res = web.post(P + "prepare", json=dict(kind=kind, target=str(key)))
                assert res.status_code == 403 and exchange[0] not in res.text
            res = web.post(P + "alert-replay", json=dict(id=str(key)))
            assert res.status_code == 403
        assert saved() == before
    assert not orders.receipts(owner, None) and not work.decisions(owner, None)[1:]
    assert not exchange[-1]


def test_chat_and_read_receipts_never_touch_old_order_work(
    legacy, exchange, monkeypatch
):
    a, owner, ids = legacy
    with database.connect() as db:
        db.execute("UPDATE work_items SET session_id='s'")
    hosted(monkeypatch)
    secrets = (exchange[0], *map(str, ids.values()), "Testnet · old")

    def unread():
        with database.connect() as db:
            rows = db.execute(
                """SELECT title FROM work_events WHERE unread
                AND notification IS NOT NULL ORDER BY title"""
            ).fetchall()
        return [row["title"] for row in rows]

    with browser(a) as web:
        # Ordinary, "why" and control questions each build a different context.
        for session, question in (
            ("s", "ETH 最近怎么样？"),
            ("s", "为什么没有成交？"),
            ("other", "恢复全部tracking"),
            ("other", f"暂停 {ids['tracked']}"),
        ):
            seen = model(monkeypatch, "好的。")
            reply = post(web, "chat", session_id=session, question=question)
            text = str(seen) + str(reply)
            # The person typed the last id, so only the server's own data counts.
            hidden = secrets if ids["tracked"] not in question else secrets[:1]
            assert not any(value in text for value in hidden), question
            assert not reply["actions"]
            assert {e["title"] for e in reply["evidence"]} <= {"ETH · above 100 USD"}
        assert not work.monitor_jobs(owner, True) and not work.session_jobs(owner, "s")
        before = unread()
        assert "plain hit" in before and len(before) > 1
        hidden_id = [e["id"] for e in local_events(owner) if e["title"] == "old hit"]
        post(web, "read", id=hidden_id[0])
        assert unread() == before
        post(web, "read")
        assert unread() == [t for t in before if t != "plain hit"]


def local_events(owner):
    with database.connect() as db:
        return db.execute(
            "SELECT id,title FROM work_events WHERE owner=%s", (owner,)
        ).fetchall()


def test_registered_workspace_is_not_opened(clients, monkeypatch):
    a, _ = clients
    me = post(a, "identity")["id"]
    post(a, "register", username="owner1", password="fixture-password")
    configure(monkeypatch)
    with browser(a) as web:  # Another public host still opens the same session.
        assert post(web, "identity")["id"] == me
    hosted(monkeypatch)
    with browser(a) as web:
        assert web.get(P + "sessions").status_code == 401
        visitor = post(web, "identity")
        assert visitor["id"] != me and visitor["username"] is None


def test_no_stored_key_is_unsealed(legacy, monkeypatch):
    _, owner, _ = legacy
    hosted(monkeypatch)
    monkeypatch.setattr(agent_keys, "key", lambda: pytest.fail("Key was read"))
    assert agent_keys.credentials(owner, "0x" + "1" * 40) is None
