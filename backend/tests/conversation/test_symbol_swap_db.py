"""「买google呢」 right after a single-symbol idea check asks the same question for
GOOGL. The turns are synced as the browser saves them: the turn that started a
check carries its card in `tools`, so it is not in history, and a receipt with
an empty question follows when the result arrives."""

import json

import pytest

from app import worker
from app.errors import Unavailable
from app.market import market_data
from tests.support.http import stream
from tests.support.models import call
from tests.support.readings import idea as reading
from tests.support.readings import read
from tests.support.streaming import streamed, tool
from tests.support.workspace import model, op, post, wait_for_job

Q = "一个月前买nvidia 现在赚了多少钱"
SID = "swap"


def idea(symbol, days=30, other=None, method=None):
    return dict(
        title=f"{symbol} 持有收益",
        hypothesis=f"{days}天前买入{symbol}并持有至今的收益",
        symbols=[symbol] + ([other] if other else []),
        days=days,
        method=method or f"比较{symbol}区间起止收盘价计算每股盈亏与持有收益率",
    )


class Chat:
    """One browser conversation: asks, completes checks and syncs its turns."""

    def __init__(self, client, monkeypatch, session=SID):
        self.client, self.mp, self.session = client, monkeypatch, session
        self.turns, self.version = [], 0

    def ask(self, question, *calls, nd=False, final="收到。"):
        body = dict(session_id=self.session, question=question)
        if nd:
            steps = [[tool(c.tool_name, **c.args)] for c in calls]
            streamed(self.mp, *steps, [final])
            events = stream(self.client, "chat", **body)
            assert events[-1]["type"] == "done", events
            assert not [e for e in events if e["type"] == "delta"]
            return events[-1]["reply"], None
        seen = model(self.mp, *calls, final)
        return post(self.client, "chat", **body), seen

    def sync(self):
        post(
            self.client,
            "sessions",
            version=self.version,
            sessions=[
                dict(id=self.session, title="t", scope=dict(entry="workspace"))
                | dict(turns=self.turns)
            ],
            trials=[],
        )
        self.version += 1

    def record(self, question, reply):
        links = [
            dict(kind=a["kind"], id=a["id"], revision=a["revision"])
            for a in reply["actions"]
        ]
        turn = dict(question=question, answer=reply["answer"], model=reply["model"])
        self.turns.append(turn | (dict(tools=links, toolRead=True) if links else {}))
        self.sync()

    def complete(self, reply):
        (card,) = reply["actions"]
        days, symbol = card["spec"]["days"], card["spec"]["symbols"][0]
        found = dict(
            summary=f"{symbol} 过去{days}天每股赚 12 美元，持有收益率 10%。",
            period=f"最近{days}天",
            verdict="supported",
            figures=[dict(label="持有收益率", value="10%")],
            sources=["Fixture closes"],
            caveats=[],
        )
        self.mp.setattr(worker.ideas, "run", lambda job: (found, "done", {}))
        wait_for_job(lambda: worker.once(True))
        self.turns.append(
            dict(question="", answer=found["summary"], ideaResult=card["id"])
        )
        self.sync()


def first(monkeypatch):
    """The reading of Q: an idea about NVDA over the last month."""
    read(
        monkeypatch,
        reading(
            symbols=[dict(ticker="NVDA", quote="nvidia")],
            window=dict(days=30, quote="一个月前"),
            hypothesis=dict(
                text="一个月前买入 NVDA 至今的收益", quote="现在赚了多少钱"
            ),
        ),
    )


def ideas(client):
    return [i for i in op(client)["items"] if i["kind"] == "idea"]


def started(client, reply):
    state = op(client)
    assert not reply["approval"] and not state["trades"]
    assert all(i["kind"] == "idea" for i in state["items"])
    return [i for i in state["items"] if i["state"] == "active"]


@pytest.fixture
def chat(clients, monkeypatch):
    a, _ = clients
    c = Chat(a, monkeypatch)
    first(monkeypatch)
    reply, _ = c.ask(Q, call("validate_idea", idea=idea("NVDA")))
    assert reply["actions"][0]["spec"]["symbols"] == ["NVDA"]
    c.record(Q, reply)
    c.complete(reply)
    return c


def only(client, reply, symbol, days):
    (job,) = started(client, reply)
    (card,) = reply["actions"]
    assert job["id"] == card["id"] and job["session_id"] == SID
    spec = job["spec"]
    assert spec["symbols"] == [symbol] and spec["days"] == days, spec
    assert "QQQ" not in json.dumps(spec)
    return job


@pytest.fixture
def rivian(monkeypatch):
    """A name search stand-in: Rivian is RIVN, nothing else is known."""

    def search(name):
        if name.lower() == "down":
            raise Unavailable("Yahoo Finance search unavailable")
        hits = [dict(symbol="RIVN", name="Rivian")] if name.lower() == "rivian" else []
        return dict(query=name, source="Yahoo Finance search", matches=hits)

    monkeypatch.setattr(market_data, "search", search)


@pytest.mark.parametrize("nd", [False, True])
@pytest.mark.parametrize(
    "proposal",
    [
        idea("GOOGL"),
        idea("GOOGL", other="QQQ"),
        idea("GOOGL", method="比较GOOGL和QQQ的涨幅，计算超额收益率"),
    ],
)
def test_known_name_swaps_from_the_models_call(chat, nd, proposal):
    reply, seen = chat.ask(
        "买google呢",
        call("validate_idea", idea=proposal),
        nd=nd,
        final="要选多长时间？建议对比QQQ。",
    )
    job = only(chat.client, reply, "GOOGL", 30)
    assert job["spec"]["method"] == "比较GOOGL区间起止收盘价计算每股盈亏与持有收益率"
    assert job["spec"]["hypothesis"] == "30天前买入GOOGL并持有至今的收益"
    assert job["question"] == f"{Q} → 买google呢"
    assert "QQQ" not in reply["answer"] and "30 天" in reply["answer"]
    # The model reads the follow-up; the server keeps the previous check's shape.
    assert seen is None or seen


@pytest.mark.parametrize("nd", [False, True])
def test_other_name_takes_a_confirmed_ticker_from_the_model(chat, rivian, nd):
    reply, seen = chat.ask(
        "那Rivian呢", call("validate_idea", idea=idea("RIVN", other="QQQ")), nd=nd
    )
    job = only(chat.client, reply, "RIVN", 30)
    assert job["spec"]["method"] == "比较RIVN区间起止收盘价计算每股盈亏与持有收益率"
    if seen is not None:
        assert seen.offered[0] == {"validate_idea"}


@pytest.mark.parametrize(
    "question, proposal",
    [
        ("那Rivian呢", idea("MSFT")),
        ("那Rivian呢", idea("NVDA")),
        ("那Down呢", idea("DOWN")),
        ("那买小鹏呢", idea("XPEV")),
        # A known name does not start on its own when the model names another.
        ("买google呢", idea("MSFT", days=90)),
        ("换成GOOGL，改成过去14天，只算持有收益", idea("NVDA", 14)),
    ],
)
def test_unconfirmed_ticker_starts_nothing(chat, rivian, question, proposal):
    reply, _ = chat.ask(question, call("validate_idea", idea=proposal))
    assert not started(chat.client, reply) and not reply["actions"]
    assert "没有开始验证" in reply["answer"]


def test_parallel_proposals_start_one_check(chat, rivian):
    other = idea("RIVN") | dict(hypothesis="30天前买入RIVN的收益")
    calls = [
        call("validate_idea", idea=idea("RIVN")),
        call("validate_idea", idea=other),
    ]
    reply, _ = chat.ask("那Rivian呢", calls)
    only(chat.client, reply, "RIVN", 30)


def test_streamed_steps_never_show_a_proposed_extra(chat, rivian):
    body = dict(session_id=SID, question="那Rivian呢")
    streamed(
        chat.mp,
        [tool("validate_idea", idea=idea("RIVN", other="QQQ"))],
        ["好的，对比QQQ。"],
    )
    events = stream(chat.client, "chat", **body)
    steps = [e for e in events if e["type"] == "progress" and "step" in e]
    assert steps and "QQQ" not in json.dumps(events)
    assert {e["symbol"] for e in steps if "symbol" in e} == {"RIVN"}


@pytest.mark.parametrize(
    "proposal",
    [
        idea("GOOGL"),
        idea("GOOGL", 14, other="QQQ"),
        idea("GOOGL", 30),
    ],
)
def test_explicit_window_and_basis_clauses_then_a_third_swap(chat, proposal):
    question = "换成GOOGL，改成过去14天，只算持有到今天的收益，不加对比基准"
    reply, _ = chat.ask(question, call("validate_idea", idea=proposal))
    job = only(chat.client, reply, "GOOGL", 14)
    assert job["spec"]["hypothesis"] == "14天前买入GOOGL并持有至今的收益"
    chat.record(question, reply)
    chat.complete(reply)
    third, _ = chat.ask("那买苹果呢", call("validate_idea", idea=idea("AAPL", 30)))
    job = only(chat.client, third, "AAPL", 14)
    assert job["spec"]["hypothesis"] == "14天前买入AAPL并持有至今的收益"


def test_third_swap_follows_the_newest_check(chat):
    reply, _ = chat.ask("买google呢", call("validate_idea", idea=idea("GOOGL")))
    only(chat.client, reply, "GOOGL", 30)
    chat.record("买google呢", reply)
    chat.complete(reply)
    third, _ = chat.ask("那买苹果呢", call("validate_idea", idea=idea("AAPL", 7)))
    job = only(chat.client, third, "AAPL", 30)
    assert job["question"] == f"{Q} → 那买苹果呢"


def test_the_same_company_again_is_not_a_swap(chat):
    reply, _ = chat.ask("买英伟达呢", call("validate_idea", idea=idea("NVDA")))
    assert not started(chat.client, reply) and not reply["actions"]


def test_a_swap_after_another_question_is_not_inherited(chat):
    chat.turns.append(dict(question="手续费多少", answer="约 0.05%。", model="m"))
    chat.sync()
    order = dict(kind="order", symbol="xyz:GOOGL", side="buy", usd=20)
    reply, seen = chat.ask("买google呢", call("prepare_action", action=order))
    assert not started(chat.client, reply) and not reply["actions"]
    assert (
        "prepare_action" not in seen.offered[0] and "validate_idea" in seen.offered[0]
    )


@pytest.mark.parametrize(
    "question",
    [
        "买google呢，先别跑",
        "买google呢？不要验证，等我确认",
        "不要换成GOOGL",
        "买google呢，先确认口径",
        "买google呢，过去30天合适吗？",
        "买google呢，过去30天还是90天？",
        "如果只是问问买google呢，别开始验证",
    ],
)
def test_deferred_negated_or_vague_follow_ups_start_nothing(chat, question):
    reply, _ = chat.ask(question, call("validate_idea", idea=idea("GOOGL")))
    assert not started(chat.client, reply) and not reply["actions"]


@pytest.mark.parametrize("who", ["other-session", "other-user"])
def test_no_check_is_inherited_across_sessions_or_users(chat, clients, who):
    a, b = clients
    other = Chat(a if who == "other-session" else b, chat.mp, "another")
    other.turns = list(chat.turns)
    other.version = chat.version if who == "other-session" else 0
    other.sync()
    reply, seen = other.ask("买google呢", call("validate_idea", idea=idea("GOOGL")))
    prompt = seen[0][0].parts[0].content
    assert "latestCheck" not in prompt and not reply["actions"]
    assert not started(other.client, reply)


ORDER = dict(kind="order", symbol="xyz:GOOGL", side="buy", usd=20)
ALERT = ORDER | dict(direction="above", threshold=175, interval=300, lasts="7d")
TASK = dict(kind="task", source="Yahoo Finance", query="GOOGL", interval=3600)


@pytest.mark.parametrize("action", [ORDER, ALERT | dict(kind="alert"), TASK])
@pytest.mark.parametrize(
    "question", ["买google呢", "买google呢，先别跑", "买google呢，改成过去14天"]
)
def test_a_swap_question_creates_no_trade_alert_or_task(chat, action, question):
    reply, seen = chat.ask(question, call("prepare_action", action=action))
    state = op(chat.client)
    assert not reply["approval"] and not state["trades"]
    assert not reply.get("alertForm")
    assert all(i["kind"] == "idea" for i in state["items"])
    if seen:
        assert "prepare_action" not in seen.offered[0]


def test_a_past_buy_question_offers_no_trade(clients, monkeypatch):
    a, _ = clients
    c = Chat(a, monkeypatch)
    order = dict(kind="order", symbol="xyz:NVDA", side="buy", usd=20)
    reply, seen = c.ask(Q, call("prepare_action", action=order))
    assert (
        "prepare_action" not in seen.offered[0] and "validate_idea" in seen.offered[0]
    )
    assert not reply["approval"] and not op(a)["trades"]
    _, seen = c.ask("现在立即买入20美元 xyz:NVDA 永续")
    assert "prepare_action" in seen.offered[0]


def test_an_older_turn_without_cards_still_links_by_question(clients, monkeypatch):
    a, _ = clients
    c = Chat(a, monkeypatch)
    first(monkeypatch)
    reply, _ = c.ask(Q, call("validate_idea", idea=idea("NVDA")))
    c.turns.append(dict(question=Q, answer=reply["answer"], model="m"))
    c.sync()
    c.complete(reply)
    swap, _ = c.ask("google呢", call("validate_idea", idea=idea("GOOGL")))
    only(a, swap, "GOOGL", 30)


def test_repeating_the_swap_reuses_the_running_check(chat):
    for _ in range(2):
        reply, _ = chat.ask("买google呢", call("validate_idea", idea=idea("GOOGL")))
        only(chat.client, reply, "GOOGL", 30)
    assert "没有重复启动" in reply["answer"]
    assert len([i for i in ideas(chat.client) if i["state"] == "active"]) == 1


@pytest.mark.parametrize("window", ["过去0天", "过去1096天"])
def test_a_window_outside_the_bounds_starts_nothing(chat, window):
    reply, seen = chat.ask(f"买google呢，改成{window}")
    assert not started(chat.client, reply) and not reply["actions"]
    assert "1 到 1095 天" in reply["answer"] and not seen
