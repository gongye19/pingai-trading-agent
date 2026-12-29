-- Scheduled news searches join the stored task drafts (INT-02 S3).
-- Existing idea, strategy, alert and tracking drafts keep their kind and state.
-- Rollback: DELETE FROM task_drafts WHERE kind = 'news'; then
-- ALTER TABLE task_drafts DROP CONSTRAINT task_drafts_kind_check, ADD CONSTRAINT
-- task_drafts_kind_check CHECK (kind IN ('idea','strategy','alert','tracking')).
-- Code before S3 ignores news drafts; a stored news draft only needs restating.
ALTER TABLE task_drafts DROP CONSTRAINT task_drafts_kind_check;
ALTER TABLE task_drafts ADD CONSTRAINT task_drafts_kind_check
 CHECK (kind IN ('idea','strategy','alert','tracking','news'));
