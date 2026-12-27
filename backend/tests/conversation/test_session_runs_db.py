"""A follow-up sees this conversation's running and finished checks from the server."""

import json
from uuid import uuid4

from psycopg.types.json import Jsonb

from app import database
from tests.support.workspace import P, model, post

QUESTION = (
    "只解释刚才这次验证。跑赢大盘能不能说明风险更低？两句话说明证据缺口，不再启动任务。"
)
SPEC = dict(
    title="QQQ vs SPY",
    hypothesis="QQQ beat SPY",
    symbols=["QQQ", "SPY"],
    days=75,
    method="Total return difference over the window",
    account="0xprivate-account",
)


def stored(owner, kind, session, state, spec, result=None):
    key = uuid4()
    with database.connect() as db:
        db.execute(
            """INSERT INTO work_items(owner,id,kind,spec,session_id,state,result)
            VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (owner, key, kind, Jsonb(spec), session, state, Jsonb(result or {})),
        )
    return str(key)


def ask(client, monkeypatch, question=QUESTION):
    seen = model(monkeypatch, "仍在运行，暂无结果。")
    reply = post(client, "chat", session_id="s", question=question)
    assert len(seen) == 1 and not reply["actions"] and not reply["approval"]
    return json.loads(seen[0][0].parts[0].content)["context"]


def test_running_check_is_known_without_figures(clients, monkeypatch):
    a, b = clients
    me = a.post(P + "identity").json()["id"]
    other = b.post(P + "identity").json()["id"]
    partial = dict(figures=[dict(label="excess", value="9.9%")], verdict="supported")
    idea = stored(me, "idea", "s", "active", SPEC, partial)
    plan = dict(name="QQQ dip", symbol="QQQ", days=75, capital=150, code="secret")
    trial = stored(me, "experiment", "s", "active", plan, {"result": {"net": 3}})
    draft = stored(me, "experiment", "s", "draft", plan)
    elsewhere = stored(me, "idea", "other", "active", SPEC | dict(title="elsewhere"))
    foreign = stored(other, "idea", "s", "active", SPEC | dict(title="foreign"))

    context = ask(a, monkeypatch)
    running = {r["id"]: r for r in context["running"]}
    assert set(running) == {idea, trial}
    assert running[idea] | {"startedAt": None} == dict(
        id=idea,
        state="running",
        kind="idea",
        title="QQQ vs SPY",
        symbols=["QQQ", "SPY"],
        days=75,
        startedAt=None,
    )
    assert running[trial]["plan"] == dict(name="QQQ dip", symbol="QQQ", days=75)
    assert "results" not in context
    text = json.dumps(context, ensure_ascii=False)
    for hidden in ("9.9%", "0xprivate", "secret", draft, elsewhere, foreign):
        assert hidden not in text

    context = ask(b, monkeypatch)
    assert [r["id"] for r in context["running"]] == [foreign]


def test_finished_check_is_read_without_a_browser_receipt(clients, monkeypatch):
    a, _ = clients
    me = a.post(P + "identity").json()["id"]
    idea = stored(me, "idea", "s", "active", SPEC)
    assert [r["id"] for r in ask(a, monkeypatch)["running"]] == [idea]
    report = dict(
        verdict="mixed",
        summary="QQQ beat SPY with a deeper drawdown.",
        figures=[dict(label="Excess return", value="4.1%")],
        period="75 days",
    )
    with database.connect() as db:
        db.execute(
            "UPDATE work_items SET state='completed', result=%s WHERE id=%s",
            (Jsonb(report), idea),
        )
    # No session sync or result receipt was posted after it finished.
    context = ask(a, monkeypatch, "刚才的验证结果出来了吗？")
    assert "running" not in context
    (result,) = context["results"]
    assert result["id"] == idea and result["verdict"] == "mixed"
    assert result["figures"] == ["Excess return: 4.1%"]
    assert "0xprivate" not in json.dumps(context)


def test_older_results_never_crowd_out_a_new_start(clients, monkeypatch):
    a, _ = clients
    me = a.post(P + "identity").json()["id"]
    old = [
        stored(me, "idea", "s", "completed", SPEC | dict(title=f"old {n}"))
        for n in range(6)
    ]
    receipts = [dict(question="", answer="r", ideaResult=k, evidence="") for k in old]
    chat = dict(id="s", title="t", scope=dict(entry="workspace"), turns=receipts)
    post(a, "sessions", version=0, sessions=[chat], trials=[])
    new = stored(me, "idea", "s", "active", SPEC)
    context = ask(a, monkeypatch)
    assert [r["id"] for r in context["running"]] == [new]
    assert len(context["results"]) == 5
