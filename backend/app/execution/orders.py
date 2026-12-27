"""Testnet-only two-phase requests. An ambiguous response is never resubmitted.

A person approves each request in a dialog, or approved the tracked task or strategy
that places it automatically when it fires.
"""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from uuid import uuid4

from psycopg.types.json import Jsonb

from app import public_access
from app.automation import work
from app.contracts import Action
from app.database import connect
from app.errors import AddressRequired, Conflict, Problem, SigningRequired
from app.execution import testnet, tracking
from app.execution.account_controls import binding
from app.market import markets


def bound(db, owner):
    public_access.require_accounts()
    row = db.execute(
        "SELECT address FROM testnet_accounts WHERE owner=%s", (owner,)
    ).fetchone()
    if not row:
        raise AddressRequired()
    return row["address"]


def address(owner):
    """The bound public Testnet address, or None."""
    public_access.require_accounts()
    with connect() as db:
        row = db.execute(
            "SELECT address FROM testnet_accounts WHERE owner=%s", (owner,)
        ).fetchone()
    return row and row["address"]


def reviewed_account(spec, current):
    """A Testnet strategy acts only for the account it was reviewed with. Strategies
    saved before the account was recorded carry no `account` key."""
    if "account" in spec and spec["account"] != (current and current.lower()):
        raise Conflict("The Testnet account changed after this review. Review again.")


def reviewed_agent(spec, current: str | None):
    if spec.get("agentId") != current:
        raise Conflict("The Testnet agent changed after this review. Review again.")


def require_signing(owner, account, review=None):
    if not account:
        raise AddressRequired()
    cfg = testnet.credentials(owner, account)
    if cfg and review is not None:
        reviewed_agent(review, testnet.agent_id(cfg))
    if not testnet.signing_allowed(cfg, account):
        raise SigningRequired()


def tracking_review(owner, spec):
    """Only public identifiers are frozen with the review. Never signs or writes."""
    public_access.require_accounts()
    row = tracking.market(spec)
    address = spec.get("account")
    cfg = testnet.credentials(owner, address) if address else None
    reviewed_agent(spec, testnet.agent_id(cfg))
    tracking.review(spec, row, cfg, testnet.MIN_ORDER_USD, testnet.MAX_ORDER_USD)
    snapshot = dict(symbol=row["coin"], szDecimals=row["szDecimals"])
    if address:
        with connect() as db:
            snapshot["bindingId"] = str(binding(db, owner, address)["binding_id"])
        snapshot["signer"] = tracking.signer(cfg)
    return snapshot


def verify_tracking(owner, spec):
    for key, value in tracking_review(owner, spec).items():
        if spec.get(key) != value:
            raise Conflict("Testnet binding or instrument changed. Review again.")


def check_activation(owner, row):
    """Verify before scheduling an automatic action, as well as before submission."""
    spec = row["spec"]
    if row["kind"] == "strategy" and spec.get("executionMode") == "testnet":
        current = address(owner)
        reviewed_account(spec, current)
        if spec.get("account"):  # Legacy unbound observations can never submit.
            require_signing(owner, current, spec)
    elif row["kind"] == "alert" and spec.get("side"):
        if "account" not in spec:
            raise Conflict("Legacy order alert. Create and review a new alert.")
        current = address(owner)
        reviewed_account(spec, current)
        require_signing(owner, current, spec)
        if tracking.extended(spec):
            verify_tracking(owner, spec)


def bind(owner, address):
    """Store or clear the public Testnet address. It never grants signing authority."""
    public_access.require_accounts()
    with connect() as db:
        # A real change cascades to the managed agent. Reconnecting the same
        # address must not silently erase its authorization.
        db.execute(
            "DELETE FROM testnet_accounts WHERE owner=%s "
            "AND address IS DISTINCT FROM %s",
            (owner, address and address.lower()),
        )
        if address:
            # A competing bind can insert after the DELETE. Only an identical
            # address is a successful retry; never overwrite the winner.
            saved = db.execute(
                "INSERT INTO testnet_accounts(owner,address) VALUES(%s,%s) "
                "ON CONFLICT(owner) DO UPDATE SET address=EXCLUDED.address "
                "WHERE testnet_accounts.address=EXCLUDED.address RETURNING address",
                (owner, address.lower()),
            ).fetchone()
            if not saved:
                raise Conflict("Testnet account changed. Refresh before connecting.")
        work.event(
            db,
            owner,
            owner,
            "account",
            "Testnet address connected" if address else "Testnet disconnected",
        )


def positions(db, owner, address, jobs):
    """Cash flows from this strategy's Testnet fills only, never other wallet trades."""
    indexed = {j["id"]: j for j in jobs if j["kind"] == "strategy"}
    if not address or not indexed:
        return {}
    rows = db.execute(
        """SELECT strategy_id,draft,receipt,state,created
        FROM trade_requests WHERE owner=%s AND address=%s AND strategy_id=ANY(%s)
        ORDER BY created""",
        (owner, address, list(indexed)),
    ).fetchall()
    balances = {}
    filled = set()
    for row in rows:
        key = row["strategy_id"]
        job = indexed[key]
        entry = 1 if job["spec"].get("side", "long") == "long" else -1
        data = balances.setdefault(
            key, dict(quantity=D(0), cash=D(0), due=D(0), busy=False)
        )
        if row["state"] in (
            "submitting",
            "unknown",
            "resting",
            "partial",
            "open",
            "triggered",
        ):
            data["busy"] = True
        rec = row["receipt"]
        if not rec.get("avgPx"):
            continue
        sign = 1 if row["draft"]["side"] == "buy" else -1
        q = D(rec["totalSz"]) * sign
        if q:
            filled.add(key)
        data["quantity"] += q
        data["cash"] -= q * D(rec["avgPx"])
        # Exits always count; entries count once their holding period has passed.
        if sign != entry or row["created"] + timedelta(
            days=job["spec"]["hold"]
        ) <= datetime.now(UTC):
            data["due"] += q
    for key, data in balances.items():
        price = indexed[key]["result"].get("price")
        data["net"] = (
            str(data["cash"] + data["quantity"] * D(price))
            if price and key in filled
            else None
        )
        for field in ("quantity", "cash", "due"):
            data[field] = str(data[field])
    return balances


def check_signal(db, job, address, side, symbol, agent_id):
    spec = job["spec"]
    if spec.get("executionMode") == "simulation":
        raise Conflict("Simulation only. No exchange orders are allowed.")
    reviewed_account(spec, address)
    reviewed_agent(spec, agent_id)
    r = job["result"]
    if (
        job["kind"] != "strategy"
        or job["state"] != "active"
        or job["error"]
        or symbol != spec["symbol"]
        or not r.get("price")
        or datetime.now(UTC) - job["updated"] > timedelta(minutes=10)
    ):
        raise Conflict("Strategy inactive or stale")
    balance = positions(db, job["owner"], address, [job]).get(job["id"], {})
    if balance.get("busy"):
        raise Conflict("Reconcile prior orders first")
    long = spec.get("side", "long") == "long"
    if side != ("buy" if long else "sell"):
        due = D(balance.get("due", "0")) * (1 if long else -1)
        if due <= 0 or due > abs(D(balance.get("quantity", "0"))):
            raise Conflict("No verified Testnet exit due")
        return "exit:" + datetime.now(UTC).date().isoformat(), due
    price = D(r["price"])
    funded = (
        D(str(spec["capital"])) + D(balance.get("cash", "0")) >= D(str(spec["amount"]))
        if long
        # A short's open exposure plus the next entry stays within its capital.
        else abs(D(balance.get("quantity", "0"))) * price + D(str(spec["amount"]))
        <= D(str(spec["capital"]))
    )
    if (
        not r.get("canEnter")
        or r.get("last") != (datetime.now(UTC).date() - timedelta(days=1)).isoformat()
        or not funded
    ):
        raise Conflict("No funded entry for the most recent close")
    return r["last"], None


def draft_for(address, a, quantity=None):
    """The exact exchange request a person reviews; the client never edits it."""
    if a.kind == "twap_cancel":
        return testnet.build_twap_cancel(a.symbol, a.market, a.twapId)
    if a.kind == "cancel":
        return testnet.build_cancel(address, a.oid, a.symbol, a.market)
    if a.kind == "cancel_all":
        return testnet.build_cancel_all(address, a.symbol)
    if a.kind == "close":
        return testnet.build_close(address, a.symbol)
    if a.kind == "tpsl":
        return testnet.build_tpsl(address, a.symbol, a.tpsl, a.trigger)
    if a.kind == "modify":
        return testnet.build_modify(address, a.oid, a.symbol, a.limit, a.usd)
    if a.kind == "leverage":
        return testnet.build_leverage(a.symbol, a.leverage, a.cross)
    if a.kind not in ("order", "twap"):
        raise testnet.Refused("Unsupported Testnet action")
    return testnet.build_order(
        a.symbol,
        a.side,
        a.usd,
        a.limit,
        quantity,
        a.reduce,
        market=a.market,
        post_only=a.postOnly,
        minutes=a.minutes,
        randomize=bool(a.randomize),
    )


def active_twap(db, owner, address, d):
    """Lock the original so two separate cancellation reviews cannot both submit."""
    rows = db.execute(
        """SELECT id FROM trade_requests WHERE owner=%s AND address=%s
        AND state='twap_active' AND draft->>'action'='twap'
        AND draft->>'symbol'=%s AND draft->>'market'=%s AND draft->>'asset'=%s
        AND receipt->>'twapId'=%s FOR UPDATE""",
        (owner, address, d["symbol"], d["market"], str(d["asset"]), d["twapId"]),
    ).fetchall()
    if len(rows) != 1:
        raise Conflict("No matching active workspace TWAP")
    if db.execute(
        """SELECT 1 FROM trade_requests WHERE owner=%s AND address=%s
        AND draft->>'action'='twap_cancel' AND draft->>'twapId'=%s
        AND state IN ('submitting','unknown','cancelled')""",
        (owner, address, d["twapId"]),
    ).fetchone():
        raise Conflict("TWAP cancellation already submitted")
    return rows[0]["id"]


def prepare(owner, action, session=None, alert=None, minutes=2, retry=True):
    """A reviewable Testnet request. `retry=False` (automatic strategy orders) keeps
    a refused signal refused, so a deterministic refusal is not resent every run."""
    trigger = f"alert:{alert['id']}" if alert else None
    with connect() as db:
        address = bound(db, owner)
        if (
            trigger
            and db.execute(
                "SELECT 1 FROM trade_requests WHERE owner=%s AND trigger_id=%s",
                (owner, trigger),
            ).fetchone()
        ):
            raise Conflict("This trigger already placed an order")
    authority = testnet.review_authority(owner, address)
    if alert:
        reviewed_agent(alert["spec"], authority.get("agentId"))
    tracked = alert["spec"] if alert and tracking.extended(alert["spec"]) else None
    strategy = None if tracked else action.strategy
    quantity = None
    if strategy:
        with connect() as db:
            job = work.item(db, owner, strategy)
            if (
                action.kind != "order"
                or action.limit
                or action.usd != job["spec"].get("amount")
            ):
                raise Conflict("Use the published order configuration")
            trigger, quantity = check_signal(
                db, job, address, action.side, action.symbol, authority.get("agentId")
            )
        # Shorts open with a sell and close with a reduce-only buy.
        long = job["spec"].get("side", "long") == "long"
        entry = action.side == ("buy" if long else "sell")
        action = action.model_copy(update={"reduce": not entry})
    try:
        if tracked:
            reviewed_account(tracked, address)
            require_signing(owner, address, tracked)
            verify_tracking(owner, tracked)
            draft = (
                testnet.build_order(
                    tracked["symbol"],
                    tracked["side"],
                    tracked.get("usd"),
                    reduce=tracked.get("reduce"),
                    tracked=tracked,
                )
                | authority
            )
        else:
            draft = draft_for(address, action, quantity) | authority
    except testnet.Refused as exc:
        # Market data outages are not refusals: the next run simply tries again.
        if strategy and not retry:
            not_sent(owner, strategy, trigger, action, exc.detail)
        raise
    with connect() as db:
        key = uuid4()
        if alert:
            current = work.current_alert(db, alert)
            if current["spec"] != alert["spec"] or work.expired(current):
                raise Conflict("Tracking authorization changed")
        if not tracked and action.kind == "twap_cancel":
            active_twap(db, owner, address, draft)
        if strategy:
            # Expired reviews and refused requests sent nothing, so the same
            # signal may be reviewed again. Anything submitted keeps its trigger.
            db.execute(
                """UPDATE trade_requests SET trigger_id=NULL,
                state=CASE WHEN state='review' THEN 'expired' ELSE state END
                WHERE strategy_id=%s AND owner=%s AND trigger_id=%s AND
                ((state='rejected' AND %s) OR (state='review' AND expires<=now()))""",
                (strategy, owner, trigger, retry),
            )
        row = db.execute(
            """INSERT INTO trade_requests(id,owner,address,draft,
            session_id,strategy_id,trigger_id,expires)
            VALUES (%s,%s,%s,%s,%s,%s,%s,now()+make_interval(mins => %s))
            ON CONFLICT DO NOTHING RETURNING *""",
            (key, owner, address, Jsonb(draft), session, strategy, trigger, minutes),
        ).fetchone()
        if not row:
            raise Conflict("Strategy signal already reviewed")
        work.event(db, owner, key, "trade", "Testnet · review", draft)
    return public(row)


def not_sent(owner, strategy, signal, action, reason):
    """An automatic order the exchange rules refuse to build, such as one that rounds
    below the minimum, is shown once per signal. Nothing is sent or resized. The
    reason is ours (testnet.Refused), so it is safe to show in the title."""
    work.event_once(
        owner,
        strategy,
        "strategy",
        f"Testnet · order not sent · {reason}",
        dict(signal=signal, side=action.side, usd=action.usd, reason=reason),
        f"not-sent:{signal}",
    )


def triggered(job, result, title, detail):
    """A tracked task fired: place the order the person approved, once per trigger."""
    spec = job["spec"]
    action = (
        None
        if tracking.extended(spec)
        else Action(
            kind="order",
            symbol=spec["symbol"],
            side=spec["side"],
            usd=spec["usd"],
            reduce=spec.get("reduce"),
        )
    )
    card = None
    try:
        # One trigger per task: a retried run can never place a second order.
        card = prepare(job["owner"], action, job["session_id"], job)
        done = process(job["owner"], card["id"], True, alert=job)
    except Problem as exc:
        if card:  # Built but never sent, for example because signing is off.
            with connect() as db:
                db.execute(
                    """UPDATE trade_requests SET state='rejected',updated=now(),
                    receipt=%s WHERE id=%s AND state='review'""",
                    (Jsonb({"reason": exc.detail}), card["id"]),
                )
        return f"{title} · order not placed: {exc.detail}", detail
    reason = done["result"].get("reason")
    state = done["state"] + (f": {reason}" if reason else "")
    return f"{title} · Testnet order {state}", detail | {"trade": str(done["id"])}


def follow(job):
    """An approved Testnet strategy places the order for each new signal itself.

    Pre-submission refusals (no signal, already placed, reconciling) are normal and
    silent. An order the exchange rules refuse to build is shown once per signal by
    not_sent(); anything sent to the exchange is recorded by process(). Each signal gets
    one automatic attempt: a refusal, such as revoked agent authority, waits for the
    next signal or a person's review instead of repeating every run. Only the
    account the strategy was reviewed for may trade: strategies saved before the
    account was recorded, or previewed with none bound, observe without orders.
    """
    spec = job["spec"]
    if (
        job["kind"] != "strategy"
        or spec.get("executionMode") != "testnet"
        or not markets.venue(spec["symbol"])
    ):
        return []
    with connect() as db:
        wallet = db.execute(
            "SELECT address FROM testnet_accounts WHERE owner=%s", (job["owner"],)
        ).fetchone()
    if not wallet or spec.get("account") != wallet["address"]:
        return []
    cfg = testnet.credentials(job["owner"], wallet["address"])
    if not cfg or spec.get("agentId") != testnet.agent_id(cfg):
        return []
    long = spec.get("side", "long") == "long"
    placed = []
    for side in ("buy", "sell") if long else ("sell", "buy"):
        action = Action(
            kind="order",
            symbol=spec["symbol"],
            side=side,
            usd=spec["amount"],
            strategy=job["id"],
        )
        try:
            card = prepare(job["owner"], action, job["session_id"], retry=False)
        except Problem:
            continue
        placed.append(process(job["owner"], card["id"], True))
    return placed


def supersede_review(db, owner, key):
    """Invalidate the card too, including confirmation via the order endpoint."""
    row = db.execute(
        """UPDATE trade_requests SET state='rejected',updated=now(),receipt=%s
        WHERE owner=%s AND id=%s AND state='review' RETURNING id""",
        (Jsonb({"reason": "Superseded by a new chat message"}), owner, key),
    ).fetchone()
    if row:
        work.event(db, owner, key, "trade", "Testnet · superseded")


def decline(owner, key):
    """The person said no in the dialog: nothing was sent, and nothing will be."""
    with connect() as db:
        db.execute(
            """UPDATE trade_requests SET state='rejected',updated=now(),
            receipt=%s WHERE owner=%s AND id=%s AND state='review'""",
            (Jsonb({"reason": "Declined in review"}), owner, key),
        )
        work.event(db, owner, key, "trade", "Testnet · declined")


def public(row):
    return dict(
        id=row["id"],
        kind="trade",
        state=row["state"],
        spec=row["draft"],
        result=row["receipt"],
        address=row["address"],
        expires=row["expires"],
        strategy=row["strategy_id"],
    )


@contextmanager
def live_tracking(job, row):
    # Lock only the actual venue write. Pause/delete can win during preflight
    # or between the non-atomic leverage update and the order.
    with connect() as db:
        try:
            current = work.current_alert(db, job)
            spec = current["spec"]
            if spec != job["spec"] or work.expired(current):
                raise Conflict("Tracking authorization changed or expired")
            if row["draft"].get("tracking"):
                account = binding(db, job["owner"], row["address"])
                cfg = testnet.credentials(job["owner"], row["address"])
                if (
                    str(account["binding_id"]) != spec["bindingId"]
                    or not cfg
                    or tracking.signer(cfg) != spec["signer"]
                    or testnet.agent_id(cfg) != spec.get("agentId")
                    or row["expires"] <= datetime.now(UTC)
                    or not db.execute(
                        "SELECT 1 FROM trade_requests WHERE id=%s AND owner=%s "
                        "AND state='submitting' AND receipt=%s FOR UPDATE",
                        (row["id"], job["owner"], Jsonb(row["receipt"])),
                    ).fetchone()
                ):
                    raise Conflict("Testnet approval or signing changed")
                if tracking.in_flight(db, row):
                    raise Conflict("Unfinished order or TWAP on this contract")
        except Problem as exc:
            raise testnet.Refused(exc.detail) from exc
        yield


def submit_tracking(row, job):
    d = row["draft"]
    if d.get("tracking") and "leverage" in d:
        change = testnet.configure_tracking(row, live_tracking(job, row))
        if change in ("rejected", "unknown"):
            return change, tracking.no_order(change)
        # From here, even a crash leaves evidence that settings may have changed.
        checkpoint = {"leverageStatus": change}
        with connect() as db:
            if not db.execute(
                "UPDATE trade_requests SET receipt=%s,updated=now() WHERE id=%s "
                "AND owner=%s AND state='submitting' AND receipt=%s RETURNING id",
                (Jsonb(checkpoint), row["id"], job["owner"], Jsonb(row["receipt"])),
            ).fetchone():
                raise testnet.Refused("Submission interrupted. Check leverage.")
        row["receipt"] = checkpoint
    return testnet.submit(row, guard=live_tracking(job, row))


def process(owner, key, confirm, *, alert=None, recover=False):
    parent = None
    with connect() as db:
        row = work.require(
            db.execute(
                """SELECT *,expires<=now() AS expired FROM trade_requests
            WHERE owner=%s AND id=%s FOR UPDATE""",
                (owner, key),
            ).fetchone()
        )
        if bound(db, owner) != row["address"]:
            raise Conflict("Account changed")
        if confirm:
            if row["state"] != "review":
                return public(row)
            if row["expired"]:
                raise Conflict("Review expired. Request a new order.")
            d = row["draft"]
            if (row["trigger_id"] or "").startswith("alert:"):
                if not alert or row["trigger_id"] != f"alert:{alert['id']}":
                    raise Conflict("Tracking authorization no longer valid")
                current = work.current_alert(db, alert)
                reviewed_agent(current["spec"], d.get("agentId"))
                if (
                    work.expired(current)
                    or current["spec"].get("account") != row["address"]
                ):
                    raise Conflict("Tracking authorization no longer valid")
            if row["strategy_id"]:
                job = work.item(db, owner, row["strategy_id"], True)
                trigger, qty = check_signal(
                    db, job, row["address"], d["side"], d["symbol"], d.get("agentId")
                )
                if trigger != row["trigger_id"] or (qty and qty != D(d["quantity"])):
                    raise Conflict("Strategy signal no longer active")
            cfg = testnet.credentials(owner, row["address"])
            if not cfg:
                raise SigningRequired()
            reviewed_agent(d, testnet.agent_id(cfg))
            if d["action"] == "twap_cancel":
                parent = active_twap(db, owner, row["address"], d)
            db.execute(
                "UPDATE trade_requests SET "
                "state='submitting',updated=now() WHERE id=%s",
                (key,),
            )
            work.event(db, owner, key, "trade", "Testnet · confirmed")
        elif row["receipt"].get("orderSent") is False:
            # Unknown leverage is never an unknown order. There is no cloid to poll.
            return public(row)
        elif row["state"] == "twap_active":
            row["accepted_at"] = work.twap_accepted_at(db, owner, key)
        elif row["state"] == "submitting" and not recover:
            # Only the worker may recover a stalled submission after its grace period.
            return public(row)
        elif row["state"] in (
            "review",
            "rejected",
            "expired",
            "applied",
            "cancel_incomplete",
        ):
            return public(row)
    try:
        if confirm and alert:
            status, receipt = submit_tracking(row, alert)
        elif tracking.before_order(row):  # Recovered after a crash.
            status, receipt = "unknown", tracking.no_order("unknown")
        else:
            status, receipt = testnet.submit(row) if confirm else testnet.reconcile(row)
    except testnet.Refused as exc:
        status, receipt = "rejected", {"reason": str(exc)}
    except Exception:
        status, receipt = "unknown", row["receipt"]
        if tracking.before_order(row):
            receipt = tracking.no_order("unknown")
    receipt = tracking.with_leverage(status, receipt, row["receipt"])
    with connect() as db:
        current = db.execute(
            "SELECT * FROM trade_requests WHERE id=%s AND owner=%s FOR UPDATE",
            (key, owner),
        ).fetchone()
        if (
            current["state"] != ("submitting" if confirm else row["state"])
            or current["receipt"] != row["receipt"]
            or (current["state"] == status and current["receipt"] == receipt)
        ):
            return public(current)
        # Rows saved before reconcile normalised the spelling may still say canceled.
        if (
            current["state"]
            in (
                "filled",
                "cancelled",
                "canceled",
            )
            and status != current["state"]
        ):
            return public(current)
        fresh = db.execute(
            "UPDATE trade_requests SET "
            "state=%s,receipt=%s,updated=now() WHERE id=%s RETURNING *",
            (status, Jsonb(receipt), key),
        ).fetchone()
        if parent and status == "cancelled":
            db.execute(
                """UPDATE trade_requests SET state='cancelled',updated=now()
                WHERE id=%s AND owner=%s AND state='twap_active'""",
                (parent, owner),
            )
        # Adding individual fills to an already confirmed execution is not a
        # second execution. Keep the receipt but do not duplicate the activity.
        if status != "filled" or current["state"] != "filled":
            source = {"symbol": row["draft"]["symbol"]}
            if row["strategy_id"]:
                source["strategy"] = str(row["strategy_id"])
            if (row["trigger_id"] or "").startswith("alert:"):
                source["alert"] = row["trigger_id"].removeprefix("alert:")
            work.trade_event(db, owner, key, status, receipt, source)
        return public(fresh)


def due_reconciliation():
    if public_access.research_only():
        return
    with connect() as db:
        row = db.execute("""UPDATE trade_requests SET updated=now() WHERE id=(
            SELECT id FROM trade_requests
            WHERE (state IN ('submitting','unknown','resting',
                              'partial','open','triggered','twap_active')
                 OR (state='filled' AND NOT receipt ? 'fills'))
            AND (receipt->>'orderSent') IS DISTINCT FROM 'false'
            AND NOT (state='unknown' AND draft->>'action' IN ('twap','twap_cancel'))
            AND EXISTS (SELECT 1 FROM testnet_accounts a WHERE
                 a.owner=trade_requests.owner AND a.address=trade_requests.address)
            AND updated < now() - CASE
                WHEN created < now()-interval '1 day' THEN interval '5 minutes'
                WHEN state <> 'submitting' AND created > now()-interval '1 minute'
                    THEN interval '5 seconds'
                ELSE interval '30 seconds' END
            ORDER BY updated LIMIT 1 FOR UPDATE SKIP LOCKED)
            RETURNING id,owner""").fetchone()
    if row:
        process(row["owner"], row["id"], False, recover=True)


def receipts(owner, session, key=None):
    """Use the last order event, since polling also changes updated."""
    if public_access.research_only():
        return []
    with connect() as db:
        rows = db.execute(
            """SELECT id,draft,state,receipt,strategy_id,trigger_id,created,
            expires<=now() AS expired FROM trade_requests t
            WHERE owner=%s AND session_id IS NOT DISTINCT FROM %s
            AND (%s::uuid IS NULL OR id=%s)
            ORDER BY created DESC LIMIT 6""",
            (owner, session, key, key),
        ).fetchall()
        stamps = work.latest_trade_events(db, owner, [r["id"] for r in rows])
    result = []
    for row in rows:
        d, r = row["draft"], row["receipt"]
        state = row["state"]
        if state == "review" and row["expired"]:
            state = "expired"
        title = ["Testnet", d.get("symbol"), d.get("side") or d.get("action")]
        if r.get("totalSz"):
            title += [
                str(r["totalSz"]),
                "@ " + str(r["avgPx"]) if r.get("avgPx") else "",
            ]
        result.append(
            dict(
                id=str(row["id"]),
                kind="trade",
                state=state,
                title=" ".join(filter(None, title)),
                at=stamps.get(row["id"], row["created"]).isoformat(),
                requestedAt=row["created"].isoformat(),
                order={
                    k: d[k]
                    for k in (
                        "action",
                        "market",
                        "asset",
                        "minutes",
                        "randomize",
                        "twapId",
                        "base",
                        "quote",
                        "symbol",
                        "side",
                        "notional",
                        "quantity",
                        "price",
                        "tif",
                        "reduceOnly",
                        "trigger",
                        "oid",
                        "leverage",
                        "cross",
                    )
                    if k in d
                },
                receipt={
                    k: r[k]
                    for k in (
                        "oid",
                        "twapId",
                        "totalSz",
                        "avgPx",
                        "reason",
                        "count",
                        "leverageStatus",
                        "orderSent",
                    )
                    if k in r
                },
                strategy=str(row["strategy_id"]) if row["strategy_id"] else None,
                trigger=row["trigger_id"],
            )
        )
    return result


def executions(owner, alerts):
    """The order each tracked alert placed, by alert id. Sizes are fills, never the
    requested amount. A leverage change that never reached an order is not one."""
    if not alerts or public_access.research_only():
        return {}
    with connect() as db:
        rows = db.execute(
            """SELECT DISTINCT ON (trigger_id) id,trigger_id,state,draft,receipt
            FROM trade_requests WHERE owner=%s AND trigger_id=ANY(%s)
            AND draft->>'action'='order' AND state<>'review'
            AND (receipt->>'orderSent') IS DISTINCT FROM 'false'
            ORDER BY trigger_id,created DESC,id""",
            (owner, [f"alert:{key}" for key in alerts]),
        ).fetchall()
    found = {}
    for row in rows:
        if row["state"] == "submitting" and tracking.before_order(row):
            continue
        receipt = row["receipt"]
        found[row["trigger_id"].removeprefix("alert:")] = dict(
            id=str(row["id"]),
            state=row["state"],
            result={
                k: receipt[k]
                for k in ("totalSz", "avgPx", "oid", "reason")
                if receipt.get(k) is not None
            },
        )
    return found


def overview(db, owner, items):
    if public_access.research_only():
        return {}, dict(
            trades=[], address=None, signing=False, agentId=None, researchOnly=True
        )
    trades = db.execute(
        "SELECT * FROM trade_requests WHERE owner=%s ORDER BY created DESC LIMIT 50",
        (owner,),
    ).fetchall()
    wallet = db.execute(
        "SELECT address FROM testnet_accounts WHERE owner=%s", (owner,)
    ).fetchone()
    balances = positions(db, owner, wallet and wallet["address"], items)
    cfg = wallet and testnet.credentials(owner, wallet["address"])
    return balances, dict(
        trades=[public(t) for t in trades],
        address=wallet and wallet["address"],
        signing=bool(cfg),
        agentId=testnet.agent_id(cfg),
        researchOnly=False,
    )
