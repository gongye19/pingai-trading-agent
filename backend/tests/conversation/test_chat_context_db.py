"""What the model reads from a synced conversation: real questions, stored results."""

import json
from uuid import uuid4

from psycopg.types.json import Jsonb

from app import database
from app.conversation import context
from app.knowledge import memory
from tests.support.workspace import P, model, post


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
    # A finished run of this conversation needs no browser receipt.
    assert set(results) == {idea, trial, unreported}
    assert elsewhere not in text and orphan not in text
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
    theirs = dict(question="", answer="x", ideaResult=foreign, evidence="")
    mine = dict(question="", answer="y", ideaResult=idea, evidence="")
    snapshot = dict(version=0, sessions=[chat("s", [human(9), theirs, mine])])
    post(b, "sessions", **snapshot, trials=[])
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


CORRECTION = "改为只看微软 MSFT，预算改成 620 美元。不要交易。"


def chatter(i):
    long = "背景说明，" * 60
    return dict(
        question=f"第{i}轮：随便聊聊行情 {long}",
        answer=f"第{i}轮回答 {long}",
        model="test",
        evidence="",
    )


def test_long_chats_keep_corrections_in_a_bounded_digest(clients, monkeypatch):
    a, b = clients
    m = dict(id=str(uuid4()), kind="preference", body="只看美股", version=0)
    m["version"] = post(a, "memories", **m)["version"]
    turns = [chatter(i) for i in range(1, 38)]
    turns[4] |= dict(proposal=dict(id=str(uuid4()), plan=PLAN))
    # A turn that relied on a memory that is later turned off is never compressed.
    turns[9] |= dict(question="旧偏好轮 只看美股", recall=[dict(id=m["id"], version=1)])
    turns.append(dict(question=CORRECTION, answer="好的，只看 MSFT。", model="t"))
    turns += [chatter(i) for i in range(39, 52)]
    snapshot = dict(version=0, sessions=[chat("long", turns)], trials=[])
    post(a, "sessions", **snapshot)
    post(a, "memories", **(m | dict(enabled=False)))

    seen = model(monkeypatch, "ok")
    reply = post(a, "chat", session_id="long", question="继续")
    sent = prompt(seen)
    assert [q[:5] for q, _ in sent["history"]] == [f"第{i}轮：" for i in range(46, 52)]
    lines = sent["context"]["digest"]
    assert sent["context"]["earlier"] == [] and reply["earlier"] == 0
    assert len(json.dumps(lines, ensure_ascii=False)) <= context.EARLY
    # 45 early turns, less the one that used the turned-off memory.
    assert sent["context"]["digestOmitted"] == 44 - len(lines)
    (kept,) = [e for e in lines if e.get("possibleCorrection")]
    assert kept == dict(turn=38, question=CORRECTION, possibleCorrection=True) | {
        "answer": "好的，只看 MSFT。"
    }
    # Then the turn that proposed a backtest, then the newest, in conversation order.
    assert lines[0] == dict(turn=5, question=lines[0]["question"]) | {
        "answer": lines[0]["answer"],
        "backtest": "ETH dip ETH",
    }
    assert [e["turn"] for e in lines] == sorted(e["turn"] for e in lines)
    assert lines[-1]["turn"] == 45 and len(lines[-1]["question"]) == 100
    assert "旧偏好轮" not in json.dumps(sent, ensure_ascii=False)
    # The stored conversation is unchanged and another account sees none of it.
    stored_turns = a.get(P + "sessions").json()["sessions"][0]["turns"]
    assert stored_turns == turns
    post(b, "sessions", version=0, sessions=[chat("long", [human(1)])], trials=[])
    seen = model(monkeypatch, "ok")
    post(b, "chat", session_id="long", question="继续")
    assert "MSFT" not in json.dumps(prompt(seen), ensure_ascii=False)


def test_recall_skips_the_embedding_without_memories(clients, monkeypatch):
    a, _ = clients
    me = a.post(P + "identity").json()["id"]
    calls = []
    monkeypatch.setattr(memory, "embed", lambda *args: calls.append(args))
    assert memory.recall(me, "ETH 今天怎么样", True) == []
    assert not calls
    m = dict(id=str(uuid4()), kind="preference", body="只看 Testnet", version=0)
    post(a, "memories", **m)
    calls.clear()
    (row,) = memory.recall(me, "ETH 今天怎么样", True)
    assert row["body"] == "只看 Testnet" and len(calls) == 1
    post(a, "memories", **(m | dict(version=1, enabled=False)))
    calls.clear()
    # Turned-off memories stay out of chat context, without an embedding, and still
    # show up when the person searches their own memories.
    assert memory.recall(me, "ETH", True) == [] and not calls
    assert [r["body"] for r in memory.recall(me, "Testnet")] == ["只看 Testnet"]


def test_digest_keeps_both_ends_and_the_correcting_sentence():
    ask = "先看 NVDA 和 AMD 的近况，再比较估值和半导体 ETF 资金流向。" * 6
    plain = context.line(3, dict(question=ask + "最后总结一下", answer="好"))
    assert plain["question"].endswith("最后总结一下") and "…" in plain["question"]
    assert len(plain["question"]) == 100 and "possibleCorrection" not in plain
    fixed = "预算改成 620.75 美元。不要交易。"
    late = context.line(4, dict(question=ask + "改为只看 MSFT。" + fixed, answer="好"))
    assert late["possibleCorrection"] and len(late["question"]) <= 200
    # The matched sentences lead, then both ends of the rest of the message.
    said = "改为只看 MSFT。 预算改成 620.75 美元。 不要交易。 先看 NVDA"
    assert late["question"].startswith(said) and late["question"].endswith("资金流向。")
    # A short message stays whole, so "no trading" keeps its symbol.
    short = "看看 MSFT 吧，不要交易。"
    assert context.line(5, dict(question=short, answer="好"))["question"] == short
    lines = [(n, dict(question=f"问题 {n}", answer="答")) for n in range(1, 40)]
    lines[2] = (3, dict(question="以后只看 ETH", answer="好"))
    kept, omitted = context.digest(lines, 300)
    assert [e["turn"] for e in kept] == [3, 36, 37, 38, 39] and omitted == 34


def test_keyword_matches_keep_the_end_of_a_long_question(clients, monkeypatch):
    a, _ = clients
    tail = "预算改成 620.75 美元，不要交易。"
    ask = "MSFT 的估值、现金流和云业务都怎么看？" * 12 + tail
    turns = [human(0, ask), *[human(i) for i in range(1, 7)]]
    post(a, "sessions", version=0, sessions=[chat("k", turns)], trials=[])
    seen = model(monkeypatch, "ok")
    post(a, "chat", session_id="k", question="MSFT 预算多少？")
    (earlier,) = prompt(seen)["context"]["earlier"]
    assert earlier["question"].startswith(tail) and earlier["possibleCorrection"]
    # The correction is not repeated at the end.
    assert earlier["question"].endswith("都怎么看？") and earlier["turn"] == 1
    assert earlier["question"].count("620.75") == 1 and len(earlier["question"]) == 250


def test_keyword_matches_keep_a_correction_from_the_middle(clients, monkeypatch):
    a, _ = clients
    fix = "更正：改为只看 MSFT，预算 620.75 美元。不要交易。"
    ask = "请分析估值与市场的关系。" * 10 + fix + "再分析云业务和近三年利润率。" * 12
    filler = "请分析行业竞争情况。" * 28
    turns = [human(1, "最初预算 990.50 美元。"), human(2, ask)]
    turns += [human(i, f"研究进展第{i}轮。" + filler) for i in range(3, 17)]
    post(a, "sessions", version=0, sessions=[chat("m", turns)], trials=[])
    for question in ("继续", "MSFT 预算多少？", "云业务利润率怎么样？"):
        seen = model(monkeypatch, "ok")
        post(a, "chat", session_id="m", question=question)
        sent = prompt(seen)["context"]
        early = sent.get("earlier", []) + sent.get("digest", [])
        (old,) = [e for e in early if e["turn"] == 1]
        (new,) = [e for e in early if e["turn"] == 2]
        assert old["question"] == "最初预算 990.50 美元。" and old["possibleCorrection"]
        assert new["question"].startswith(fix.replace("。不", "。 不"))
        assert new["possibleCorrection"] and len(new["question"]) <= 250
        assert len(json.dumps(early, ensure_ascii=False)) <= context.EARLY
    # A keyword follow-up keeps the topic around the correction too.
    assert "利润率" in new["question"] and sent["earlier"][0]["turn"] == 2


def test_excerpt_splits_on_line_breaks_before_tidying_spaces():
    ask = "看看 NVDA 的走势\n" * 20 + "改为只看 MSFT\n" + "再看看云业务\n" * 20
    question, corrects = context.excerpt(ask, 120)
    assert corrects and question.startswith("改为只看 MSFT 看看 NVDA")
    assert question.count("MSFT") == 1 and len(question) == 120
