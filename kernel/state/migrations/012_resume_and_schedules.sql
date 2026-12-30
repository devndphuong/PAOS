-- Migration 012 - chay tiep theo buoc (tasks.output_json) va lich chay ben (ADR-0061, ADR-0062).
-- schedule_runs giu DUNG MOT dong cho moi (lich, moc gio) - khoa chinh la thu chan viec chay trung
-- khi may tat giua chung.
ALTER TABLE tasks ADD COLUMN output_json TEXT;

CREATE TABLE schedules (
  schedule_id TEXT PRIMARY KEY, name TEXT NOT NULL, intent TEXT NOT NULL,
  spec_json TEXT NOT NULL, workflow_ref TEXT, priority INTEGER NOT NULL DEFAULT 5,
  cron TEXT, timezone TEXT NOT NULL DEFAULT '', next_run_at TEXT,
  grace_sec INTEGER NOT NULL DEFAULT 43200,
  state TEXT NOT NULL CHECK(state IN ('ACTIVE','PAUSED','DONE')),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE INDEX idx_schedules_due ON schedules(state, next_run_at);

CREATE TABLE schedule_runs (
  schedule_id TEXT NOT NULL REFERENCES schedules(schedule_id), due_at TEXT NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('CLAIMED','STARTED','MISSED','FAILED')),
  process_id TEXT, detail TEXT, at TEXT NOT NULL,
  PRIMARY KEY(schedule_id, due_at));
