-- Optional display text for the owner only, outside the executable Idea spec.
-- Older code ignores this column. Keep it on rollback to preserve new questions.
ALTER TABLE work_items ADD COLUMN idea_question text;
