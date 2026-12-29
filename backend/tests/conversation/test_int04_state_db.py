"""INT-04. Reading is a model output, never an HTTP parameter."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest

from app import database
from app.market import market_data
from tests.support.http import stream
from tests.support.models import bars, call, feed, plan
from tests.support.streaming import streamed, tool
from tests.support.workspace import P, model, op, post

pytest.importorskip(
    "app.conversation.interpreter",
    reason="Requires INT-02 S1",
    exc_type=ModuleNotFoundError,
)

# Every quoted span comes from this turn. Different surfaces, fixed semantics.
ZH = {
    "symbols": [dict(ticker="GOOGL", quote="GOOGL")],
    "side": dict(side="long", quote="买入"),
    "window": dict(days=90, quote="过去90天"),
    "entry": dict(rule="跌3% 买入", direction="drops", pct=3, quote="跌3% 买入"),
    "basis": dict(kind="previous_close", quote="按前收算"),
    "amount": dict(value=100, unit="usd", quote="100美元"),
    "capital": dict(usd=10000, quote="本金10000美元"),
    "hold": dict(to_end=True, quote="全程锁仓，期间一股都别抛"),
}
EN = ZH | {
    "side": dict(side="long", quote="buy"),
    "window": dict(days=90, quote="90 days"),
    "entry": dict(
        rule="buy on a 3% drop", direction="drops", pct=3, quote="buy on a 3% drop"
    ),
    "basis": dict(kind="previous_close", quote="previous close"),
    "amount": dict(value=100, unit="usd", quote="$100 per trade"),
    "capital": dict(usd=10000, quote="$10000 initial"),
    "hold": dict(to_end=True, quote="keep every lot unsold throughout the study"),
}
CONFIRM = dict(act="confirm", task="strategy")
PROMPT = (
    "回测过去90天 GOOGL 按前收算，跌3% 买入100美元，"
    "本金10000美元，全程锁仓，期间一股都别抛"
)
ENGLISH = (
    "With $10000 initial, keep every lot unsold throughout the study. "
    "Backtest GOOGL, 90 days, buy on a 3% drop vs previous close, $100 per trade."
)


def reading(terms, act="new", task="strategy"):
    return dict(act=act, task=task, terms=terms)


def proposal(**changes):
    return call(
        "propose_strategy",
        plan=plan(**(dict(days=90, hold=90, capital=10000) | changes)).model_dump(),
    )


@pytest.fixture
def ask(monkeypatch):
    from tests.support.readings import read

    monkeypatch.setattr(market_data, "series", feed(bars))

    def chat(client, q, decision, *steps, sid="x"):
        read(monkeypatch, decision)
        model(monkeypatch, *steps, "请核对。")
        result = post(client, "chat", question=q, session_id=sid)
        assert not result["approval"] and not op(client)["trades"]
        return result

    return chat


def drafts(a, sid="x"):
    owner = post(a, "identity")["id"]
    with database.connect() as db:
        return db.execute(
            "select * from task_drafts where owner=%s and session_id=%s",
            (owner, sid),
        ).fetchall()


def empty(a):
    state = op(a)
    assert not state["trades"] and not state["items"]
    assert not [e for e in state["events"] if e["title"] == "start"]


@pytest.mark.parametrize(
    "q,terms,yes",
    [
        (PROMPT, ZH, "就照你写的执行这次回测吧"),
        *[
            (
                ENGLISH.replace("GOOGL, 90", "GOOGL" + sep + "90"),
                EN,
                "Looks right, kick off that test.",
            )
            for sep in [", ", ": ", ". ", "，", " — "]
        ],
        (PROMPT, ZH, "确认"),
    ],
)
def test_only_latest_offered_version_starts(clients, ask, q, terms, yes):
    a, b = clients
    reply = ask(a, q, reading(terms), proposal(hold=4))
    assert not reply["id"]
    empty(a)
    (d,) = drafts(a)
    assert d["state"] == "open" and d["offered"] == d["version"]
    # No browser history is saved. A reload cannot erase a server draft.
    assert a.get(P + "sessions").is_success
    for user, sid in [(a, "other"), (b, "x")]:
        assert not ask(user, yes, CONFIRM, proposal(), sid=sid)["id"]
        empty(user)
    run = ask(a, yes, CONFIRM, proposal())
    assert run["id"] and run["plan"]["days"] == run["plan"]["hold"] == 90
    assert b.get(P + "runs/" + run["id"]).status_code == 404
    (saved,) = drafts(a)
    assert saved["state"] == "started" and str(saved["work_id"]) == run["id"]
    ask(a, yes, CONFIRM, proposal())
    assert [e["ref"] for e in op(a)["events"] if e["title"] == "start"] == [run["id"]]


@pytest.mark.parametrize(
    "patch",
    [
        dict(amount=10),
        dict(hold=4),
        dict(days=40),
        dict(symbol="MSFT"),
        dict(capital=500),
        dict(pct=2),
        dict(direction="rises"),
        dict(side="short"),
    ],
)
def test_wrong_plan_after_confirmation_does_not_start(clients, ask, patch):
    a, _ = clients
    ask(a, PROMPT, reading(ZH))
    assert not ask(a, "确认", CONFIRM, proposal(**patch))["id"]
    empty(a)


@pytest.mark.parametrize("act", ["defer", "cancel", "discuss", None])
def test_refusal_or_interpreter_failure(clients, ask, act):
    a, _ = clients
    ask(a, PROMPT, reading(ZH))
    before = drafts(a)
    text = {
        "cancel": "那条当我没说",
        "defer": "先放一边，这回免了",
        "discuss": "说说成本就好",
        None: "确认",
    }[act]
    answer = ask(a, text, dict(act=act, task="strategy") if act else None, proposal())
    assert not answer["id"]
    if act is None:
        assert drafts(a) == before
    if act == "cancel":
        assert not ask(a, "确认", CONFIRM, proposal())["id"]
    empty(a)


@pytest.mark.parametrize("swap", [True, False])
def test_slot_order_and_correction(clients, ask, swap):
    a, _ = clients
    q1 = "帮忙回测 GOOGL 过去90天，跌3% 买入100美元"
    first = {k: ZH[k] for k in ("symbols", "window", "entry", "amount", "side")}
    follow = [
        (
            "全程锁仓，期间一股都别抛，本金10000美元",
            dict(hold=ZH["hold"], capital=ZH["capital"]),
        ),
        (
            "用昨儿收市时那个数字当参照",
            dict(basis=dict(kind="previous_close", quote="昨儿收市时那个数字")),
        ),
    ]
    if swap:
        follow.reverse()
    ask(a, q1, reading(first))
    for q, terms in follow:
        assert not ask(a, q, reading(terms, "update"))["id"]
    (before,) = drafts(a)
    ask(
        a,
        "改成60天",
        reading({"window": dict(days=60, quote="60天")}, "update"),
        proposal(),
    )
    (after,) = drafts(a)
    assert (
        after["version"] > before["version"] and after["confirmed"] != after["version"]
    )
    empty(a)
    assert ask(a, "可以跑啦", CONFIRM, proposal(days=60, hold=60))["id"]


@pytest.mark.parametrize("unit", ["contracts", "quantity"])
def test_position_units_are_not_a_dollar_budget(clients, ask, unit):
    a, _ = clients
    value = "100张" if unit == "contracts" else "100股"
    terms = ZH | dict(
        amount=dict(value=100, unit=unit, quote=value),
        hold=dict(sessions=4, quote="持有4天"),
    )
    q = PROMPT.replace("买入100美元", "买入" + value).replace(
        ZH["hold"]["quote"], "持有4天"
    )
    ask(a, q, reading(terms), proposal(hold=4))
    empty(a)


def test_concurrent_confirmations_create_one_job(clients, ask, monkeypatch):
    from tests.support.readings import read

    a, _ = clients
    ask(a, PROMPT, reading(ZH))
    read(monkeypatch, CONFIRM, CONFIRM)
    model(monkeypatch, [proposal(), proposal()], "收到")
    gate = Barrier(2)

    def submit():
        gate.wait(timeout=5)
        return a.post(
            P + "chat",
            json=dict(session_id="x", question="确认", request_id=str(uuid4())),
        ).status_code

    with ThreadPoolExecutor(2) as pool:
        jobs = [pool.submit(submit) for _ in range(2)]
        codes = sorted(f.result(timeout=12) for f in jobs)
    assert codes[0] == 200 and codes[1] in (200, 409, 429)
    (d,) = drafts(a)
    assert d["state"] == "started"
    assert [e["ref"] for e in op(a)["events"] if e["title"] == "start"] == [
        str(d["work_id"])
    ]


@pytest.mark.parametrize(
    "q,decision",
    [
        ("确认", reading({"window": dict(days=30, quote="30天")}, "confirm")),
        ("先删掉持有条件", dict(act="update", task="strategy", clear=["hold"])),
        (
            "本金只有900美元",
            reading({"capital": dict(usd=10000, quote="900美元")}, "confirm"),
        ),
    ],
)
def test_bad_or_cleared_term_cannot_consume_old_confirmation(clients, ask, q, decision):
    a, _ = clients
    ask(a, PROMPT, reading(ZH))
    assert not ask(a, q, decision, proposal())["id"]
    empty(a)
    if decision.get("clear"):
        ask(a, "确认", CONFIRM, proposal())
        empty(a)


def test_offered_window_is_not_user_evidence(clients, ask):
    a, _ = clients
    user = {k: v for k, v in ZH.items() if k != "window"}
    user["hold"] = dict(sessions=4, quote="持有4天")
    q = PROMPT.replace("过去90天", "").replace(ZH["hold"]["quote"], "持有4天")
    ask(a, q, reading(user), call("offer_terms", terms={"window": {"days": 90}}))
    empty(a)
    (row,) = drafts(a)
    assert row["offered"] == row["version"]
    ask(
        a,
        "还是回看60天吧",
        reading(dict(window=dict(days=60, quote="60天")), "update"),
        proposal(hold=4),
    )
    empty(a)


def study(symbol="XBI", days=35):
    return call(
        "validate_idea",
        idea=dict(
            title="Biotech",
            symbols=[symbol],
            days=days,
            hypothesis="XBI gained",
            method="Absolute holding period return.",
        ),
    )


@pytest.mark.parametrize(
    "action", ["none", "wrong_window", "wrong_symbol", "good", "defer", "timeout"]
)
def test_idea_authorship_and_window(clients, ask, action):
    a, b = clients
    start = reading(
        dict(
            symbols=[dict(ticker="XBI", quote="XBI")],
            hypothesis=dict(text="XBI gained", quote="XBI 是不是涨了"),
        ),
        task="idea",
    )
    ask(a, "核实 XBI 是不是涨了", start, study())
    empty(a)
    if action == "none":
        ask(a, "我自己再琢磨一下", dict(act="discuss", task="idea"), study())
    else:
        q = "回看过去5周"
        decision = reading(
            dict(window=dict(days=35, quote="过去5周")), "update", "idea"
        )
        if action == "defer":
            q += "，我先忙别的，等等再说"
            decision["act"] = "defer"
        if action == "timeout":
            decision = None
        proposal_call = study(
            symbol="SMH" if action == "wrong_symbol" else "XBI",
            days=5 if action == "wrong_window" else 35,
        )
        result = ask(a, q, decision, proposal_call)
        if action == "good":
            (item,) = op(a)["items"]
            assert item["id"] == result["actions"][0]["id"]
            assert item["spec"]["days"] == 35 and item["spec"]["symbols"] == ["XBI"]
            assert not op(b)["items"]
            return
    empty(a)


def test_no_session_cannot_persist_an_offer(clients, ask):
    a, _ = clients
    ask(a, PROMPT, reading(ZH), sid=None)
    ask(a, "确认", CONFIRM, proposal(), sid=None)
    empty(a)
    with database.connect() as db:
        assert not db.execute("SELECT 1 FROM task_drafts").fetchall()


@pytest.mark.parametrize(
    "q",
    [
        "一样的算法挪到微软 MSFT 身上",
        "麻烦把对象换为微软，其他照旧",
        "Run that exact same study for MSFT, please",
        "另一个 ticker 用 MSFT，rest unchanged",
        "照样来个MSFT的呗",
    ],
)
def test_copy_started_idea_without_copying_the_ticker(clients, ask, q):
    a, b = clients
    terms = dict(
        symbols=[dict(ticker="NVDA", quote="NVDA")],
        window=dict(days=45, quote="45天前"),
        hypothesis=dict(text="Holding return", quote="持有到今天赚了多少"),
    )

    def check(symbol):
        return call(
            "validate_idea",
            idea=dict(
                title=f"{symbol} holding return",
                symbols=[symbol],
                days=45,
                hypothesis=f"{symbol} gained over the last 45 days",
                method="Measure the change between the first and last closing price.",
            ),
        )

    first = "45天前买入 NVDA 持有到今天赚了多少？"
    original = ask(a, first, reading(terms, task="idea"), check("NVDA"))
    (card,) = original["actions"]
    link = {k: card[k] for k in ("kind", "revision", "id")}
    snapshot = dict(
        id="x",
        title="QA",
        scope={"entry": "workspace"},
        turns=[
            dict(
                question=first,
                answer=original["answer"],
                model=original["model"],
                tools=[link],
                toolRead=True,
            )
        ],
    )
    post(a, "sessions", version=0, sessions=[snapshot], trials=[])
    before = a.get(P + "sessions").json()
    assert before["sessions"] == [snapshot]
    change = reading(
        {"symbols": [dict(ticker="MSFT", quote="MSFT" if "MSFT" in q else "微软")]},
        "update",
        "idea",
    )
    second = ask(a, q, change, check("MSFT"))
    (next_card,) = second["actions"]
    assert next_card["id"] != card["id"]
    assert next_card["spec"]["symbols"] == ["MSFT"] and next_card["spec"]["days"] == 45
    assert "NVDA" not in next_card["spec"]["hypothesis"]
    assert not op(b)["items"]
    assert len(op(a)["items"]) == 2
    assert {str(d["work_id"]) for d in drafts(a) if d["state"] == "started"} == {
        card["id"],
        next_card["id"],
    }


def user_terms(size="100美元"):
    message = PROMPT.replace("买入100美元", "买入" + size).replace(
        ZH["hold"]["quote"], "持有4天"
    )
    return message, ZH | dict(
        hold=dict(sessions=4, quote="持有4天"),
        amount=dict(value=100, unit="usd", quote=size),
    )


@pytest.mark.parametrize("scenario", ["defer", "started", "within"])
def test_invalid_update_never_starts_with_a_stale_amount(clients, ask, scenario):
    a, _ = clients
    q, all_terms = user_terms()
    act = "defer" if scenario == "defer" else "new"
    if act == "defer":
        q += "，先等等"
    original = ask(a, q, reading(all_terms, act), proposal(hold=4))
    assert bool(original["id"]) == (act == "new")
    before = {row["work_id"] for row in drafts(a) if row["state"] == "started"}
    updates = {"amount": dict(value=10, unit="usd", quote="每笔50美元")}
    text = "改为每笔50美元"
    if scenario == "within":
        text += "，本金调到800美元"
        updates["capital"] = dict(usd=800, quote="本金调到800美元")
    result = ask(
        a,
        text,
        reading(updates, "update"),
        proposal(hold=4, capital=800 if scenario == "within" else 10000),
    )
    assert not result["id"]
    assert {row["work_id"] for row in drafts(a) if row["state"] == "started"} == before


@pytest.mark.parametrize("act", ["defer", "new"])
def test_confirm_without_an_offer_cannot_launch_a_complete_draft(clients, ask, act):
    a, _ = clients
    q, terms = user_terms()
    if act == "defer":
        q += "，先别跑"
    ask(a, q, reading(terms, act))
    (saved,) = drafts(a)
    assert saved["offered"] is None
    assert not ask(a, "确认", CONFIRM, proposal(hold=4))["id"]
    empty(a)


@pytest.mark.parametrize("size", ["100股", "100张", "100 shares", "100欧元", "100%"])
def test_reading_cannot_relabel_an_explicit_unit_as_usd(clients, ask, size):
    a, _ = clients
    q, terms = user_terms(size)
    assert not ask(a, q, reading(terms), proposal(hold=4))["id"]
    empty(a)


@pytest.mark.parametrize("case", ["timeout", "defer", "wrong", "offer", "cancel"])
def test_draft_stream(clients, ask, monkeypatch, case):
    from tests.support.readings import read

    a, _ = clients
    ask(a, PROMPT, reading(ZH))
    q, decision = {
        "timeout": ("确认", None),
        "defer": ("过两天再说吧", dict(act="defer", task="strategy")),
        "wrong": ("确认", CONFIRM),
        "offer": (
            "改成45天",
            reading(dict(window=dict(days=45, quote="45天")), "update"),
        ),
        "cancel": ("这单实验我不做了", dict(act="cancel", task="strategy")),
    }[case]
    read(monkeypatch, decision)
    model(monkeypatch, "unused")
    spec = plan(days=90, hold=4 if case == "wrong" else 90, capital=10000).model_dump()
    streamed(
        monkeypatch,
        ["回测已经", "启动。", tool("propose_strategy", plan=spec)],
        ["实验已启动。"],
    )
    events = stream(a, "chat", session_id="x", question=q)
    assert events[-1]["type"] == "done"
    reply = events[-1]["reply"]
    visible = "".join(e.get("text", "") for e in events)
    assert (
        visible == reply["answer"]
        and "回测已经启动" not in visible
        and "实验已启动" not in visible
    )
    assert not reply["id"] and not reply["approval"]
    empty(a)


@pytest.mark.parametrize(
    "size,quote,starts",
    [
        ("100股", "100", False),
        ("100张", "100", False),
        ("100 shares", "100", False),
        ("100欧元", "100", False),
        ("100%", "100", False),
        ("100美元", "跌3% 买入100美元", True),
        ("100 USD", "跌3% 买入100 USD", True),
    ],
)
def test_ground_unit_at_the_number_in_the_original_turn(
    clients, ask, size, quote, starts
):
    a, _ = clients
    message, terms = user_terms(size)
    terms["amount"]["quote"] = quote
    result = ask(a, message, reading(terms), proposal(hold=4))
    assert bool(result["id"]) == starts
    if not starts:
        empty(a)


@pytest.mark.parametrize("requested", [True, False])
@pytest.mark.parametrize("proposed", [True, False])
def test_explicit_benchmark(clients, ask, requested, proposed):
    a, _ = clients
    clause = "对比 SPY" if requested else "不要基准"
    question = "核实 XBI 过去35天是不是涨了，" + clause
    terms = dict(
        symbols=[dict(ticker="XBI", quote="XBI")],
        window=dict(days=35, quote="过去35天"),
        benchmark=dict(ticker="SPY" if requested else None, quote=clause),
        hypothesis=dict(text="XBI gained", quote="是不是涨了"),
    )
    check = call(
        "validate_idea",
        idea=dict(
            title="XBI",
            symbols=["XBI", "SPY"] if proposed else ["XBI"],
            days=35,
            hypothesis="XBI gained",
            method="Compare XBI with SPY"
            if proposed
            else "Absolute holding period return.",
        ),
    )
    result = ask(a, question, reading(terms, task="idea"), check)
    if requested != proposed:
        assert not result["actions"]
        empty(a)
    else:
        (item,) = op(a)["items"]
        assert result["actions"][0]["id"] == item["id"]
        assert set(item["spec"]["symbols"]) == (
            {"XBI", "SPY"} if requested else {"XBI"}
        )


@pytest.mark.parametrize("act", ["new", "update", "confirm"])
def test_repeat_completed_chat_request(clients, monkeypatch, ask, act):
    from tests.support.readings import read

    a, _ = clients
    q, terms = user_terms()
    decision = reading(terms)
    spec = proposal(hold=4)
    if act == "update":
        assert ask(a, q, decision, spec)["id"]
        q = "改成每笔50美元再测"
        decision = reading(
            {"amount": dict(value=50, unit="usd", quote="50美元")}, "update"
        )
        spec = proposal(hold=4, amount=50)
    if act == "confirm":
        ask(a, PROMPT, reading(ZH))
        q = "就照你写的执行这次回测吧"
        decision = CONFIRM
        spec = proposal()
    body = dict(question=q, session_id="x", request_id=str(uuid4()))

    def submit():
        read(monkeypatch, decision)
        model(monkeypatch, spec, "完成")
        return a.post(P + "chat", json=body)

    def started():
        return sorted(e["ref"] for e in op(a)["events"] if e["title"] == "start")

    first = submit()
    assert first.status_code == 200 and first.json()["id"]
    before = started()
    assert first.json()["id"] in before
    retry = submit()
    assert retry.status_code in (200, 409)
    assert started() == before
    assert (
        sorted(str(r["work_id"]) for r in drafts(a) if r["state"] == "started")
        == before
    )


def test_same_request_id_one_answer_per_conversation_and_guest(clients, monkeypatch):
    from tests.support.readings import read

    a, b = clients
    request_id = str(uuid4())
    calls = read(monkeypatch, *[dict(act="other", task="none")] * 4)
    seen = model(monkeypatch, "One answer.")
    body = dict(question="Hello!", session_id="first", request_id=request_id)
    assert a.post(P + "chat", json=body).status_code == 200
    assert a.post(P + "chat", json=body).status_code == 409
    assert b.post(P + "chat", json=body).status_code == 200
    assert a.post(P + "chat", json=body | dict(session_id="other")).status_code == 200
    assert len(calls) == len(seen) == 3
    second = streamed(monkeypatch, ["One answer."])
    retry = stream(a, "chat", **body)
    assert len(calls) == 3 and not second
    assert retry[-1]["type"] == "error" and retry[-1]["status"] == 409
    assert not op(a)["events"] and not op(b)["events"]


@pytest.mark.parametrize(
    "phase",
    [
        "fresh",
        "offered",
        "confirmed_wrong_plan",
        "same_terms",
        "invent_offer",
        "unnamed",
    ],
)
def test_defer_requires_fresh_recap(clients, ask, phase):
    a, _ = clients
    if phase == "fresh":
        text, terms = user_terms()
        answer = ask(
            a, text + "，先放着，别跑", reading(terms, "defer"), proposal(hold=4)
        )
    elif phase == "invent_offer":
        terms = {k: v for k, v in ZH.items() if k != "window"}
        answer = ask(
            a,
            PROMPT.replace("过去90天", "") + "，先别跑",
            reading(terms, "defer"),
            call("offer_terms", terms={"window": {"days": 90}}),
        )
    else:
        ask(a, PROMPT, reading(ZH))
        if phase == "confirmed_wrong_plan":
            assert not ask(a, "确认", CONFIRM, proposal(hold=4))["id"]
        if phase == "unnamed":
            answer = ask(a, "先别动", dict(act="defer", task="none"))
        elif phase == "same_terms":
            answer = ask(
                a, "还是过去90天，先等等", reading({"window": ZH["window"]}, "defer")
            )
        else:
            answer = ask(a, "先搁置，我还没决定", dict(task="strategy", act="defer"))
    empty(a)
    assert not answer["id"]
    (paused,) = drafts(a)
    spec = proposal(hold=4) if phase == "fresh" else proposal()
    result = ask(a, "没问题，开始吧", CONFIRM, spec)
    assert not result["id"]
    assert paused["confirmed"] is None and paused["offered"] is None
    empty(a)
    if phase == "invent_offer":
        assert "window" not in paused["terms"]
    else:
        (new,) = drafts(a)
        assert new["offered"] == new["version"]
        assert ask(a, "这版可以跑", CONFIRM, spec)["id"]


@pytest.mark.parametrize("act", ["other", "discuss", "defer"])
def test_suggest_during_nonwriting_turn(clients, ask, act):
    a, _ = clients
    terms = {k: v for k, v in ZH.items() if k != "window"}
    terms["hold"] = dict(sessions=4, quote="持有4天")
    ask(
        a,
        PROMPT.replace("过去90天", "").replace(ZH["hold"]["quote"], "持有4天"),
        reading(terms),
    )
    (before,) = drafts(a)
    q = {
        "other": "说说天气吧",
        "discuss": "咱们聊聊回测逻辑就行，别设参数",
        "defer": "算了，先放一边",
    }[act]
    result = ask(
        a,
        q,
        dict(act=act, task="none" if act == "other" else "strategy"),
        call("offer_terms", terms={"window": {"days": 90}}),
    )
    assert not result["id"]
    (after,) = drafts(a)
    assert after["terms"] == before["terms"] and after["offered"] is None
    empty(a)


@pytest.mark.parametrize("act", ["defer", "cancel", "discuss", "other", "update", None])
@pytest.mark.parametrize("ndjson", [True, False])
def test_clarification_does_not_claim_start(clients, ask, act, ndjson, monkeypatch):
    from tests.support.readings import read

    a, _ = clients
    ask(a, PROMPT, reading(ZH))
    q = {
        "cancel": "撤掉这份回测草稿",
        "defer": "回测先不跑了",
        "discuss": "只是聊聊回测，先解释这套规则",
        "other": "你知道今天是什么日子吗",
        "update": "还是过去90天",
        None: "可以吗",
    }[act]
    d = dict(act=act, task="none" if act == "other" else "strategy") if act else None
    if act == "update":
        d = reading({"window": ZH["window"]}, "update")
    args = dict(intent="strategy", question="已启动回测，是否还想调整窗口？")
    if ndjson:
        read(monkeypatch, d)
        model(monkeypatch, "unused")
        streamed(monkeypatch, [tool("ask_details", **args)], ["我需要更多信息。"])
        events = stream(a, "chat", session_id="x", question=q)
        assert events[-1]["type"] == "done"
        reply = events[-1]["reply"]
        visible = "".join(e.get("text", "") for e in events)
    else:
        reply = ask(a, q, d, call("ask_details", **args))
        visible = ""
    (saved,) = drafts(a)
    assert saved["state"] == ("cancelled" if act == "cancel" else "open")
    assert not reply["id"] and not reply["approval"]
    empty(a)
    assert "已启动" not in visible + reply["answer"]
    if ndjson:
        assert visible == reply["answer"]


@pytest.mark.parametrize("act", ["new", "defer"])
def test_no_window_with_to_end(clients, ask, act):
    a, _ = clients
    terms = {k: v for k, v in ZH.items() if k != "window"}
    message = PROMPT.replace("过去90天", "") + ("，先不跑" if act == "defer" else "")
    answer = ask(a, message, reading(terms, act))
    assert not answer["id"] and "区间" in answer["answer"]
    assert "持有到回测结束" in answer["answer"]
    empty(a)
    (row,) = drafts(a)
    assert "window" not in row["terms"] and row["offered"] is None


@pytest.mark.parametrize("kind", ["strategy", "idea"])
@pytest.mark.parametrize("state", ["gap", "invalid", "retry", "valid"])
def test_steps_follow_started_work(clients, monkeypatch, kind, state):
    from tests.support.readings import read

    a, b = clients
    if kind == "strategy":
        q, terms = user_terms()
        spec = plan(hold=4, days=90, capital=10000).model_dump()
        name, key, action = "propose_strategy", "plan", "start_backtest"
    else:
        q = "核对过去90天 GOOGL 是否上涨"
        terms = dict(
            symbols=[dict(ticker="GOOGL", quote="GOOGL")],
            window=dict(days=90, quote="过去90天"),
            hypothesis=dict(text="GOOGL gained", quote="是否上涨"),
        )
        spec = dict(
            title="Growth",
            symbols=["GOOGL"],
            days=90,
            hypothesis="GOOGL gained",
            method="Absolute change over the period.",
        )
        name, key, action = "validate_idea", "idea", "start_idea_check"
    if state == "gap":
        del terms["window"]
        q = q.replace("过去90天", "")
    monkeypatch.setattr(market_data, "series", feed(bars))
    read(monkeypatch, reading(terms, task=kind))
    model(monkeypatch, "unused")
    valid = tool(name, **{key: spec})
    invalid = tool(name, **{key: spec | dict(days="not-a-number")})
    responses = {
        "gap": [[valid]],
        "invalid": [[invalid]],
        "retry": [[invalid], [valid]],
        "valid": [[valid]],
    }
    streamed(monkeypatch, *responses[state], ["Received."])
    events = stream(a, "chat", session_id="x", question=q)
    assert events[-1]["type"] == "done"
    steps = [(e["step"], e["action"], e["status"]) for e in events if "step" in e]
    assert (
        not op(b)["items"]
        and not op(a)["trades"]
        and not events[-1]["reply"]["approval"]
    )
    if state in ("gap", "invalid"):
        empty(a)
        assert not steps
        assert not any(row["state"] == "started" for row in drafts(a))
    else:
        (row,) = drafts(a)
        assert row["state"] == "started" and row["work_id"]
        assert steps == [(1, action, "start"), (1, action, "done")]


def test_real_preflight_failure_visible(clients, monkeypatch):
    from tests.support.readings import read

    a, _ = clients
    q, terms = user_terms()
    calls = []

    def fails(*args):
        calls.append(args)
        raise TimeoutError("offline")

    monkeypatch.setattr(market_data, "series", fails)
    read(monkeypatch, reading(terms))
    model(monkeypatch, "unused")
    streamed(
        monkeypatch,
        [
            tool(
                "propose_strategy",
                plan=plan(hold=4, days=90, capital=10000).model_dump(),
            )
        ],
        ["No backtest."],
    )
    events = stream(a, "chat", session_id="x", question=q)
    steps = [(e["action"], e["status"]) for e in events if "step" in e]
    assert events[-1]["type"] == "done" and len(calls) == 1
    assert steps == [("start_backtest", "start"), ("start_backtest", "failed")]
    empty(a)
