"""Durable work, immutable experiment proposals and account-scoped activity."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

from app import public_access
from app.contracts import CRYPTO
from app.database import connect
from app.errors import Conflict, NotFound


def event(
    db, owner, key, kind, title, detail=None, *, notification: dict | None = None
):
    """Only outcomes carry notification metadata. Reading clears just the flag."""
    db.execute(
        """INSERT INTO work_events(owner,ref,kind,title,detail,unread,notification)
        VALUES (%s,%s,%s,%s,%s,%s,%s)""",
        (
            owner,
            key,
            kind,
            title,
            Jsonb(detail or {}),
            notification is not None,
            Jsonb(notification) if notification is not None else None,
        ),
    )


def trade_event(db, owner, key, status, receipt, source):
    """The caller holds the trade lock. Receipt updates still belong in the audit."""
    title = "Testnet · " + status
    sent = db.execute(
        """SELECT 1 FROM work_events WHERE owner=%s AND ref=%s AND kind='trade'
           AND title=%s AND notification IS NOT NULL LIMIT 1""",
        (owner, key, title),
    ).fetchone()
    event(
        db,
        owner,
        key,
        "trade",
        title,
        receipt,
        notification=None if sent else source | {"status": status},
    )


def event_once(owner, key, kind, title, detail, once):
    """An unread event for `key`, written only the first time for `once`."""
    with connect() as db:
        db.execute(
            "SELECT pg_advisory_xact_lock(hashtext(%s))", (f"event:{key}:{once}",)
        )
        if db.execute(
            "SELECT 1 FROM work_events WHERE owner=%s AND ref=%s "
            "AND detail->>'once'=%s",
            (owner, key, once),
        ).fetchone():
            return False
        event(db, owner, key, kind, title, detail | {"once": once}, notification={})
        return True


PUBLIC = (
    "id",
    "kind",
    "state",
    "spec",
    "revision",
    "error",
    "due",
    "updated",
    "source_id",
    "session_id",
    "result",
)


def public(row):
    data = {k: row[k] for k in PUBLIC}
    if row["kind"] == "idea" and row.get("idea_question"):
        data["question"] = row["idea_question"]
    if row["kind"] in ("task", "alert") and "startedAt" in row:
        data.update(created=row["created"], startedAt=row["startedAt"])
    if "observations" in row["result"]:
        data["result"] = {k: v for k, v in row["result"].items() if k != "observations"}
    return data


# Work that can place an order. A research-only host leaves such rows as they were:
# lists and claims skip them, and opening one by id is refused without its content.
ORDERS = "({0}kind='strategy' OR ({0}kind='alert' AND {0}spec->>'side' IS NOT NULL))"


def without_orders(table=""):
    if not public_access.research_only():
        return ""
    return " AND NOT " + ORDERS.format(table)


def events_without_orders():
    if not public_access.research_only():
        return ""
    return (
        " AND kind NOT IN ('trade','account','strategy') AND NOT EXISTS (SELECT 1 "
        "FROM work_items i WHERE i.owner=work_events.owner AND i.id=work_events.ref "
        f"AND {ORDERS.format('i.')})"
    )


def check_orders(kind, spec):
    if kind == "strategy" or (kind == "alert" and spec.get("side")):
        public_access.require_accounts()


def mark_read(owner, key=None):
    with connect() as db:
        db.execute(
            "UPDATE work_events SET unread=false WHERE owner=%s AND unread "
            "AND notification IS NOT NULL AND "
            "(%s::bigint IS NULL OR id=%s)" + events_without_orders(),
            (owner, key, key),
        )


def require(row):
    if not row:
        raise NotFound("Unknown item")
    return row


def item(db, owner, key, lock=False):
    row = require(
        db.execute(
            "SELECT * FROM work_items WHERE owner=%s AND id=%s"
            + (" FOR UPDATE" if lock else ""),
            (owner, key),
        ).fetchone()
    )
    check_orders(row["kind"], row["spec"])
    return row


def add(owner, kind, spec, session=None, source=None):
    check_orders(kind, spec)
    with connect() as db:
        key = uuid4()
        row = db.execute(
            """INSERT INTO work_items(owner,id,kind,spec,session_id,source_id)
            VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(owner,source_id) DO NOTHING
            RETURNING *""",
            (owner, key, kind, Jsonb(spec), session, source),
        ).fetchone()
        if not row:
            row = db.execute(
                "SELECT * FROM work_items WHERE owner=%s AND source_id=%s FOR UPDATE",
                (owner, source),
            ).fetchone()
            # A declined or cancelled preview that never ran may be reviewed again
            # under a new revision, which retires the old approval. Anything that
            # ran stays archived.
            fresh = row["state"] == "cancelled" and not row["result"].get("activeSince")
            if row["state"] != "draft" and not fresh:
                raise Conflict("Already published")
            if row["state"] == "draft" and row["spec"] == spec:
                return row
            row = db.execute(
                "UPDATE work_items SET spec=%s,state='draft',revision=revision+1,"
                "updated=now() WHERE id=%s RETURNING *",
                (Jsonb(spec), row["id"]),
            ).fetchone()
        else:
            public_access.remember(db, row["id"])
        event(db, owner, row["id"], kind, "Review requested")
        return row


def start_observation(owner, kind, spec, session):
    """Start one non-trading watch per account, conversation and specification."""
    if kind not in {"task", "alert"} or spec.get("side") or spec.get("usd"):
        raise Conflict("Trading needs review")
    result = {}
    if kind == "alert" and spec.get("lasts"):
        result["expiresAt"] = expiry(spec["lasts"]).isoformat()
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (str(owner),))
        previous = db.execute(
            """SELECT * FROM work_items WHERE owner=%s AND kind=%s
            AND session_id IS NOT DISTINCT FROM %s AND spec=%s
            AND state IN ('active','paused') ORDER BY created DESC LIMIT 1""",
            (owner, kind, session, Jsonb(spec)),
        ).fetchone()
        if previous and not expired(previous):
            return previous
        row = db.execute(
            """INSERT INTO work_items(owner,id,kind,spec,session_id,state,result)
            VALUES(%s,%s,%s,%s,%s,'active',%s) RETURNING *""",
            (owner, uuid4(), kind, Jsonb(spec), session, Jsonb(result)),
        ).fetchone()
        public_access.remember(db, row["id"])
        event(db, owner, row["id"], kind, "Started from chat")
        return row


def start_idea(owner, spec, session, question=None):
    """Start an idea check, or return the same check still running in this
    conversation, so a retried reply cannot start it twice. The title is only a
    label. A completed, failed or cancelled check can run again."""
    with connect() as db:
        # Serializes concurrent replies for this conversation until commit.
        db.execute(
            "SELECT pg_advisory_xact_lock(hashtext(%s))", (f"idea:{owner}:{session}",)
        )
        running = db.execute(
            """SELECT * FROM work_items WHERE owner=%s AND kind='idea'
            AND session_id IS NOT DISTINCT FROM %s AND state='active'
            AND spec - 'title' = %s::jsonb - 'title'
            ORDER BY created DESC LIMIT 1""",
            (owner, session, Jsonb(spec)),
        ).fetchone()
        if running:
            return running, False
        row = db.execute(
            """INSERT INTO work_items(owner,id,kind,spec,session_id,state,idea_question)
            VALUES(%s,%s,'idea',%s,%s,'active',%s) RETURNING *""",
            (owner, uuid4(), Jsonb(spec), session, question),
        ).fetchone()
        public_access.remember(db, row["id"])
        event(db, owner, row["id"], "idea", "start")
        return row, True


def supersede_draft(db, owner, key, revision):
    """Retire only the reviewed draft. Strategies can be previewed again by source."""
    row = db.execute(
        """UPDATE work_items SET revision=revision+1, updated=now(),
        state=CASE WHEN kind='alert' THEN 'cancelled' ELSE state END
        WHERE owner=%s AND id=%s AND state='draft' AND revision=%s
        AND kind IN ('alert','strategy') RETURNING kind""",
        (owner, key, revision),
    ).fetchone()
    if row:
        event(db, owner, key, row["kind"], "Review superseded")


def controllable(owner, key):
    """Tasks, alerts and strategies take commands. Experiments and ideas do not."""
    with connect() as db:
        row = item(db, owner, key)
    if row["state"] == "deleted":
        raise Conflict("Already deleted")
    if row["kind"] in ("experiment", "idea"):
        raise Conflict("Use experiment controls")
    return row


def check_delete(row):
    if row["kind"] not in ("alert", "task") or row["state"] in ("draft", "deleted"):
        raise Conflict("Only saved alerts and tasks can be deleted")


def leased(row):
    # A crashed worker leaves an expired lease. Only a live lease blocks a rerun.
    return row["lease"] and row["lease_until"] > datetime.now(UTC)


def change(owner, key, action, revision=None):
    with connect() as db:
        row = item(db, owner, key, True)
        kind, state = row["kind"], row["state"]
        if revision is not None and row["revision"] != revision:
            raise Conflict("Refresh before confirming")
        if action == "delete":
            check_delete(row)
            target = "deleted"
        elif kind == "experiment":
            if action == "start" and state == "draft":
                target = "active"
            elif action == "cancel" and state in ("draft", "active"):
                target = "cancelled"
            else:
                return row
        elif action == "start" and state == "draft":
            target = "active"
        elif action == "pause" and state == "active":
            target = "paused"
        elif action == "resume" and state == "paused":
            target = "active"
        elif action == "run" and state == "active" and not leased(row):
            target = "active"
        elif action == "cancel" and state in ("draft", "active", "paused"):
            target = "cancelled"
        else:
            raise Conflict("Invalid transition")
        result = row["result"]
        if kind == "strategy" and action in ("start", "resume"):
            result.update(pending=False, canEnter=False, exitDue=False)
            result["activeSince"] = datetime.now(UTC).isoformat()
        if kind == "alert" and action == "start" and row["spec"].get("lasts"):
            result["expiresAt"] = expiry(row["spec"]["lasts"]).isoformat()
        updated = db.execute(
            """UPDATE work_items SET state=%s, due=now(), lease=NULL,
            lease_until=NULL,error=NULL,failures=0,revision=revision+1,updated=now(),result=%s
            WHERE id=%s RETURNING *""",
            (target, Jsonb(result), key),
        ).fetchone()
        event(db, owner, key, kind, action)
        return updated


def expiry(lasts, now=None):
    """When a tracked condition stops: the end of this UTC day, or a fixed span."""
    now = now or datetime.now(UTC)
    if lasts == "today":
        return now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(
            days=1
        )
    return now + {"24h": timedelta(hours=24), "7d": timedelta(days=7)}.get(
        lasts, timedelta(days=30)
    )


def expired(job):
    end = job["result"].get("expiresAt")
    return bool(end) and datetime.fromisoformat(end) <= datetime.now(UTC)


def checked_alert(job):
    with connect() as db:
        return current_alert(db, job)


def current_alert(db, job):
    """Lock the exact run that observed the condition, until the caller commits."""
    row = item(db, job["owner"], job["id"], True)
    if (
        row["kind"] != "alert"
        or row["state"] != "active"
        or row["revision"] != job["revision"]
        or row["lease"] != job["lease"]
        or not leased(row)
    ):
        raise Conflict("Tracking task no longer active")
    return row


def experiment(owner, key, action=None):
    with connect() as db:
        row = item(db, owner, key)
    if row["kind"] != "experiment":
        raise NotFound("Unknown item")
    if action:
        row = change(owner, key, action)
    status = {
        "draft": "Draft",
        "active": "Running",
        "completed": "Completed",
        "cancelled": "Cancelled",
        "failed": "Failed",
        "missing": "Needs data",
    }[row["state"]]
    return {
        "status": status,
        "message": row["error"] or "",
        **{k: v for k, v in row["result"].items() if k != "bars"},
    }


def claim(ideas_only=None):
    with connect() as db:
        return db.execute(
            f"""UPDATE work_items SET lease=%s,lease_until=now()+
        CASE WHEN kind='idea' THEN interval '300 seconds'
             ELSE interval '120 seconds' END
        WHERE id=(SELECT id FROM work_items WHERE state='active' AND due<=now()
        AND (%s::boolean IS NULL OR (kind='idea')=%s)
        AND (lease_until IS NULL OR lease_until<now()){without_orders()} ORDER BY due
        LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING *""",
            (uuid4(), ideas_only, ideas_only),
        ).fetchone()


def outcome(job, result, detail, error, terminal):
    """Metadata for a business result, or None for an audit-only check."""
    kind = job["kind"]
    if error:
        if kind in ("idea", "experiment"):
            return {"reason": error} if terminal else None
        return {"reason": error} if not job["failures"] else None
    if kind == "task" and "items" in detail:
        return {}
    if kind == "alert" and "trade" not in detail:
        if result.get("hit") or terminal in ("expired", "completed"):
            return {}
    if kind in ("experiment", "idea") and terminal == "completed":
        return {}
    return None


def simulation_event(db, job, result):
    """Only new forward ledger entries count, even when the 100-entry list rolls."""
    spec = job["spec"]
    if job["kind"] != "strategy" or spec.get("executionMode") != "simulation":
        return
    last = job["result"].get("last", "")
    changes = [x for x in result.get("changes", []) if x["day"] > last]
    if changes:
        title = f"Simulation · {spec['symbol']} · "
        if len(changes) == 1:
            title += f"{changes[0]['side']} @ {changes[0]['price']}"
        else:
            title += f"{len(changes)} simulated trades"
        event(
            db,
            job["owner"],
            job["id"],
            "strategy",
            title,
            {"changes": changes},
            notification={"executionMode": "simulation"},
        )


def finish(job, result, title=None, detail=None, error=None, terminal=None):
    failures = job["failures"] + 1 if error else 0
    if failures:
        delay = min(900, 15 * 2 ** min(failures - 1, 6))
    else:
        delay = job["spec"].get("interval", 300)
        spec = job["spec"]
        if job["kind"] == "strategy" and (
            spec.get("source") == "hyperliquid" or spec["symbol"] in CRYPTO
        ):
            delay = 15
    now = datetime.now(UTC)
    if job["kind"] in ("strategy", "alert") and terminal != "expired":
        result = result | {"observations": observations(job, result, now, error)}
    due = now + timedelta(seconds=delay)
    if not error and job["spec"].get("dailyAt"):
        local = now.astimezone(ZoneInfo(job["spec"]["zone"]))
        hour, minute = map(int, job["spec"]["dailyAt"].split(":"))
        due = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if due <= local:
            due += timedelta(days=1)
    with connect() as db:
        row = db.execute(
            """UPDATE work_items SET result=%s, state=%s,due=%s,updated=now(),
        lease=NULL, lease_until=NULL, error=%s,failures=%s
        WHERE id=%s AND lease=%s AND lease_until>now() AND state='active'
        RETURNING id""",
            (
                Jsonb(result),
                terminal or "active",
                due,
                error,
                failures,
                job["id"],
                job["lease"],
            ),
        ).fetchone()
        if row and title:
            event(
                db,
                job["owner"],
                job["id"],
                job["kind"],
                title,
                detail,
                notification=outcome(job, result, detail or {}, error, terminal),
            )
        if row and not error:
            simulation_event(db, job, result)
        return bool(row)


def uuids(keys):
    ids = []
    for key in keys:
        try:
            ids.append(UUID(str(key)))
        except ValueError:
            continue
    return ids


def experiments(owner, keys):
    """This owner's experiments by id. Ids come from synced chat, so parse them."""
    ids = uuids(keys)
    if not ids:
        return {}
    with connect() as db:
        rows = db.execute(
            """SELECT id,state,spec,result FROM work_items WHERE owner=%s
            AND kind='experiment' AND id=ANY(%s)""",
            (owner, ids),
        ).fetchall()
    return {str(r["id"]): r for r in rows}


def findings(owner, session):
    """This conversation's idea checks and backtests from the server, running or
    finished, without bars or fills. A finished check needs no receipt from the
    browser. Only this owner's records started in this conversation match; running
    ones come first so older results never crowd out a new start, and a running
    one has no result."""
    with connect() as db:
        return db.execute(
            """SELECT id,kind,state,spec,error,created,idea_question,
              CASE WHEN state='active'
              THEN NULL WHEN kind='idea' THEN result-'reads'
              ELSE jsonb_build_object('exits', run->'exits',
                'net', run->'net', 'drawdown', run->'drawdown', 'fills',
                CASE jsonb_typeof(run->'fills')
                WHEN 'array' THEN jsonb_array_length(run->'fills') END) END AS result
            FROM work_items, LATERAL (SELECT result->'result' AS run) r
            WHERE owner=%s AND session_id=%s AND kind IN ('idea','experiment')
            AND state IN ('active','completed','failed','missing')
            ORDER BY state='active' DESC, updated DESC LIMIT 6""",
            (owner, session),
        ).fetchall()


def category(kind, spec):
    if kind == "alert" and spec.get("side"):
        return "tracking"
    return "signal" if kind in ("task", "alert") else kind


def monitor_jobs(owner, ended=False):
    """Count against the workspace, never just the first page of chat context."""
    with connect() as db:
        rows = db.execute(
            f"""SELECT id::text AS target,kind,state,revision,spec->>'symbol' AS symbol,
                spec->>'side' AS side,spec->>'direction' AS direction,
                spec->>'threshold' AS threshold
               FROM work_items WHERE owner=%s AND kind IN ('alert','task')
               AND state NOT IN ('draft','deleted')
               AND (%s OR state IN ('active','paused')){without_orders()}
               ORDER BY created DESC LIMIT 201""",
            (owner, ended),
        ).fetchall()
    return [r | {"category": category(r["kind"], r)} for r in rows]


def session_jobs(owner, session):
    # Do not include account snapshots, research results or trading credentials.
    with connect() as db:
        return db.execute(
            f"""SELECT id::text AS target,kind,state,spec->>'symbol' AS symbol,
        spec->>'query' AS query, CASE WHEN kind='alert' AND spec->>'side' IS NOT NULL
        THEN 'tracking' WHEN kind IN ('task','alert') THEN 'signal' ELSE kind
        END AS category
        FROM work_items WHERE owner=%s AND session_id=%s
        AND kind NOT IN ('experiment','idea') AND state IN ('active','paused')
        {without_orders()}
        ORDER BY created DESC LIMIT 12""",
            (owner, session),
        ).fetchall()


def observations(job, result, now, error):
    """Keep the latest sample per UTC day with successful, failed and hit counts."""
    days = list(job["result"].get("observations", []))
    day = now.date().isoformat()
    prev = days.pop() if days and days[-1]["day"] == day else {}
    sample = (
        {
            k: result[k]
            for k in (
                "price",
                "source",
                "opening",
                "change",
                "hit",
                "pending",
                "canEnter",
                "exitDue",
                "last",
            )
            if k in result
        }
        if not error
        else {"error": error}
    )
    return days[-6:] + [
        dict(
            day=day,
            at=now.isoformat(),
            revision=job["revision"],
            successful=prev.get("successful", 0) + int(not error),
            errors=prev.get("errors", 0) + int(bool(error)),
            hits=prev.get("hits", 0)
            + int(bool(sample.get("hit", sample.get("pending")))),
            latest=sample,
        )
    ]


def decisions(owner, session, key=None):
    with connect() as db:
        rows = db.execute(
            f"""SELECT id,kind,state,updated,revision,error,source_id,
            spec-'code'-'checks'-'account' AS rule,result->'observations' AS samples,
            result->'expiresAt' AS expires,result->'verdict' AS verdict,
            result->'sources' AS sources,
            (SELECT title FROM work_events e WHERE e.owner=w.owner AND e.ref=w.id
                ORDER BY e.id DESC LIMIT 1) AS event
            FROM work_items w WHERE owner=%s AND session_id IS NOT DISTINCT FROM %s
            AND (%s::uuid IS NULL OR id=%s)
            AND state<>'deleted' AND kind IN ('alert','strategy','experiment','idea')
            {without_orders()}
            ORDER BY updated DESC LIMIT 6""",
            (owner, session, key, key),
        ).fetchall()
    result = []
    for row in rows:
        rule = row["rule"]
        label = rule.get("symbol") or rule.get("title") or row["kind"]
        mode = rule.get("executionMode") or row["kind"]
        if row["kind"] == "alert":
            unit = "% UTC" if rule.get("basis") == "utc_open" else " USD"
            mode = f"{rule['direction']} {rule['threshold']}{unit}"
        result.append(
            dict(
                id=str(row["id"]),
                kind=row["kind"],
                state=row["state"],
                title=f"{label} · {mode}",
                at=row["updated"].isoformat(),
                rule=rule,
                revision=row["revision"],
                expires=row["expires"],
                samples=row["samples"] or [],
                event=row["event"],
                error=row["error"],
                verdict=row["verdict"],
                sources=row["sources"],
                experiment=str(row["source_id"]) if row["source_id"] else None,
            )
        )
    return result


def overview(db, owner):
    items = db.execute(
        f"""SELECT w.*, CASE WHEN w.kind IN ('task','alert') THEN
               (SELECT e.created FROM work_events e
                WHERE e.owner=w.owner AND e.ref=w.id AND e.kind=w.kind
                  AND e.title IN ('start','Started from chat')
                ORDER BY e.id LIMIT 1) END AS "startedAt"
           FROM work_items w WHERE owner=%s AND kind<>'experiment' AND state<>'deleted'
           {without_orders("w.")}
           ORDER BY created DESC LIMIT 200""",
        (owner,),
    ).fetchall()
    visible = events_without_orders()
    events = db.execute(
        "SELECT id,owner,ref,kind,title,detail,unread,created FROM work_events "
        f"WHERE owner=%s{visible} ORDER BY id DESC LIMIT 100",
        (owner,),
    ).fetchall()
    # The badge and page must see the same snapshot, including unread rows
    # outside the visible page. No need to load the entire event history.
    notifications = db.execute(
        f"""SELECT id,ref,kind,title,detail || notification AS detail,unread,created,
            (SELECT count(*) FROM work_events WHERE owner=%s
               AND notification IS NOT NULL AND unread{visible}) AS total
           FROM work_events WHERE owner=%s AND notification IS NOT NULL{visible}
           ORDER BY created DESC,id DESC LIMIT 100""",
        (owner, owner),
    ).fetchall()
    count = notifications[0]["total"] if notifications else 0
    for entry in notifications:
        del entry["total"]
    return items, events, notifications, count


def twap_accepted_at(db, owner, key):
    """First persisted acceptance, independent of later slice updates and reads."""
    row = db.execute(
        """SELECT created FROM work_events WHERE owner=%s AND ref=%s
           AND kind='trade' AND title='Testnet · twap_active'
           ORDER BY id LIMIT 1""",
        (owner, key),
    ).fetchone()
    return row and row["created"]


def latest_trade_events(db, owner, keys):
    if not keys:
        return {}
    rows = db.execute(
        """SELECT ref,max(created) AS stamp FROM work_events
        WHERE owner=%s AND ref=ANY(%s) AND kind='trade' GROUP BY ref""",
        (owner, keys),
    ).fetchall()
    return {row["ref"]: row["stamp"] for row in rows}


def latest_experiment(owner, session):
    if not session:
        return None
    with connect() as db:
        row = db.execute(
            """SELECT id FROM work_items WHERE owner=%s AND session_id=%s
            AND kind='experiment' AND state='completed'
            ORDER BY created DESC LIMIT 1""",
            (owner, session),
        ).fetchone()
    return row and row["id"]
