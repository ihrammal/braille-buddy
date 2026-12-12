-- BrailleBuddy - local SQLite schema.
--
-- Design rules:
--   * lesson *text* lives in content/*.json, never here;
--   * this file stores only learner activity, settings and dataset metadata;
--   * no personally identifying column is required or collected;
--   * every table has a stable text primary key so exports stay readable;
--   * migrations are additive and idempotent (see database.migrations).

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_version (
    version     INTEGER PRIMARY KEY,
    applied_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- ---------------------------------------------------------------- profiles
CREATE TABLE IF NOT EXISTS profiles (
    id              TEXT PRIMARY KEY,
    display_name    TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    last_used_at    TEXT,
    is_active       INTEGER NOT NULL DEFAULT 1,
    settings_json   TEXT NOT NULL DEFAULT '{}',
    notes           TEXT
);

-- ----------------------------------------------------------------- lessons
-- A *record* of a lesson that exists in the content tree.  Only identity and
-- ordering are stored; the teaching material itself is read from disk.
CREATE TABLE IF NOT EXISTS lessons (
    lesson_id   TEXT PRIMARY KEY,
    language    TEXT NOT NULL,
    category    TEXT NOT NULL,
    level       TEXT NOT NULL,
    standard_id TEXT NOT NULL,
    ordinal     INTEGER NOT NULL DEFAULT 0,
    title       TEXT NOT NULL DEFAULT '',
    difficulty  INTEGER NOT NULL DEFAULT 1,
    content_hash TEXT,
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_lessons_track ON lessons (language, category, ordinal);

-- --------------------------------------------------------------- progress
CREATE TABLE IF NOT EXISTS lesson_progress (
    lesson_id            TEXT PRIMARY KEY REFERENCES lessons (lesson_id) ON DELETE CASCADE,
    track_id             TEXT NOT NULL,
    status               TEXT NOT NULL DEFAULT 'not_started',
    attempts             INTEGER NOT NULL DEFAULT 0,
    correct_answers      INTEGER NOT NULL DEFAULT 0,
    incorrect_answers    INTEGER NOT NULL DEFAULT 0,
    seconds_spent        INTEGER NOT NULL DEFAULT 0,
    best_accuracy        REAL NOT NULL DEFAULT 0.0,
    mastery              REAL NOT NULL DEFAULT 0.0,
    times_completed      INTEGER NOT NULL DEFAULT 0,
    first_started_at     TEXT,
    last_studied_at      TEXT,
    completed_at         TEXT
);

CREATE INDEX IF NOT EXISTS idx_progress_track ON lesson_progress (track_id);

CREATE TABLE IF NOT EXISTS track_progress (
    track_id             TEXT PRIMARY KEY,
    language             TEXT NOT NULL,
    category             TEXT NOT NULL,
    lessons_total        INTEGER NOT NULL DEFAULT 0,
    lessons_started      INTEGER NOT NULL DEFAULT 0,
    lessons_completed    INTEGER NOT NULL DEFAULT 0,
    correct_answers      INTEGER NOT NULL DEFAULT 0,
    incorrect_answers    INTEGER NOT NULL DEFAULT 0,
    seconds_spent        INTEGER NOT NULL DEFAULT 0,
    mastery              REAL NOT NULL DEFAULT 0.0,
    updated_at           TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ---------------------------------------------------------------- attempts
-- One row per answered exercise.  ``symbol_key`` is a stable, non-identifying
-- key (e.g. "letter:b" or "contract:the") used by the review engine.
CREATE TABLE IF NOT EXISTS exercise_attempts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    lesson_id       TEXT,
    track_id        TEXT NOT NULL,
    exercise_id     TEXT NOT NULL,
    exercise_type   TEXT NOT NULL,
    symbol_key      TEXT,
    symbol_text     TEXT,
    prompt          TEXT,
    answer          TEXT,
    correct         INTEGER NOT NULL,
    elapsed_ms      INTEGER NOT NULL DEFAULT 0,
    hints_used      INTEGER NOT NULL DEFAULT 0,
    attempted_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_attempts_track ON exercise_attempts (track_id, attempted_at);
CREATE INDEX IF NOT EXISTS idx_attempts_symbol ON exercise_attempts (symbol_key);
CREATE INDEX IF NOT EXISTS idx_attempts_lesson ON exercise_attempts (lesson_id);

-- ----------------------------------------------------------- review queue
CREATE TABLE IF NOT EXISTS review_items (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    track_id        TEXT NOT NULL,
    symbol_key      TEXT NOT NULL,
    symbol_text     TEXT,
    prompt          TEXT,
    answer          TEXT,
    category        TEXT,
    wrong_count     INTEGER NOT NULL DEFAULT 0,
    right_streak    INTEGER NOT NULL DEFAULT 0,
    lapses          INTEGER NOT NULL DEFAULT 0,
    box_index       INTEGER NOT NULL DEFAULT 0,
    due_at          TEXT NOT NULL DEFAULT (datetime('now')),
    added_at        TEXT NOT NULL DEFAULT (datetime('now')),
    last_reviewed_at TEXT,
    mastered        INTEGER NOT NULL DEFAULT 0,
    UNIQUE (track_id, symbol_key)
);

CREATE INDEX IF NOT EXISTS idx_review_due ON review_items (track_id, due_at);

-- ---------------------------------------------------------------- settings
CREATE TABLE IF NOT EXISTS settings (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    kind       TEXT NOT NULL DEFAULT 'string',
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ------------------------------------------------------- standards metadata
CREATE TABLE IF NOT EXISTS standards_metadata (
    standard_id    TEXT PRIMARY KEY,
    name           TEXT NOT NULL DEFAULT '',
    language       TEXT NOT NULL DEFAULT '',
    version        TEXT NOT NULL DEFAULT '',
    dataset_path   TEXT,
    dataset_hash   TEXT,
    entry_count    INTEGER NOT NULL DEFAULT 0,
    verified_count INTEGER NOT NULL DEFAULT 0,
    pending_count  INTEGER NOT NULL DEFAULT 0,
    summary_json   TEXT,
    loaded_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ------------------------------------------------------------- app events
-- Deliberately coarse: enough to debug a lesson flow, never enough to profile
-- a person.  No free text longer than 80 characters is stored.
CREATE TABLE IF NOT EXISTS app_events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    event      TEXT NOT NULL,
    detail     TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_events_created ON app_events (created_at);

-- Final assessments are separate from practice: practice answers never count
-- as exam answers. Certificates retain the exact course and issuer snapshot.
CREATE TABLE IF NOT EXISTS level_exams (
    id TEXT PRIMARY KEY,
    language TEXT NOT NULL,
    category TEXT NOT NULL,
    course_fingerprint TEXT NOT NULL,
    status TEXT NOT NULL,
    correct INTEGER NOT NULL DEFAULT 0,
    total INTEGER NOT NULL,
    details_json TEXT NOT NULL,
    started_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS course_certificates (
    id TEXT PRIMARY KEY,
    exam_id TEXT NOT NULL UNIQUE REFERENCES level_exams(id),
    snapshot_json TEXT NOT NULL,
    issued_at TEXT NOT NULL
);

-- ------------------------------------------------------------------- views
CREATE VIEW IF NOT EXISTS v_track_summary AS
SELECT
    tp.track_id,
    tp.language,
    tp.category,
    tp.lessons_total,
    tp.lessons_started,
    tp.lessons_completed,
    (tp.correct_answers + tp.incorrect_answers) AS answers,
    CASE
        WHEN (tp.correct_answers + tp.incorrect_answers) = 0 THEN 0.0
        ELSE ROUND(1.0 * tp.correct_answers / (tp.correct_answers + tp.incorrect_answers), 4)
    END AS accuracy,
    tp.seconds_spent,
    tp.mastery
FROM track_progress AS tp;

CREATE VIEW IF NOT EXISTS v_due_review AS
SELECT ri.*
FROM review_items AS ri
WHERE ri.mastered = 0
  AND datetime(ri.due_at) <= datetime('now')
ORDER BY ri.wrong_count DESC, datetime(ri.due_at) ASC;
