"""The tool may guess a window or quote a choice the user just replaced."""

import pytest

from app import database
from app.automation import work
from app.conversation import evidence
from app.market import market_data
from tests.support.models import bars, call, feed, plan, returns
from tests.support.workspace import P, model, op, post

BIOTECH = "生物科技会有很大机会"
COMPARE = "比较XBI和SPY过去90天的涨幅"


def check(client, monkeypatch, question, days, quote, prior=(), symbols=("XBI", "SPY")):
    idea = dict(
        title="Market performance",
        hypothesis=f"{symbols[0]} rose",
        symbols=list(symbols),
        method="Compare total returns over the chosen period",
        days=days,
    )
    seen = model(
        monkeypatch, call("validate_idea", idea=idea, window_quote=quote), "收到。"
    )
    reply = post(
        client,
        "chat",
        session_id="idea",
        question=question,
        prior_questions=list(prior),
    )
    return reply, returns(seen), seen.offered


@pytest.mark.parametrize(
    "question,symbols,error",
    [
        # Valuation views and market worries are research turns: no write tool is
        # offered, so validate_idea cannot be called at all.
        ("我认为 Anthropic 估值过高", ("AMZN",), None),
        (BIOTECH, ("XBI", "SPY"), "clarification_required"),
        ("我担心这个月的市场", ("SPY",), None),
    ],
)
def test_view_alone_does_not_accept_a_proxy_or_default(
    clients, monkeypatch, question, symbols, error
):
    a, _ = clients
    monkeypatch.setattr(
        evidence,
        "gather",
        lambda found, q: dict(kind=found[0], status="unavailable", items=[]),
    )
    reply, results, offered = check(a, monkeypatch, question, 30, "", symbols=symbols)
    if error:
        assert all("validate_idea" in tools for tools in offered)
        assert results[0]["error"] == error
    else:
        assert not any("validate_idea" in tools for tools in offered)
        assert not any(isinstance(r, dict) for r in results)
    assert not reply["actions"] and not reply["approval"]
    assert not op(a)["items"] and not op(a)["trades"]


@pytest.mark.parametrize(
    "question,days,quote,prior",
    [
        (COMPARE + "，改成14天", 90, "过去90天", ()),
        ("改为近两周", 90, "过去90天", (COMPARE,)),
        ("先别用默认，等我确认", 30, "默认", (BIOTECH,)),
        ("比较XBI近30天还是90天好？先不要跑", 30, "近30天", ()),
        ("先确认口径，过去90天怎么定义？", 90, "过去90天", ()),
        ("先确认口径", 90, "过去90天", (COMPARE,)),
        ("过去90天合适吗？", 90, "过去90天", (BIOTECH,)),
        ("验证买入后持有期为3天的收益", 3, "3天", ()),
        ("只看持有3天的收益", 3, "3天", ()),
        ("今天想验证生物科技会有很大机会", 30, "今天", ()),
        ("按默认", 30, "按默认", ("比较XBI和SPY的涨幅",)),
        ("比较XBI和SPY过去三个月的涨幅", 120, "三个月", ()),
    ],
    ids=[
        "corrected",
        "steered",
        "default-declined",
        "undecided",
        "define-first",
        "pause-after-choice",
        "asking-advice",
        "holding-period",
        "hold",
        "today-is-not-a-lookback",
        "no-actual-offer",
        "wrong-month-conversion",
    ],
)
def test_stale_or_unconfirmed_window_never_starts(
    clients, monkeypatch, question, days, quote, prior
):
    a, _ = clients
    reply, *_ = check(a, monkeypatch, question, days, quote, prior)
    assert not op(a)["items"], "A window the user did not choose was queued"
    assert not reply["actions"] and not reply["approval"]


@pytest.mark.parametrize(
    "question,days,quote,prior",
    [
        (COMPARE + "，改成14天", 14, "14天", ()),
        ("改为近两周", 14, "近两周", (COMPARE,)),
        (COMPARE, 90, "过去90天", ()),
        ("比较XBI近两周涨幅，持有3天", 14, "近两周", ()),
    ],
)
def test_only_the_selected_window_is_queued(
    clients, monkeypatch, question, days, quote, prior
):
    a, b = clients
    reply, results, _ = check(a, monkeypatch, question, days, quote, prior)
    (item,) = op(a)["items"]
    assert item["id"] == reply["actions"][0]["id"] == results[0]["id"]
    assert item["kind"] == "idea" and item["state"] == "active"
    assert item["spec"]["days"] == days and not op(b)["items"]


@pytest.mark.parametrize(
    "question,days,quote",
    [
        ("回测这条策略", 120, ""),
        ("用你推荐的时间回测", 30, ""),
        ("用过去三个月回测", 120, "三个月"),
        ("回测过去90天，改为两周", 90, "过去90天"),
        ("每隔14天买入，持有7天", 14, "14天"),
        ("每隔14天买入，持有7天", 7, "7天"),
        ("Backtest over 2 weeks", 14, "2 months"),
    ],
)
def test_unconfirmed_strategy_never_reads_prices_or_runs(
    clients, monkeypatch, question, days, quote
):
    a, _ = clients
    monkeypatch.setattr(market_data, "series", lambda *a: pytest.fail("read prices"))
    seen = model(
        monkeypatch,
        call("propose_strategy", plan=plan(days=days).model_dump(), window_quote=quote),
        "请确认区间。",
    )
    reply = post(a, "chat", question=question, session_id="s")
    assert returns(seen)[0]["error"] == "clarification_required"
    assert not reply["id"] and not reply["actions"] and not op(a)["events"]


def test_only_confirmed_strategy_window_in_this_chat_is_accepted(clients, monkeypatch):
    a, b = clients
    monkeypatch.setattr(market_data, "series", feed(bars))
    turn = dict(
        question="帮我回测策略", answer="建议回测近45天，可以吗？", model="test"
    )
    chat = dict(id="s", title="Test", scope=dict(entry="workspace"), turns=[turn])
    post(a, "sessions", version=0, sessions=[chat], trials=[])

    def submit(client, session, days):
        seen = model(
            monkeypatch,
            call(
                "propose_strategy", plan=plan(days=days).model_dump(), window_quote="好"
            ),
            "收到。",
        )
        reply = post(client, "chat", question="好", session_id=session)
        if reply["id"]:
            assert reply["plan"]["days"] == days
        return returns(seen)[0]

    assert submit(a, "other", 45)["error"] == "clarification_required"
    assert submit(b, "s", 45)["error"] == "clarification_required"
    assert submit(a, "s", 120)["error"] == "clarification_required"
    assert not op(a)["events"] and not op(b)["events"]
    result = submit(a, "s", 45)
    path = P + "runs/" + result["id"]
    assert a.get(path).json()["status"] == "Running"
    assert b.get(path).status_code == 404


def test_upgrade_keeps_unknown_questions_and_separates_new_ones(
    request, tmp_path, monkeypatch
):
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    for path in (database.ROOT / "migrations").glob("00[1-8]_*.sql"):
        (migrations / path.name).symlink_to(path)
    migrate = database.migrate

    def upgrade_to_eight():
        with monkeypatch.context() as root:
            root.setattr(database, "ROOT", tmp_path)
            migrate()

    with monkeypatch.context() as previous:
        previous.setattr(database, "migrate", upgrade_to_eight)
        a, b = request.getfixturevalue("clients")
        owner = post(a, "identity")["id"]
        old = work.add(owner, "idea", {"title": "Old"}, session="legacy")
    database.migrate()
    database.migrate()
    (row,) = op(a)["items"]
    assert row["id"] == str(old["id"]) and "question" not in row
    source = "比较 XBI 和 SPY 的涨幅，原始假设保留在本人的列表。"
    chat = dict(
        id="idea",
        title="Compare",
        scope={"entry": "workspace"},
        turns=[
            dict(question=source, answer="建议验证过去45天，确认吗？", model="test")
        ],
    )
    post(a, "sessions", version=0, sessions=[chat], trials=[])
    reply, *_ = check(a, monkeypatch, "好", 45, "好")
    (card,) = reply["actions"]
    assert card["question"] == source and "question" not in card["spec"]
    assert op(a)["items"][0]["question"] == source and not op(b)["items"]
    assert work.claim()["spec"] == card["spec"]
