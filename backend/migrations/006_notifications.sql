-- NULL = audit only. The notification metadata augments the public detail,
-- never the underlying audit receipt. Old read results stay read.
ALTER TABLE work_events ADD COLUMN notification jsonb;

-- Use the first receipt of each status, even when later reconciliation added
-- detail. A linked alert used to carry the read flag instead of the receipt.
WITH receipts AS (
    SELECT DISTINCT ON (e.owner,e.ref,e.title)
        e.id, e.owner, e.ref, substr(e.title,11) AS status,
        t.strategy_id, t.trigger_id, t.draft->>'symbol' AS symbol
    FROM work_events e LEFT JOIN trade_requests t ON t.owner=e.owner AND t.id=e.ref
    WHERE e.kind='trade' AND e.title ~
        '^Testnet · (unknown|resting|open|triggered|partial|filled|cancelled|canceled|cancel_incomplete|applied|rejected)$'
    ORDER BY e.owner,e.ref,e.title,e.id
), initial AS (
    SELECT DISTINCT ON (owner,ref) owner,ref,id FROM receipts ORDER BY owner,ref,id
), linked AS (
    SELECT owner,detail->>'trade' AS trade,bool_or(unread) AS unread
    FROM work_events WHERE kind='alert' AND detail ? 'trade'
    GROUP BY owner,detail->>'trade'
)
UPDATE work_events e SET
    notification=jsonb_strip_nulls(jsonb_build_object(
        'status',r.status,'symbol',r.symbol,'strategy',r.strategy_id,
        'alert',CASE WHEN r.trigger_id LIKE 'alert:%' THEN substr(r.trigger_id,7) END)),
    unread=e.unread OR (i.id=r.id AND coalesce(l.unread,false))
FROM receipts r JOIN initial i USING (owner,ref)
LEFT JOIN linked l ON l.owner=r.owner AND l.trade=r.ref::text
WHERE e.id=r.id;

UPDATE work_events e SET notification='{}'
WHERE (kind='task' AND detail ? 'items')
   OR (kind='alert' AND (detail->>'hit'='true' OR title LIKE '% · tracking expired')
       AND NOT (detail ? 'trade'))
   OR (kind='idea' AND detail ? 'verdict')
   OR (kind='experiment' AND title LIKE '% · completed')
   OR (kind='strategy' AND detail->>'once' LIKE 'not-sent:%')
   OR (kind IN ('alert','task','strategy') AND title IN
       ('Source or calculation unavailable','Signal rejected'));

-- Retries of a failed experiment can have identical error titles.
UPDATE work_events e SET notification=jsonb_build_object('reason',e.title)
FROM work_items w
WHERE e.owner=w.owner AND e.ref=w.id AND e.kind=w.kind
  AND w.kind IN ('idea','experiment') AND w.state IN ('missing','failed')
  AND e.id=(SELECT max(x.id) FROM work_events x
            WHERE x.owner=w.owner AND x.ref=w.id AND x.title=w.error);

UPDATE work_events SET unread=false WHERE unread AND notification IS NULL;

-- Older simulation ledgers recorded signals but did not emit fill events.
-- Summarize retained changes once, read, with the last known ledger timestamp.
INSERT INTO work_events(owner,ref,kind,title,detail,created,notification)
SELECT owner,id,kind,concat('Simulation · ',spec->>'symbol',' · trade history'),
       jsonb_build_object('changes',result->'changes'),updated,
       '{"executionMode":"simulation"}'
FROM work_items WHERE kind='strategy' AND spec->>'executionMode'='simulation'
    AND jsonb_typeof(result->'changes')='array' AND result->'changes'<>'[]'::jsonb
ORDER BY updated,id;

CREATE INDEX notification_feed ON work_events(owner,created DESC,id DESC)
    WHERE notification IS NOT NULL;
CREATE INDEX notification_unread ON work_events(owner)
    WHERE notification IS NOT NULL AND unread;
CREATE INDEX notification_trade ON work_events(owner,ref,title)
    WHERE notification IS NOT NULL AND kind='trade';
CREATE INDEX work_first_start ON work_events(owner,ref,id)
    WHERE title IN ('start','Started from chat');
