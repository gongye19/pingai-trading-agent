"""Scripted task readings: the interpreter is a model call, so tests say what it
read. Each reading call takes the next item. A dict is validated as a Reading;
None, or a used-up script, means no valid reading (as after a timeout)."""

from app.conversation import interpreter, task_state


def read(monkeypatch, *readings):
    queue = list(readings)
    calls = []

    async def scripted(latest, earlier, before, draft):
        calls.append(dict(latest=latest, earlier=earlier, before=before, draft=draft))
        item = queue.pop(0) if queue else None
        return None if item is None else interpreter.Reading.model_validate(item)

    monkeypatch.setattr(interpreter, "read", scripted)
    return calls


def strategy(**terms):
    """A new strategy reading with the given terms."""
    return {"act": "new", "task": "strategy", "terms": terms}


def idea(**terms):
    return {"act": "new", "task": "idea", "terms": terms}


CONFIRM = {"act": "confirm", "task": "strategy"}


def stated(question, task="strategy", act="new", **values):
    """A reading whose every quote is the whole request. For tests about what
    happens once terms are read: the server still checks each number against
    the request, so the request must state every term."""
    terms = {}
    for name, v in values.items():
        if name == "symbols":
            terms[name] = [dict(ticker=t, quote=question) for t in v]
        else:
            terms[name] = v | {"quote": question}
    return {"act": act, "task": task, "terms": terms}


BASES = {label: kind for kind, label in task_state.BASES.items()}


def from_plan(question, spec, act="new"):
    """The reading of a request that states every term of this backtest plan."""
    spec = spec if isinstance(spec, dict) else spec.model_dump()
    entry = dict(rule=spec["condition"])
    if spec.get("mode", "dsl") == "dsl":
        entry |= dict(direction=spec["direction"], pct=spec["pct"])
    values = dict(
        symbols=[spec["symbol"]],
        window=dict(days=spec["days"]),
        side=dict(side=spec.get("side", "long")),
        entry=entry,
        amount=dict(value=spec["amount"], unit="usd"),
        capital=dict(usd=spec["capital"]),
        hold=dict(sessions=spec["hold"]),
    )
    if "pct" in entry and isinstance(spec.get("basis"), str):
        values["basis"] = dict(kind=BASES[spec["basis"]])
    return stated(question, "strategy", act, **values)


def from_idea(question, spec, act="new"):
    """The reading of a request that states this idea's symbols and period."""
    return stated(
        question,
        "idea",
        act,
        symbols=list(spec["symbols"]),
        window=dict(days=spec["days"]),
        hypothesis=dict(text=spec["hypothesis"]),
    )
