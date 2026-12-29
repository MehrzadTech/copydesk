-- Pages printed against pages billed, per PC and day (29 Dec 2026). NULL: nothing counted the pages.
-- Run before uploading the Worker that writes these columns.
ALTER TABLE daily_totals ADD COLUMN printed INTEGER;
ALTER TABLE daily_totals ADD COLUMN printed_billed INTEGER;
