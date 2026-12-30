-- Migration 014 - to chuc, thuong hieu va pham vi du lieu (ADR-0063, ADR-0067).
-- Du lieu co san vao to chuc va thuong hieu mac dinh. Cot brand_id KHONG co gia tri mac dinh:
-- ghi thieu pham vi thi trigger chan lai, khong am tham roi vao cho mac dinh.
CREATE TABLE organizations (
  org_id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('own','client')),
  note TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(state IN ('ACTIVE','ARCHIVED')),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE brands (
  brand_id TEXT PRIMARY KEY, org_id TEXT NOT NULL REFERENCES organizations(org_id),
  name TEXT NOT NULL, profile_json TEXT NOT NULL DEFAULT '{}',
  cloud_ai INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(state IN ('ACTIVE','ARCHIVED')),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(org_id, brand_id));
CREATE TABLE users (user_id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE memberships (
  org_id TEXT NOT NULL REFERENCES organizations(org_id),
  user_id TEXT NOT NULL REFERENCES users(user_id),
  role TEXT NOT NULL CHECK(role IN ('owner','manager','editor','viewer')),
  PRIMARY KEY(org_id, user_id));

INSERT INTO organizations(org_id, name, kind, created_at, updated_at)
  VALUES ('org_default', 'Của tôi', 'own', strftime('%Y-%m-%dT%H:%M:%S+00:00','now'), strftime('%Y-%m-%dT%H:%M:%S+00:00','now'));
INSERT INTO brands(brand_id, org_id, name, cloud_ai, created_at, updated_at)
  VALUES ('brand_default', 'org_default', 'Mặc định', 1, strftime('%Y-%m-%dT%H:%M:%S+00:00','now'), strftime('%Y-%m-%dT%H:%M:%S+00:00','now'));
INSERT INTO users(user_id, name, created_at)
  VALUES ('user_owner', 'Chủ hệ thống', strftime('%Y-%m-%dT%H:%M:%S+00:00','now'));
INSERT INTO memberships(org_id, user_id, role) VALUES ('org_default', 'user_owner', 'owner');

CREATE TABLE projects (
  project_id TEXT PRIMARY KEY, org_id TEXT NOT NULL, brand_id TEXT NOT NULL,
  name TEXT NOT NULL, goal TEXT NOT NULL DEFAULT '',
  state TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(state IN ('ACTIVE','ARCHIVED')),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE(org_id, brand_id, project_id),
  FOREIGN KEY(org_id, brand_id) REFERENCES brands(org_id, brand_id));
CREATE TABLE campaigns (
  campaign_id TEXT PRIMARY KEY, org_id TEXT NOT NULL, brand_id TEXT NOT NULL,
  project_id TEXT NOT NULL, name TEXT NOT NULL, goal TEXT NOT NULL DEFAULT '',
  platforms_json TEXT NOT NULL DEFAULT '[]', starts_on TEXT, ends_on TEXT,
  state TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(state IN ('ACTIVE','PAUSED','DONE','ARCHIVED')),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE(org_id, brand_id, campaign_id),
  FOREIGN KEY(org_id, brand_id, project_id) REFERENCES projects(org_id, brand_id, project_id));
CREATE TABLE contents (
  content_id TEXT PRIMARY KEY, org_id TEXT NOT NULL, brand_id TEXT NOT NULL,
  campaign_id TEXT NOT NULL, title TEXT NOT NULL, brief TEXT NOT NULL DEFAULT '',
  body_json TEXT NOT NULL DEFAULT '{}', kind TEXT NOT NULL DEFAULT 'video',
  planned_at TEXT, process_id TEXT, attempts INTEGER NOT NULL DEFAULT 0, error TEXT,
  state TEXT NOT NULL DEFAULT 'PLANNED' CHECK(state IN ('PLANNED','PRODUCING','READY','APPROVED',
    'SCHEDULED','PUBLISHING','PUBLISHED','NEEDS_ATTENTION','CANCELLED')),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE(org_id, brand_id, content_id),
  FOREIGN KEY(org_id, brand_id, campaign_id) REFERENCES campaigns(org_id, brand_id, campaign_id));
CREATE INDEX idx_contents_brand ON contents(brand_id, state, planned_at);
CREATE INDEX idx_contents_process ON contents(process_id);
CREATE TABLE content_variants (
  variant_id TEXT PRIMARY KEY, org_id TEXT NOT NULL, brand_id TEXT NOT NULL,
  content_id TEXT NOT NULL, platform TEXT NOT NULL CHECK(platform IN ('facebook','youtube','tiktok')),
  title TEXT NOT NULL DEFAULT '', caption TEXT NOT NULL DEFAULT '',
  hashtags_json TEXT NOT NULL DEFAULT '[]', aspect TEXT NOT NULL DEFAULT '9:16',
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE(content_id, platform),
  FOREIGN KEY(org_id, brand_id, content_id) REFERENCES contents(org_id, brand_id, content_id));
CREATE TABLE social_accounts (
  account_id TEXT PRIMARY KEY, org_id TEXT NOT NULL, brand_id TEXT NOT NULL,
  platform TEXT NOT NULL CHECK(platform IN ('facebook','youtube','tiktok')),
  handle TEXT NOT NULL, external_id TEXT, secret_ref TEXT, capabilities_json TEXT NOT NULL DEFAULT '{}',
  state TEXT NOT NULL DEFAULT 'DISCONNECTED' CHECK(state IN ('DISCONNECTED','CONNECTED','EXPIRED','ARCHIVED')),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  FOREIGN KEY(org_id, brand_id) REFERENCES brands(org_id, brand_id));

ALTER TABLE processes ADD COLUMN brand_id TEXT REFERENCES brands(brand_id);
ALTER TABLE artifacts ADD COLUMN brand_id TEXT REFERENCES brands(brand_id);
ALTER TABLE memory_items ADD COLUMN brand_id TEXT REFERENCES brands(brand_id);
ALTER TABLE kg_nodes ADD COLUMN brand_id TEXT REFERENCES brands(brand_id);
ALTER TABLE schedules ADD COLUMN brand_id TEXT REFERENCES brands(brand_id);
UPDATE processes SET brand_id = 'brand_default';
UPDATE artifacts SET brand_id = 'brand_default';
UPDATE memory_items SET brand_id = 'brand_default';
UPDATE kg_nodes SET brand_id = 'brand_default';
UPDATE schedules SET brand_id = 'brand_default';
CREATE INDEX idx_processes_brand ON processes(brand_id, pid);
CREATE INDEX idx_artifacts_brand ON artifacts(brand_id, created_at);
CREATE INDEX idx_memory_brand ON memory_items(brand_id, tier, key);
CREATE INDEX idx_kg_node_brand ON kg_nodes(brand_id, type);

CREATE TRIGGER processes_need_brand BEFORE INSERT ON processes WHEN NEW.brand_id IS NULL
BEGIN SELECT RAISE(ABORT, 'thieu brand_id'); END;
CREATE TRIGGER artifacts_need_brand BEFORE INSERT ON artifacts WHEN NEW.brand_id IS NULL
BEGIN SELECT RAISE(ABORT, 'thieu brand_id'); END;
CREATE TRIGGER memory_need_brand BEFORE INSERT ON memory_items WHEN NEW.brand_id IS NULL
BEGIN SELECT RAISE(ABORT, 'thieu brand_id'); END;
CREATE TRIGGER kg_need_brand BEFORE INSERT ON kg_nodes WHEN NEW.brand_id IS NULL
BEGIN SELECT RAISE(ABORT, 'thieu brand_id'); END;
CREATE TRIGGER schedules_need_brand BEFORE INSERT ON schedules WHEN NEW.brand_id IS NULL
BEGIN SELECT RAISE(ABORT, 'thieu brand_id'); END;
CREATE TRIGGER processes_keep_brand BEFORE UPDATE OF brand_id ON processes
BEGIN SELECT RAISE(ABORT, 'khong doi duoc brand_id'); END;
CREATE TRIGGER artifacts_keep_brand BEFORE UPDATE OF brand_id ON artifacts
BEGIN SELECT RAISE(ABORT, 'khong doi duoc brand_id'); END;
CREATE TRIGGER memory_keep_brand BEFORE UPDATE OF brand_id ON memory_items
BEGIN SELECT RAISE(ABORT, 'khong doi duoc brand_id'); END;
CREATE TRIGGER kg_keep_brand BEFORE UPDATE OF brand_id ON kg_nodes
BEGIN SELECT RAISE(ABORT, 'khong doi duoc brand_id'); END;
CREATE TRIGGER artifacts_match_process BEFORE INSERT ON artifacts
WHEN EXISTS (SELECT 1 FROM processes WHERE process_id = NEW.process_id AND brand_id <> NEW.brand_id)
BEGIN SELECT RAISE(ABORT, 'san pham khac thuong hieu voi viec'); END;
CREATE TRIGGER kg_edges_one_brand BEFORE INSERT ON kg_edges
WHEN (SELECT brand_id FROM kg_nodes WHERE node_id = NEW.src) <> (SELECT brand_id FROM kg_nodes WHERE node_id = NEW.dst)
BEGIN SELECT RAISE(ABORT, 'lien ket hai thuong hieu'); END;
