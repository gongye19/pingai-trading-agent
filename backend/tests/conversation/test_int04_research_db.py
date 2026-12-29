"""INT-04. Server effects after reloading history or changing workspace mode."""

from importlib.util import find_spec

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.api.test_public import HEADERS, configure
from tests.support.models import call
from tests.support.publishing import experiment
from tests.support.workspace import P, model, op, post


@pytest.mark.parametrize("mode", ["research", "testnet", "local"])
@pytest.mark.parametrize("execution", ["testnet", "simulation"])
def test_unbound_preview_permissions(clients, monkeypatch, mode, execution):
    # One completed record exists before the change in deployment policy.
    with TestClient(
        app, base_url="https://testserver", headers={"x-pingai": "workspace"}
    ) as a:
        post(a, "identity")
        action = experiment(a, monkeypatch) | dict(executionMode=execution)
        if mode != "local":
            configure(monkeypatch)
            monkeypatch.setenv("RAILWAY_ENVIRONMENT", "offline")
            monkeypatch.setenv("PINGAI_WORKSPACE_MODE", mode)
            a.headers.update(HEADERS)
        snapshot = op(a)
        assert snapshot["researchOnly"] == (mode == "research")
        assert snapshot["address"] is None and snapshot["signing"] is False
        resp = a.post(P + "prepare", json=action)
        if mode == "research":
            assert resp.status_code == 403
        elif execution == "testnet":
            assert resp.status_code == 409
        else:
            assert resp.status_code == 200
            assert resp.json()["state"] == "draft"
            assert resp.json()["spec"]["executionMode"] == "simulation"
        state = op(a)
        assert not state["trades"]
        drafts = [i for i in state["items"] if i["kind"] == "strategy"]
        assert len(drafts) == int(resp.status_code == 200)
        assert all(i["state"] == "draft" for i in drafts)


def check(symbol):
    return call(
        "validate_idea",
        idea=dict(
            symbols=[symbol],
            days=45,
            title=f"{symbol} holding return",
            hypothesis=f"{symbol} gained over the last 45 days",
            method="Measure the change between the first and last closing price.",
        ),
    )


@pytest.mark.parametrize("scope", ["same", "other_session", "other_guest"])
def test_swap_after_reload_is_scoped(clients, monkeypatch, scope):
    a, b = clients
    first = "45天前买入 NVDA 持有到今天赚了多少？"
    # The pre-S1 baseline has only the main model. Keep the same HTTP assertions
    # there and supply the separate reading on versions that use it.
    if find_spec("app.conversation.interpreter") is not None:
        from tests.support.readings import idea, read

        original = idea(
            symbols=[dict(ticker="NVDA", quote="NVDA")],
            window=dict(days=45, quote="45天前"),
            hypothesis=dict(text="NVDA holding return", quote="持有到今天赚了多少"),
        )
        swap_terms = dict(symbols=[dict(ticker="MSFT", quote="MSFT")])
        change = dict(act="update", task="idea", terms=swap_terms)
        read(monkeypatch, original, change, change)
    model(monkeypatch, check("NVDA"), "Checking.")
    reply = post(a, "chat", question=first, session_id="original")
    (item,) = reply["actions"]
    link = {key: item[key] for key in ("kind", "id", "revision")}
    turn = dict(
        question=first,
        answer=reply["answer"],
        model=reply["model"],
        toolRead=True,
        tools=[link],
    )
    session = dict(
        id="original", title="QA", scope={"entry": "workspace"}, turns=[turn]
    )
    post(a, "sessions", sessions=[session], version=0, trials=[])
    history = a.get(P + "sessions").json()
    assert history["sessions"] == [session]
    assert not b.get(P + "sessions").json().get("sessions")
    # A stale browser cannot overwrite the conversation with an unrelated one.
    assert (
        a.post(P + "sessions", json=dict(sessions=[], version=0, trials=[])).status_code
        == 409
    )
    user = b if scope == "other_guest" else a
    sid = "new" if scope == "other_session" else "original"
    for _ in range(2):
        model(monkeypatch, check("MSFT"), "Checking.")
        swap = post(user, "chat", question="MSFT instead", session_id=sid)
        assert not swap["approval"]
        if scope != "same":
            assert not swap["actions"]
    rows = op(a)["items"]
    assert all(i["kind"] == "idea" for i in rows)
    expected = ["NVDA"] + (["MSFT"] if scope == "same" else [])
    assert sorted(i["spec"]["symbols"][0] for i in rows) == sorted(expected)
    assert all(i["spec"]["days"] == 45 and len(i["spec"]["symbols"]) == 1 for i in rows)
    assert not op(b)["items"] and not op(a)["trades"] and not op(b)["trades"]
