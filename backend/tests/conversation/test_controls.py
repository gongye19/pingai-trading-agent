"""Monitor controls come from the checked reading; the server finds the jobs
(INT-02 S3b). No database: the workspace's jobs are given."""

import pytest

from app.automation import work
from app.conversation import controls, task_state
from tests.support.readings import control, valid

ETH_ID = "11111111-1111-1111-1111-111111111111"
BTC_ID = "22222222-2222-2222-2222-222222222222"
NVDA_ID = "33333333-3333-3333-3333-333333333333"
JOBS = [
    dict(target=ETH_ID, symbol="ETH", state="active", category="signal"),
    dict(target=BTC_ID, symbol="BTC", state="active", category="signal"),
    dict(target=NVDA_ID, symbol="xyz:NVDA", state="paused", category="tracking"),
]


def checked(question, op, *symbols, **fields):
    return task_state.control_request(
        valid(control(question, op, *symbols, **fields)), question
    )


@pytest.fixture
def jobs(monkeypatch):
    monkeypatch.setattr(work, "monitor_jobs", lambda owner, ended=False: list(JOBS))


@pytest.mark.parametrize(
    "fields,ok",
    [
        (dict(count=2), True),
        (dict(count=3), False),  # Not the number the user wrote.
        (dict(targets=[ETH_ID]), False),  # Not an id in the message.
        (dict(quote="删除所有"), False),  # Not the user's words.
    ],
)
def test_a_control_is_checked_against_the_message(fields, ok):
    found = checked("删除两个 Signals", "delete", category="signal", **fields)
    assert ("unread" not in found) is ok


@pytest.mark.parametrize("act", ["discuss", "defer", "cancel", "confirm", "other"])
def test_only_a_request_asks_for_a_control(act):
    question = "能暂停两个 Signals 吗？"
    reading = control(question, "pause", act=act, count=2)
    assert task_state.control_request(valid(reading), question) is None


def test_an_answer_naming_the_task_asks_for_the_control(jobs):
    """Controls have no draft: naming which task after the server asked (update)
    asks for it as a new request does, and still finds the one job only."""
    found = checked("ETH 那条", "pause", ("ETH", "ETH"), act="update")
    request = controls.resolve("u", found, controls.LIMIT)
    assert request.valid and [j["target"] for j in request.jobs] == [ETH_ID]


def test_a_task_called_it_is_found_only_when_one_matches(monkeypatch):
    """00: "pause it for now" names no asset or id. The only job is found; with
    more, even one already paused, the server asks which one and changes nothing."""
    found = checked("先暂时停掉它", "pause")
    one = [JOBS[0]]
    monkeypatch.setattr(work, "monitor_jobs", lambda owner, ended=False: one)
    request = controls.resolve("u", found, controls.LIMIT)
    assert request.valid and [j["target"] for j in request.jobs] == [ETH_ID]
    monkeypatch.setattr(work, "monitor_jobs", lambda owner, ended=False: list(JOBS))
    request = controls.resolve("u", found, controls.LIMIT)
    assert not request.valid and "尚未操作" in request.answer(True, False)


def test_a_mixed_set_of_ids_and_assets_never_drops_one(jobs):
    """04: the BTC id given beside an ETH-only asset filter is never left out."""
    question = f"删除这 1 个 ETH 提醒：{ETH_ID} 和 {BTC_ID}"
    for extra in (dict(every=True), dict(count=1)):
        found = checked(
            question, "delete", ("ETH", "ETH"), targets=[ETH_ID, BTC_ID], **extra
        )
        assert not controls.resolve("u", found, controls.LIMIT).valid
    question = f"删除 {ETH_ID} 和 {BTC_ID} 的 ETH 提醒"
    both = checked(
        question.replace("的 ETH", "的 ETH 和 BTC"),
        "delete",
        ("ETH", "ETH"),
        ("BTC", "BTC"),
        targets=[ETH_ID, BTC_ID],
    )
    request = controls.resolve("u", both, controls.LIMIT)
    assert request.valid and {j["target"] for j in request.jobs} == {ETH_ID, BTC_ID}


@pytest.mark.parametrize(
    "question,op,symbols,fields,expected",
    [
        ("暂停 ETH 信号", "pause", [("ETH", "ETH")], dict(category="signal"), [ETH_ID]),
        ("暂停 NVDA 的 Tracking", "pause", [("NVDA", "NVDA")], {}, None),  # Paused.
        ("恢复 NVDA 的 Tracking", "resume", [("NVDA", "NVDA")], {}, [NVDA_ID]),
        ("恢复 ETH 信号", "resume", [("ETH", "ETH")], {}, None),  # Not paused.
        (
            "删掉 ETH 的 Tracking",
            "delete",
            [("ETH", "ETH")],
            dict(category="tracking"),
            None,
        ),
        (
            "删除全部 Signals",
            "delete",
            [],
            dict(category="signal", every=True),
            [ETH_ID, BTC_ID],
        ),
        ("删除 Signals", "delete", [], dict(category="signal"), None),  # Two, not one.
        ("删除 SOL 提醒", "delete", [("SOL", "SOL")], {}, None),
    ],
)
def test_the_server_finds_exactly_the_named_jobs(
    jobs, question, op, symbols, fields, expected
):
    request = controls.resolve("u", checked(question, op, *symbols, **fields), 4)
    assert request.valid is bool(expected)
    if expected:
        assert [j["target"] for j in request.jobs] == expected


@pytest.mark.parametrize(
    "written,ok",
    [
        (ETH_ID, True),
        (ETH_ID.upper(), True),
        (f"{ETH_ID}，{BTC_ID}", True),
        ("b" + ETH_ID, False),
        (ETH_ID + "f", False),
        (ETH_ID + "-0", False),
    ],
)
def test_a_task_id_is_a_whole_one_the_user_wrote(written, ok):
    """04: an id cut from the middle of a longer token is not the user's."""
    question = f"暂停 {written}"
    found = checked(question, "pause", targets=[ETH_ID])
    assert ("unread" not in found) is ok
