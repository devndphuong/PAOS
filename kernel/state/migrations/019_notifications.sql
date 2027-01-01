-- Migration 019 - thong bao (ADR-0076).
-- `subject` chan mot viec bao hai lan. Xoa thong bao thi giu lai dong rong (`gone`), de lan quet sau
-- khong bao lai dung viec do.
CREATE TABLE notifications (
  notification_id TEXT PRIMARY KEY, org_id TEXT NOT NULL, brand_id TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('ask','done','problem','info')),
  title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '', link TEXT NOT NULL DEFAULT '',
  target TEXT NOT NULL, subject TEXT NOT NULL UNIQUE,
  read_at TEXT, gone INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  FOREIGN KEY(org_id, brand_id) REFERENCES brands(org_id, brand_id));
CREATE INDEX idx_notifications_brand ON notifications(brand_id, gone, created_at);
CREATE INDEX idx_notifications_target ON notifications(target);
CREATE TABLE notify_state (
  id INTEGER PRIMARY KEY CHECK(id = 1), seen_at TEXT NOT NULL, keep_days INTEGER NOT NULL DEFAULT 7);
