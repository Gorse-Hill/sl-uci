import contextlib
import sqlite3
import os
from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS principals(
  kid TEXT PRIMARY KEY, role TEXT NOT NULL CHECK(role IN ('institution','operator','oversight')),
  institution_id TEXT, secret_enc BLOB NOT NULL, status TEXT NOT NULL DEFAULT 'active', created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS institutions(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, sector TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active',
  operations TEXT NOT NULL, purposes TEXT NOT NULL, accredited_until TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS purposes(
  code TEXT NOT NULL, version INTEGER NOT NULL, title TEXT NOT NULL, legal_ref TEXT NOT NULL,
  operations TEXT NOT NULL, provisional_allowed INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'active',
  legal_instrument TEXT, legal_provision TEXT, effective_from TEXT NOT NULL DEFAULT '1970-01-01', effective_to TEXT,
  PRIMARY KEY(code, version));
CREATE TABLE IF NOT EXISTS ucis(
  uci TEXT PRIMARY KEY, profile TEXT NOT NULL, status TEXT NOT NULL, hold INTEGER NOT NULL DEFAULT 0,
  merged_into TEXT, created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS linkages(
  id INTEGER PRIMARY KEY AUTOINCREMENT, uci TEXT NOT NULL REFERENCES ucis(uci), institution_id TEXT NOT NULL,
  purpose_code TEXT NOT NULL, token_hash TEXT NOT NULL, created TEXT NOT NULL, attestation TEXT, migrated_from TEXT,
  UNIQUE(institution_id, purpose_code, token_hash));
CREATE INDEX IF NOT EXISTS ix_link_uci ON linkages(uci);
CREATE TABLE IF NOT EXISTS cases(
  id INTEGER PRIMARY KEY AUTOINCREMENT, uci TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('correction','dispute','duplicate')),
  status TEXT NOT NULL DEFAULT 'open', opened_by TEXT NOT NULL, detail TEXT NOT NULL, other_uci TEXT,
  resolution TEXT, prior_state TEXT, opened TEXT NOT NULL, closed TEXT, approvals TEXT, survivor TEXT);
CREATE TABLE IF NOT EXISTS notifications(
  id INTEGER PRIMARY KEY AUTOINCREMENT, institution_id TEXT NOT NULL, uci TEXT, kind TEXT NOT NULL, message TEXT NOT NULL,
  created TEXT NOT NULL, read INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS retention_schedule(
  record_class TEXT NOT NULL, version INTEGER NOT NULL, start_trigger TEXT NOT NULL, disposal TEXT NOT NULL,
  legal_hold_allowed INTEGER NOT NULL DEFAULT 1, period_days INTEGER, instrument TEXT, status TEXT NOT NULL DEFAULT 'draft',
  PRIMARY KEY(record_class, version));
CREATE TABLE IF NOT EXISTS requests(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, institution_id TEXT, operation TEXT NOT NULL,
  purpose TEXT, result TEXT NOT NULL, uci TEXT);
CREATE TABLE IF NOT EXISTS audit_events(
  seq INTEGER PRIMARY KEY, ts TEXT NOT NULL, actor TEXT NOT NULL, operation TEXT NOT NULL, subject TEXT,
  detail TEXT NOT NULL, prev_hash TEXT NOT NULL, hash TEXT NOT NULL, signature TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS nonces(nonce TEXT PRIMARY KEY, ts REAL NOT NULL);
CREATE TABLE IF NOT EXISTS idempotency(
  kid TEXT NOT NULL, key TEXT NOT NULL, response TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY(kid, key));
"""


def connect(path=None):
    path = path or config.DB_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def init(path=None):
    conn = connect(path)
    conn.executescript(SCHEMA)
    conn.close()


@contextlib.contextmanager
def tx(path=None):
    """Write transaction. Registry state changes and their audit events share one commit."""
    conn = connect(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


@contextlib.contextmanager
def read(path=None):
    conn = connect(path)
    try:
        yield conn
    finally:
        conn.close()
