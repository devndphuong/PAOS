-- Migration 017 - so lieu sau khi dang (ADR-0073). Moi lan doc la mot dong, khong ghi de.
-- Cot de trong nghia la nen tang khong cho biet, KHAC voi so 0.
CREATE TABLE metrics (
  metric_id TEXT PRIMARY KEY, org_id TEXT NOT NULL, brand_id TEXT NOT NULL,
  publication_id TEXT NOT NULL REFERENCES publications(publication_id),
  seen_at TEXT NOT NULL, age_hours REAL NOT NULL,
  views INTEGER, likes INTEGER, comments INTEGER, shares INTEGER, watched REAL,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  FOREIGN KEY(org_id, brand_id) REFERENCES brands(org_id, brand_id));
CREATE INDEX idx_metrics_post ON metrics(publication_id, seen_at);
