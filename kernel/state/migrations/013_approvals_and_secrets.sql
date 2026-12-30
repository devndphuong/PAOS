-- Migration 013 - cho nguoi duyet (ADR-0065) va muc luc kho bi mat (ADR-0066).
-- approvals.content_hash khoa quyet dinh vao DUNG noi dung da xem - noi dung doi thi phai hoi lai.
-- secret_refs chi giu TEN, gia tri nam trong kho mat khau cua he dieu hanh.
CREATE TABLE approvals (
  approval_id TEXT PRIMARY KEY, process_id TEXT NOT NULL, step_id TEXT NOT NULL,
  title TEXT NOT NULL, detail_json TEXT NOT NULL, content_hash TEXT NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('PENDING','APPROVED','DENIED','EXPIRED')),
  requested_at TEXT NOT NULL, expires_at TEXT NOT NULL, decided_at TEXT, note TEXT);
CREATE UNIQUE INDEX idx_approvals_content ON approvals(process_id, step_id, content_hash);
CREATE INDEX idx_approvals_state ON approvals(state, expires_at);

CREATE TABLE secret_refs (
  ref TEXT PRIMARY KEY, parts INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
