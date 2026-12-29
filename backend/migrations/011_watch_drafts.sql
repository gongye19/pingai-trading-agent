-- Price alerts and conditional orders join the stored task drafts (INT-02 S2).
-- Existing idea and strategy drafts keep their kind and state unchanged.
-- Rollback: DELETE FROM task_drafts WHERE kind IN ('alert','tracking'); then
-- ALTER TABLE task_drafts DROP CONSTRAINT task_drafts_kind_check, ADD CONSTRAINT
-- task_drafts_kind_check CHECK (kind IN ('idea','strategy')). Deleting those rows
-- only forgets alert and order terms; created alerts and reviews stay in work_items.
ALTER TABLE task_drafts DROP CONSTRAINT task_drafts_kind_check;
ALTER TABLE task_drafts ADD CONSTRAINT task_drafts_kind_check
 CHECK (kind IN ('idea','strategy','alert','tracking'));
