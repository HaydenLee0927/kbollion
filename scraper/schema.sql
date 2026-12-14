-- Normalized store built from collected records (SQLite) by kbollion_data.build_db.
-- Stats are nullable: a source that only knows who played where (e.g. Wikidata) leaves them empty.
-- outs = innings pitched x 3, so 161 1/3 IP is 484.
CREATE TABLE IF NOT EXISTS franchise (
  id TEXT PRIMARY KEY,            -- e.g. 'kia'
  current_name_ko TEXT NOT NULL,
  current_name_en TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1
);
-- Every historical name, so 'Haitai' answers count for KIA, 'OB' for Doosan, etc.
CREATE TABLE IF NOT EXISTS franchise_name (
  franchise_id TEXT NOT NULL REFERENCES franchise(id),
  name_ko TEXT NOT NULL,
  name_en TEXT NOT NULL,
  first_season INTEGER NOT NULL,
  last_season INTEGER            -- NULL = current
);
CREATE TABLE IF NOT EXISTS player (
  id TEXT PRIMARY KEY,            -- KBO playerId
  name_ko TEXT NOT NULL,
  name_en TEXT,
  birth_date TEXT,                -- tells namesakes apart
  is_foreign INTEGER NOT NULL DEFAULT 0
);
-- Extra accepted spellings: romanization variants, nicknames, given-name-first order.
CREATE TABLE IF NOT EXISTS player_alias (
  player_id TEXT NOT NULL REFERENCES player(id),
  alias TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS batting_season (
  player_id TEXT NOT NULL REFERENCES player(id),
  season INTEGER NOT NULL,
  franchise_id TEXT NOT NULL REFERENCES franchise(id),
  g INTEGER, pa INTEGER, ab INTEGER, r INTEGER, h INTEGER, h2 INTEGER, h3 INTEGER, hr INTEGER, rbi INTEGER,
  sb INTEGER, avg REAL,
  PRIMARY KEY (player_id, season, franchise_id)
);
CREATE TABLE IF NOT EXISTS pitching_season (
  player_id TEXT NOT NULL REFERENCES player(id),
  season INTEGER NOT NULL,
  franchise_id TEXT NOT NULL REFERENCES franchise(id),
  g INTEGER, w INTEGER, l INTEGER, sv INTEGER, hld INTEGER, outs INTEGER, so INTEGER, bb INTEGER, era REAL,
  PRIMARY KEY (player_id, season, franchise_id)
);
CREATE TABLE IF NOT EXISTS award (
  player_id TEXT NOT NULL REFERENCES player(id),
  season INTEGER NOT NULL,
  award TEXT NOT NULL,            -- 'MVP', 'ROY', 'GG_SS', ...
  franchise_id TEXT REFERENCES franchise(id)
);
-- Popularity signal for rarity tiers (Wikipedia pageviews, awards, games played).
CREATE TABLE IF NOT EXISTS familiarity (
  player_id TEXT PRIMARY KEY REFERENCES player(id),
  score REAL NOT NULL             -- 0 (obscure) .. 1 (household name)
);
-- Who played where, when the source has no season stat lines (Wikidata). Years may be unknown.
CREATE TABLE IF NOT EXISTS stint (
  player_id TEXT NOT NULL REFERENCES player(id),
  franchise_id TEXT NOT NULL REFERENCES franchise(id),
  first_season INTEGER,
  last_season INTEGER
);
-- Facts for prompts: kind = 'position' (pitcher/catcher/infield/outfield), 'school', 'birthplace',
-- 'league' (other pro leagues played in: mlb, npb).
CREATE TABLE IF NOT EXISTS player_attr (
  player_id TEXT NOT NULL REFERENCES player(id),
  kind TEXT NOT NULL,
  value TEXT NOT NULL,
  PRIMARY KEY (player_id, kind, value)
);
-- Number of Wikipedia language editions with an article: a fame signal.
CREATE TABLE IF NOT EXISTS player_fame (
  player_id TEXT PRIMARY KEY REFERENCES player(id),
  sitelinks INTEGER NOT NULL
);
-- Every (player, franchise) pair from any source.
CREATE VIEW IF NOT EXISTS played_for AS
  SELECT player_id, franchise_id, SUM(COALESCE(g, 10)) AS g FROM (
    SELECT player_id, franchise_id, g FROM batting_season UNION ALL
    SELECT player_id, franchise_id, g FROM pitching_season UNION ALL
    SELECT player_id, franchise_id, NULL FROM stint UNION ALL
    SELECT player_id, franchise_id, NULL FROM award WHERE franchise_id IS NOT NULL)
  GROUP BY player_id, franchise_id;
