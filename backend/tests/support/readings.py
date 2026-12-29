"""Scripted task readings: the interpreter is a model call, so tests say what it
read. Each reading call takes the next item. A dict is validated as a Reading;
None, or a used-up script, means no valid reading (as after a timeout)."""

from app.conversation import interpreter, task_state


def valid(item):
    """A scripted reading. The market type is a required field; a script that
    leaves it out reads as a message that names no market (INT-02 S3a.1). A test
    of a reading without the field calls Reading.model_validate itself."""
    return interpreter.Reading.model_validate({"market": "unstated"} | item)


def read(monkeypatch, *readings):
    queue = list(readings)
    calls = []

    async def scripted(latest, earlier, before, draft):
        calls.append(dict(latest=latest, earlier=earlier, before=before, draft=draft))
        item = queue.pop(0) if queue else None
        return None if item is None else valid(item)

    monkeypatch.setattr(interpreter, "read", scripted)
    return calls


def by_question(monkeypatch, readings):
    """Scripted readings keyed by the user's message, for conversations whose turns
    go through HTTP. A message that is not listed has no valid reading."""
    calls = []

    async def scripted(latest, earlier, before, draft):
        calls.append(dict(latest=latest, earlier=earlier, before=before, draft=draft))
        item = readings.get(latest)
        return None if item is None else valid(item)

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


def from_action(question, action, act="new", **extra):
    """The reading of a request that states every term of this alert proposal: a
    conditional order when it has a side, else an alert that only notifies. The
    cadence counts as stated only when the action sets its interval."""
    if isinstance(action, dict):
        a, given = action, set(action)
    else:
        a, given = action.model_dump(exclude_none=True), action.model_fields_set
    trigger = dict(price=a["threshold"])
    if a.get("direction"):
        trigger["direction"] = a["direction"]
        trigger["direction_quote"] = question
    if a.get("basis", "price") != "price":
        trigger["basis"] = a["basis"]
    values = dict(symbols=[a["symbol"]], trigger=trigger)
    if a.get("side"):
        values["trade"] = dict(side=a["side"])
        if a.get("usd") is not None:
            values["amount"] = dict(value=a["usd"], unit="usd")
        elif a.get("quantity") is not None:
            values["amount"] = dict(value=a["quantity"], unit="quantity")
    if a.get("leverage") is not None:
        values["leverage"] = dict(times=a["leverage"])
    if a.get("cross") is not None:
        values["margin"] = dict(mode="cross" if a["cross"] else "isolated")
    if a.get("reduce") is not None:
        values["reduce"] = dict(only=a["reduce"])
    if a.get("lasts"):
        values["lasts"] = dict(period=a["lasts"])
    if "interval" in given:
        values["cadence"] = dict(seconds=a.get("interval", 300))
    task = "tracking" if a.get("side") else "alert"
    return stated(question, task, act, **(values | extra))


def from_news(question, action, act="new", **extra):
    """The reading of a request that states every term of this scheduled search:
    its query, source and interval or daily time. Every quote is the question."""
    a = action if isinstance(action, dict) else action.model_dump(exclude_none=True)
    values = dict(search=dict(query=a["query"]), source=dict(name=a["source"]))
    if a.get("dailyAt"):
        values["daily"] = dict(at=a["dailyAt"])
    else:
        values["cadence"] = dict(seconds=a.get("interval", 300))
    return stated(question, "news", act, **(values | extra))


def control(question, op, *symbols, act="new", **fields):
    """A monitor control as read from the question: the operation and filters,
    with the assets as (ticker, quote) pairs (INT-02 S3b)."""
    terms = dict(control=dict(op=op, quote=fields.pop("quote", question), **fields))
    if symbols:
        terms["symbols"] = [dict(ticker=t, quote=q) for t, q in symbols]
    return dict(act=act, task="control", terms=terms)
