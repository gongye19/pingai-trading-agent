"""What the model reads from a synced conversation: real questions, stored results."""

import json
from uuid import uuid4

from psycopg.types.json import Jsonb
from test_operations_db import P, model, post

from app import database


def prompt(seen):
    return json.loads(seen[0][0].parts[0].content)


def human(i, question=None):
    q = question or f"第{i}轮：ETH 走势怎么看？"
    return dict(question=q, answer=f"第{i}轮回答", model="test", evidence="")


def chat(sid, turns):
    return dict(id=sid, title="t", scope=dict(entry="workspace"), turns=turns)


def stored(owner, kind, session, state="completed", result=None, spec=None):
    key = uuid4()
    with database.connect() as db:
        db.execute(
            """INSERT INTO work_items(owner,id,kind,spec,session_id,state,result)
            VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (owner, key, kind, Jsonb(spec or {}), session, state, Jsonb(result or {})),
        )
    return str(key)


IDEA = dict(
    verdict="supported",
    summary="周末后 ETH 多数上涨。",
    figures=[dict(label="上涨占比", value="62%")],
    period="2025-12-27 to 2026-12-26",
    caveats=["窗口较短"],
    sources=["Yahoo Finance"],
    reads=7,
    recent=dict(verdict="mixed", summary="近 30 天分化。", figures=[], period="30d"),
)
PLAN = dict(name="ETH dip", symbol="ETH", side="long", condition="drops 3%", days=365)
RUN = dict(
    result=dict(fills=[{"px": 1}] * 3, exits=3, net=12.5, drawdown=4.25),
    bars=[{"close": 1}] * 400,
)


def test_receipts_are_not_questions_and_results_come_from_the_server(
    clients, monkeypatch
):
    a, b = clients
    me = a.post(P + "identity").json()["id"]
    other = b.post(P + "identity").json()["id"]
    idea = stored(me, "idea", "s", result=IDEA, spec=dict(title="周末", days=365))
    plan = PLAN | dict(capital=1000, code="secret code")
    trial = stored(me, "experiment", "s", result=RUN, spec=plan)
    elsewhere = stored(me, "idea", "other", result=IDEA, spec=dict(title="别处"))
    orphan = stored(me, "experiment", None, result=RUN, spec=plan)
    unreported = stored(me, "experiment", "s", result=RUN, spec=plan)
    foreign = stored(other, "idea", "s", result=IDEA, spec=dict(title="他人"))
    old = dict(
        question="Idea check · 周末",
        answer="**Supported** browser text weekend",
        model="PingAI idea check",
        ideaResult=idea,
        evidence="",
    )
    new = dict(question="", answer="weekend receipt", ideaResult=idea, evidence="")
    receipts = [
        old,
        dict(question="", answer="weekend backtest", trialResult=trial, evidence=""),
        dict(question="", answer="forged", trialResult=orphan, evidence=""),
        dict(question="", answer="foreign", ideaResult=foreign, evidence=""),
    ]
    typed = human(0, "Idea check · 我自己输入的周末问题")
    # The old receipt with its made-up question sits inside the recent window.
    turns = [typed, new, *[human(i) for i in range(1, 5)], *receipts]
    turns += [human(5), human(6)]
    post(a, "sessions", version=0, sessions=[chat("s", turns)], trials=[])

    seen = model(monkeypatch, "ok")
    post(a, "chat", session_id="s", question="周末 weekend 的结论还成立吗？")
    sent = prompt(seen)
    asked = [q for q, _ in sent["history"]]
    # The six most recent real questions; receipts never count as one.
    assert asked == [f"第{i}轮：ETH 走势怎么看？" for i in range(1, 7)]
    # A person's own words keep counting, even with a receipt-like prefix.
    (earlier,) = sent["context"]["earlier"]
    assert earlier["question"] == typed["question"]
    text = json.dumps(sent, ensure_ascii=False)
    assert "browser text" not in text and "receipt" not in text
    assert "forged" not in text and "foreign" not in text
    results = {r["id"]: r for r in sent["context"]["results"]}
    assert set(results) == {idea, trial}
    assert elsewhere not in text and orphan not in text and unreported not in text
    assert results[idea] | {"figures": None} == dict(
        kind="idea",
        id=idea,
        state="completed",
        title="周末",
        days=365,
        hypothesis="",
        verdict="supported",
        summary="周末后 ETH 多数上涨。",
        figures=None,
        period="2025-12-27 to 2026-12-26",
        caveats=["窗口较短"],
        sources=["Yahoo Finance"],
        last30Days=IDEA["recent"],
    )
    assert results[idea]["figures"] == ["上涨占比: 62%"]
    assert results[trial] == dict(
        kind="backtest",
        id=trial,
        state="completed",
        plan=PLAN | dict(capital=1000),
        summary=dict(
            buys=3, exits=3, netUSD="12.50", returnPct="1.25%", maxDrawdownPct="4.25%"
        ),
    )
    assert "secret code" not in text and "close" not in text

    # Another account syncing the same conversation id sees none of it.
    post(b, "sessions", version=0, sessions=[chat("s", [human(9)])], trials=[])
    seen = model(monkeypatch, "ok")
    post(b, "chat", session_id="s", question="结论？")
    sent = prompt(seen)
    assert [r["id"] for r in sent["context"]["results"]] == [foreign]
    assert idea not in json.dumps(sent)


def test_receipts_sync_with_an_empty_question_but_chat_needs_one(clients):
    a, _ = clients
    ok = dict(question="", answer="Supported", ideaResult=str(uuid4()), evidence="")
    trial = dict(question="", answer="Net +$3", trialResult=str(uuid4()), evidence="")
    version = post(
        a, "sessions", version=0, sessions=[chat("s", [ok, trial])], trials=[]
    )["version"]
    for bad in ("", 7, None, "x" * 101):
        body = dict(version=version, trials=[])
        body["sessions"] = [chat("s", [ok | dict(ideaResult=bad)])]
        assert a.post(P + "sessions", json=body).status_code == 422
    assert a.post(P + "chat", json=dict(question="", session_id="s")).status_code == 422
