-- Migration 015 - nhat ky trao doi voi AI Manager (ADR-0068).
CREATE TABLE manager_messages (
  message_id TEXT PRIMARY KEY, org_id TEXT NOT NULL, brand_id TEXT NOT NULL,
  request TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('campaign','report','unclear')),
  reply TEXT NOT NULL, process_id TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  FOREIGN KEY(org_id, brand_id) REFERENCES brands(org_id, brand_id));
CREATE INDEX idx_manager_messages ON manager_messages(brand_id, created_at);
