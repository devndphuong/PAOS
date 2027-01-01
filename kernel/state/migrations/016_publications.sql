-- Migration 016 - dang bai (ADR-0072).
-- Moi bien the cua mot noi dung chi len mot tai khoan MOT lan: UNIQUE chan dang trung ngay o CSDL.
-- `ticket_json` giu ma cua nen tang; dia chi tai len co quyen ghi nen nam trong kho token.
CREATE TABLE publications (
  publication_id TEXT PRIMARY KEY, org_id TEXT NOT NULL, brand_id TEXT NOT NULL,
  content_id TEXT NOT NULL, variant_id TEXT NOT NULL REFERENCES content_variants(variant_id),
  account_id TEXT NOT NULL, platform TEXT NOT NULL CHECK(platform IN ('facebook','youtube','tiktok')),
  path TEXT NOT NULL, sha256 TEXT NOT NULL, options_json TEXT NOT NULL DEFAULT '{}',
  publish_at TEXT NOT NULL, next_at TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'WAITING' CHECK(state IN ('WAITING','SENDING','CHECKING','SCHEDULED',
    'HANDED','PUBLISHED','FAILED','UNSURE','CANCELLED')),
  stage TEXT NOT NULL DEFAULT '', ticket_json TEXT NOT NULL DEFAULT '{}', url TEXT, evidence_json TEXT
    NOT NULL DEFAULT '{}', attempts INTEGER NOT NULL DEFAULT 0, error TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  FOREIGN KEY(org_id, brand_id, content_id) REFERENCES contents(org_id, brand_id, content_id));
CREATE UNIQUE INDEX idx_publications_once ON publications(variant_id, account_id)
  WHERE state != 'CANCELLED';
CREATE INDEX idx_publications_due ON publications(state, next_at);
-- Mot tai khoan that chi thuoc mot kenh, va moi kenh mot tai khoan moi nen tang.
CREATE UNIQUE INDEX idx_accounts_owner ON social_accounts(platform, external_id)
  WHERE state != 'ARCHIVED' AND external_id IS NOT NULL;
CREATE UNIQUE INDEX idx_accounts_one ON social_accounts(brand_id, platform)
  WHERE state != 'ARCHIVED';
