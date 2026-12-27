"""One bounded Testnet plan per approval. The worker never retries a submitted leg."""

import logging
from decimal import Decimal
from uuid import uuid4

from eth_account import Account
from psycopg.types.json import Jsonb

from app import public_access
from app.automation import work
from app.database import connect
from app.errors import Conflict, NotFound, Problem, SigningRequired, Unavailable
from app.execution import advanced, orders, testnet
from app.execution.account_controls import binding
from app.market import hyperliquid


def signer(cfg):
    # Agent IDs cover managed wallets. Manual key rotations also invalidate plans.
    if not cfg:
        return None
    try:
        return Account.from_key(cfg["agentKey"]).address.lower()
    except Exception:
        raise SigningRequired() from None


def authority(db, row, *, verify=False):
    account = binding(db, row["owner"])
    if account["address"] != row["address"] or account["binding_id"] != row["binding"]:
        raise Conflict("Testnet account changed")
    cfg = testnet.credentials(row["owner"], row["address"])
    if not cfg:
        raise SigningRequired()
    agent = str(row["agent_id"]) if row["agent_id"] else None
    orders.reviewed_agent({"agentId": agent}, testnet.agent_id(cfg))
    if signer(cfg) != row["signer"]:
        raise Conflict("Testnet signer changed. Preview again.")
    if verify:
        if not testnet.signing_allowed(cfg, row["address"]):
            raise SigningRequired()
        if not agent:
            try:
                role = hyperliquid.info("userRole", user=row["signer"])
                if role["role"] != "agent" or (
                    role["data"]["user"].lower() != row["address"]
                ):
                    raise SigningRequired()
            except SigningRequired:
                raise
            except Exception:
                raise Unavailable("Could not verify Testnet authorization") from None
        cap = Decimal(str(cfg.get("maxOrderUsd", 100)))
        if not cap.is_finite() or any(
            not leg["reduce"] and Decimal(str(leg["usd"])) > cap
            for leg in row["spec"]["legs"]
        ):
            raise Conflict("Above Testnet order cap")


def preview(owner, request):
    with connect() as db:
        before = binding(db, owner, request.address)
    try:
        advanced.validate_markets(request)
    except Problem:
        raise
    except Exception:
        raise Unavailable("Cannot verify Testnet market") from None
    spec = request.model_dump(
        mode="json", exclude={"address", "agentId"}, exclude_none=True
    )
    with connect() as db:
        account = binding(db, owner)
        address = account["address"]
        if account != before:
            raise Conflict("Testnet account changed")
        cfg = testnet.credentials(owner, address)
        orders.reviewed_agent(request.model_dump(mode="json"), testnet.agent_id(cfg))
        current = signer(cfg)
        active = db.execute(
            """SELECT * FROM advanced_orders WHERE owner=%s
            AND state IN ('review','active','executing') AND expires>now()""",
            (owner,),
        ).fetchall()
        for row in active:
            if (
                row["spec"] == spec
                and row["binding"] == account["binding_id"]
                and row["agent_id"] == request.agentId
                and row["signer"] == current
            ):
                return advanced.public(row)
        if len(active) >= 10:
            raise Conflict("Cancel an existing plan before adding another")
        row = db.execute(
            """INSERT INTO advanced_orders(owner,address,binding,agent_id,signer,spec)
               VALUES(%s,%s,%s,%s,%s,%s) RETURNING *""",
            (
                owner,
                address,
                account["binding_id"],
                request.agentId,
                current,
                Jsonb(spec),
            ),
        ).fetchone()
        return advanced.public(row)


def plans(owner):
    with connect() as db:
        rows = db.execute(
            """SELECT * FROM advanced_orders WHERE owner=%s ORDER BY
               (state IN ('review','active','executing') AND expires>now()) DESC,
               created DESC LIMIT 100""",
            (owner,),
        ).fetchall()
    return {"items": [advanced.public(row) for row in rows]}


def decide(owner, decision, *, cancel=False):
    with connect() as db:
        row = db.execute(
            """SELECT * FROM advanced_orders WHERE owner=%s AND id=%s FOR UPDATE""",
            (owner, decision.id),
        ).fetchone()
        if not row:
            raise NotFound("Unknown Testnet plan")
        if row["revision"] != decision.revision or row["state"] not in (
            ("review", "active") if cancel else ("review",)
        ):
            raise Conflict("Plan changed. Refresh before deciding.")
        spec = advanced.Spec.model_validate(row["spec"])
        anchor = None
        if not cancel:
            authority(db, row, verify=True)
            if spec.kind == "trailing":
                try:
                    anchor = advanced.trailing_price(row["address"], spec.legs[0])
                except Problem:
                    raise
                except Exception:
                    raise Unavailable("Testnet position unavailable") from None
        state = "cancelled" if cancel else "active"
        updated = db.execute(
            """UPDATE advanced_orders SET state=%s, revision=revision+1,
               lease=NULL,anchor=coalesce(%s,anchor),
               started=CASE WHEN %s THEN started ELSE clock_timestamp() END,
               expires=CASE WHEN %s THEN expires ELSE
                   clock_timestamp()+make_interval(mins=>%s) END
               WHERE id=%s AND owner=%s AND expires>clock_timestamp() RETURNING *""",
            (state, anchor, cancel, cancel, spec.durationMinutes, row["id"], owner),
        ).fetchone()
        if not updated:
            raise Conflict("Plan expired")
        work.event(
            db, owner, row["id"], "trade", "Testnet plan · " + state, row["spec"]
        )
        return advanced.public(updated)


def claim():
    with connect() as db:
        # A crashed worker may leave an in-flight trade. The existing reconciler
        # can still recover its receipt, but must never launch subsequent legs.
        db.execute("""UPDATE advanced_orders SET state='stopped',revision=revision+1,
            reason='Interrupted during submission. Check the order receipt.'
            WHERE state='executing' AND due<=now()""")
        db.execute("""UPDATE advanced_orders SET state='expired',revision=revision+1,
            lease=NULL WHERE state='active' AND expires<=now()""")
        return db.execute(
            """UPDATE advanced_orders SET lease=%s,due=now()+interval '90 seconds'
               WHERE id=(SELECT id FROM advanced_orders WHERE state='active'
                  AND due<=now() AND expires>now() ORDER BY due LIMIT 1
                  FOR UPDATE SKIP LOCKED) RETURNING *""",
            (uuid4(),),
        ).fetchone()


def reserve(row, spec):
    with connect() as db:
        authority(db, row)
    draft, anchor, leader = advanced.evaluate(row, spec)
    with connect() as db:
        current = db.execute(
            """SELECT * FROM advanced_orders WHERE id=%s AND owner=%s
               AND state='active' AND lease=%s AND due>now() AND expires>now()
               FOR UPDATE""",
            (row["id"], row["owner"], row["lease"]),
        ).fetchone()
        if not current:
            return None  # Cancelled, expired or a newer lease has taken over.
        if not draft:
            db.execute(
                """UPDATE advanced_orders SET due=now()+interval '5 seconds',
                   anchor=%s,lease=NULL WHERE id=%s""",
                (anchor, row["id"]),
            )
            return None
        authority(db, current)
        index = len(current["trades"])
        if (
            index != current["completed"]
            or index >= spec.total
            or (leader and leader in current["copied"])
        ):
            raise Conflict("Testnet plan already attempted")
        # Commit plan and submitting trade together. Never expose an independently
        # confirmable review that could bypass this plan's trigger and budget.
        trade = db.execute(
            """INSERT INTO trade_requests
               (id,owner,address,draft,state,trigger_id,expires)
               VALUES(%s,%s,%s,%s,'submitting',%s,
                 least(%s,clock_timestamp()+interval '2 minutes')) RETURNING *""",
            (
                uuid4(),
                row["owner"],
                row["address"],
                Jsonb(draft),
                f"advanced:{row['id']}:{index}",
                row["expires"],
            ),
        ).fetchone()
        db.execute(
            """UPDATE advanced_orders SET state='executing',revision=revision+1,
               anchor=%s,trades=array_append(trades,%s),copied=%s,
               due=now()+interval '3 minutes' WHERE id=%s""",
            (
                anchor,
                trade["id"],
                row["copied"] + ([leader] if leader else []),
                row["id"],
            ),
        )
        return trade


def submit(row, spec, trade):
    with connect() as db:
        # Re-read the committed attempt. Two senders cannot own the same child.
        current = db.execute(
            """SELECT t.* FROM trade_requests t JOIN advanced_orders p
               ON p.owner=t.owner AND t.id=ANY(p.trades)
               WHERE t.id=%s AND p.id=%s AND p.owner=%s AND p.lease=%s
               AND p.state='executing' AND t.state='submitting' FOR UPDATE""",
            (trade["id"], row["id"], row["owner"], row["lease"]),
        ).fetchone()
        if not current:
            return
        # Hold the binding until the venue has accepted or refused the attempt.
        # The durable submitting row above already fences retries on a crash.
        try:
            authority(db, row)
            state, receipt = testnet.submit(current)
        except Problem as exc:
            state, receipt = "rejected", {"reason": exc.detail}
        except Exception:
            state, receipt = "unknown", {}
        saved = db.execute(
            """UPDATE trade_requests SET state=%s,receipt=%s,updated=clock_timestamp()
               WHERE owner=%s AND id=%s AND state='submitting' RETURNING id""",
            (state, Jsonb(receipt), row["owner"], trade["id"]),
        ).fetchone()
        if saved:
            work.trade_event(
                db,
                row["owner"],
                trade["id"],
                state,
                receipt,
                {"symbol": trade["draft"]["symbol"]},
            )
        else:
            state = "unknown"  # Reconciliation won the race. Do not continue.
        ok = state == "filled"
        count = row["completed"] + int(ok)
        next_state = (
            ("completed" if count == spec.total else "active") if ok else "stopped"
        )
        db.execute(
            """UPDATE advanced_orders SET state=%s,completed=%s,reason=%s,
               revision=revision+1,lease=NULL,
               due=clock_timestamp()+make_interval(secs=>%s)
               WHERE id=%s AND lease=%s AND state='executing'""",
            (
                next_state,
                count,
                None if ok else f"Testnet order {state}. Check receipt.",
                spec.intervalSeconds or 0,
                row["id"],
                row["lease"],
            ),
        )


def once():
    if public_access.research_only():
        return False
    row = claim()
    if not row:
        return False
    try:
        spec = advanced.Spec.model_validate(row["spec"])
        trade = reserve(row, spec)
        if trade:
            submit(row, spec, trade)
    except Exception as exc:
        reason = exc.detail if isinstance(exc, Problem) else "Testnet check unavailable"
        with connect() as db:
            db.execute(
                """UPDATE advanced_orders SET state='stopped',revision=revision+1,
                   reason=%s,lease=NULL WHERE id=%s AND lease=%s
                   AND state IN ('active','executing')""",
                (reason[:220], row["id"], row["lease"]),
            )
    return True


def poll(stop):
    while not stop.is_set():
        try:
            busy = once()
        except Exception as exc:
            logging.warning(
                "Advanced Testnet queue unavailable: %s", type(exc).__name__
            )
            busy = False
        stop.wait(0.25 if busy else 2)
