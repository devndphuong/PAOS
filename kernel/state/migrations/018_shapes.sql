-- Migration 018 - mot noi dung len YouTube bang hai khung: Shorts va video ngang (ADR-0074).
-- Van chan dang trung: moi bien the, moi tai khoan, MOI KHUNG chi mot bai.
ALTER TABLE publications ADD COLUMN aspect TEXT NOT NULL DEFAULT '9:16';
UPDATE publications SET aspect = COALESCE(
  (SELECT v.aspect FROM content_variants v WHERE v.variant_id = publications.variant_id), '9:16');
DROP INDEX idx_publications_once;
CREATE UNIQUE INDEX idx_publications_once ON publications(variant_id, account_id, aspect)
  WHERE state != 'CANCELLED';
