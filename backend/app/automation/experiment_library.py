"""A bounded read of completed work, independent of synced chat receipts."""

from uuid import UUID

from app.database import connect


def completed(owner: UUID) -> list[dict]:
    """Keep both kinds represented even when a burst of one fills the recent list."""
    with connect() as db:
        return db.execute(
            """SELECT id, kind, updated, spec->'days' AS days,
                spec->'symbols' AS symbols, result->'verdict' AS verdict,
                result->'figures' AS figures, result->'period' AS period,
                spec->'symbol' AS symbol, spec->'mode' AS mode, spec->'side' AS side,
                spec->'hold' AS hold, spec->'capital' AS capital,
                spec->'direction' AS direction, spec->'basis' AS basis,
                spec->'pct' AS pct, spec->'crossing' AS crossing,
                run->'net' AS net, run->'exits' AS exits, run->'drawdown' AS drawdown,
                CASE jsonb_typeof(run->'fills') WHEN 'array'
                    THEN jsonb_array_length(run->'fills') END AS buys
            FROM (VALUES ('idea'), ('experiment')) AS types(wanted)
            CROSS JOIN LATERAL (
                SELECT id, kind, updated, spec, result, result->'result' AS run
                FROM work_items WHERE owner=%s AND kind=wanted AND state='completed'
                ORDER BY updated DESC, id DESC LIMIT 6
            ) AS recent ORDER BY updated DESC, id DESC""",
            (owner,),
        ).fetchall()
