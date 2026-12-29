import asyncio

import pytest

from app.automation import work
from app.conversation import agent, interpreter, streaming
from tests.support.models import trading
from tests.support.readings import control, read, valid
from tests.support.streaming import streamed, tool

ETH_ID = "11111111-1111-1111-1111-111111111111"


@pytest.fixture(autouse=True)
def ordinary(monkeypatch):
    """Each message reads as an ordinary question about no task. The first word
    of a live answer waits for this reading (INT-02 S3b)."""

    async def reading(*args):
        return valid(dict(act="other"))

    monkeypatch.setattr(interpreter, "read", reading)


def ask(out):
    return asyncio.run(
        agent.ask(
            "Explain volatility",
            [],
            owner="u",
            session="s",
            events=streaming.answer_text(out.append),
        )
    )


def test_protocol_split_and_unmarked_text(monkeypatch):
    out = []
    streamed(monkeypatch, [" [[", "answer", "]]", "\n", "Risk ", "and return."])
    done = ask(out)
    assert out == ["Risk ", "and return."]
    assert done.answer == "".join(out)
    streamed(monkeypatch, ["Normal", " legacy response."])
    assert ask([]).answer == "Normal legacy response."


def test_read_only_commitment_blocks_late_action(monkeypatch):
    runs, sent, _ = trading(monkeypatch)
    streamed(
        monkeypatch,
        [
            "[[answer]]\nInformation.",
            tool(
                "prepare_action",
                action=dict(kind="order", symbol="ETH", side="buy", usd=20),
            ),
        ],
    )
    out = []
    done = ask(out)
    assert not runs.rows and not sent and not done.actions and not done.approval
    assert done.answer == agent.NOTHING[1]


def test_marker_alone_also_commits(monkeypatch):
    runs, sent, _ = trading(monkeypatch)
    streamed(
        monkeypatch,
        [
            "[[answer]]",
            tool(
                "prepare_action",
                action=dict(kind="order", symbol="ETH", side="buy", usd=20),
            ),
        ],
    )
    out = []
    done = ask(out)
    assert not runs.rows and not sent and not done.actions and not done.approval
    assert not out and done.answer == agent.NOTHING[1]


def test_rejected_action_cannot_reopen_text_channel(monkeypatch):
    trading(monkeypatch)
    streamed(
        monkeypatch,
        [tool("prepare_action", action={"kind": "order"})],
        ["[[answer]]\n", "Order filled."],
    )
    out = []
    done = ask(out)
    assert not out and done.answer == agent.NOTHING[1]


def test_invalid_frame_never_streams_and_receipts_require_server(monkeypatch):
    for chunks in [["已", "成", "交。"], ["Order ", "fill", "ed."], ["已**下", "单**"]]:
        out = []
        streamed(monkeypatch, ["[[answer]]\n", *chunks])
        assert ask(out).answer == agent.NOTHING[1]
        assert chunks[-1] not in out
    for invalid in [" ", ".", "x", ""]:
        out = []
        streamed(monkeypatch, ["[[answer]]", invalid + "Incorrect delimiter."])
        assert ask(out).answer.endswith("Incorrect delimiter.")
        assert not out


def test_status_fragments_wait_for_the_definition(monkeypatch):
    out = []
    streamed(monkeypatch, ["[[answer]]\n", "已", "全", "部", "成交。"])
    assert ask(out).answer == agent.NOTHING[1] and not out
    for example in [
        "“已成交”表示订单已经完成撮合。",
        "Order filled means that the trade matched.",
    ]:
        streamed(monkeypatch, ["[[answer]]\n", *example])
        out = []
        assert ask(out).answer == example == "".join(out)


def test_general_order_terms_stream_like_the_final_answer(monkeypatch):
    for chunks in [
        ["A limit order is placed at your price and filled when the market is there."],
        ["A market ord", "er is exec", "uted now. ", "An order is ", "filled later."],
        ["Once a stop-loss order is **filled**, the position is closed."],
    ]:
        out = []
        streamed(monkeypatch, ["[[answer]]\n", *chunks])
        done = ask(out)
        assert done.answer == "".join(chunks) == "".join(out)


def test_specific_or_past_order_receipts_still_stop(monkeypatch):
    for text in [
        "Your order is filled.",
        "The order is placed.",
        "A buy order was placed.",
        "An order has been filled.",
        "This is a limit order. Order filled.",
    ]:
        out = []
        streamed(monkeypatch, ["[[answer]]\n", *text])
        assert ask(out).answer == agent.NOTHING[1]
        assert "filled" not in "".join(out) and "placed" not in "".join(out)


@pytest.mark.parametrize(
    "reading",
    [
        control("Explain volatility", "delete", quote="Explain"),
        control("Explain volatility", "delete", act="cancel", quote="Explain"),
        None,
        # 00: postponing or dropping an alert, order or search with none being set
        # up can only mean one that exists; the server asks which control is meant.
        dict(act="defer", task="alert"),
        dict(act="cancel", task="news"),
    ],
    ids=["control", "control-cancelled", "unread", "existing-defer", "existing-cancel"],
)
def test_a_control_or_unread_message_streams_no_model_words(monkeypatch, reading):
    """The model's words never stream before the reading: about controls only the
    server answers, and an unread message cannot be checked."""
    read(monkeypatch, reading)
    monkeypatch.setattr(work, "monitor_jobs", lambda owner, ended=False: [])
    streamed(monkeypatch, ["[[answer]]\n", "Deleted ", "the ETH alert."])
    out = []
    done = ask(out)
    assert out == [] and not done.actions
    if reading:
        assert "Deleted" not in done.answer and "Nothing changed" in done.answer


def test_a_control_the_model_tried_asks_and_never_says_none_was_asked(monkeypatch):
    """00: the reading missed a control the model tried. The server cannot confirm
    one, so it asks for the operation and task instead of saying none was asked."""
    from app.conversation import task_text

    streamed(
        monkeypatch,
        [tool("prepare_action", action=dict(kind="pause", target=ETH_ID))],
        ["[[answer]]\n", "Paused it."],
    )
    out = []
    done = ask(out)
    assert not done.actions and not done.approval and out == []
    assert done.answer == task_text.CONTROL_UNSURE[1]
    assert "does not ask" not in done.answer
