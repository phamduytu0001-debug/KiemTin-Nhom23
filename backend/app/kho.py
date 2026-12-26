"""SQLite cục bộ. Cùng một DB cho API và worker. Đơn vị chi phí là đồng nguyên."""
from contextlib import contextmanager
from datetime import datetime, UTC
from pathlib import Path
import sqlite3
from uuid import uuid4

DDL = """
CREATE TABLE IF NOT EXISTS jobs(
 analysis_id TEXT PRIMARY KEY, request_key TEXT UNIQUE NOT NULL, payload_hash TEXT NOT NULL,
 payload TEXT, snapshot TEXT NOT NULL, snapshot_hash TEXT NOT NULL, created_at TEXT NOT NULL,
 status TEXT NOT NULL, stage TEXT, finished INTEGER DEFAULT 0, total INTEGER DEFAULT 0,
 scope_doc TEXT, scope_token TEXT, warnings TEXT DEFAULT '[]', error_code TEXT,
 result TEXT, result_hash TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS single_running ON jobs((1))
 WHERE status IN ('RUNNING','CANCEL_REQUESTED');
CREATE TABLE IF NOT EXISTS events(
 seq INTEGER PRIMARY KEY, analysis_id TEXT NOT NULL REFERENCES jobs, created_at TEXT NOT NULL,
 event TEXT NOT NULL, stage TEXT, finished INTEGER, total INTEGER, ref TEXT);
CREATE TABLE IF NOT EXISTS artifacts(
 analysis_id TEXT NOT NULL REFERENCES jobs, stage TEXT NOT NULL,
 data TEXT NOT NULL, sha256 TEXT NOT NULL, PRIMARY KEY(analysis_id,stage));
CREATE TABLE IF NOT EXISTS api_usage(
 usage_id TEXT PRIMARY KEY, analysis_id TEXT NOT NULL REFERENCES jobs, provider TEXT NOT NULL,
 estimate INTEGER NOT NULL CHECK(estimate>=0), actual INTEGER, created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN
 ('RESERVED','PENDING_RECONCILIATION','RELEASED','SETTLED')),
 attempt INTEGER NOT NULL, parent_id TEXT UNIQUE REFERENCES api_usage, proof_ref TEXT);
"""


class Fault(Exception):
    def __init__(self, code, http=409):
        super().__init__(code)
        self.code, self.http = code, http


def now():
    return datetime.now(UTC).isoformat()


class Database:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect(None) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(DDL)

    @contextmanager
    def connect(self, write=True):
        db = sqlite3.connect(self.path, isolation_level=None, timeout=5)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA synchronous=FULL")
            if write is not None:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        finally:
            db.close()  # chưa commit thì rollback


def totals(db):
    row = db.execute("""SELECT coalesce(sum(actual),0), coalesce(sum(CASE WHEN
        state IN ('RESERVED','PENDING_RECONCILIATION') THEN estimate ELSE 0 END),0)
        FROM api_usage""").fetchone()
    return tuple(row)


def hold_pending(db, aid):
    db.execute("""UPDATE api_usage SET state='PENDING_RECONCILIATION', updated_at=?
                  WHERE analysis_id=? AND state='RESERVED'""", (now(), aid))


class Budget:
    """Không có quyền chi theo mặc định. Chỉ mô phỏng Search trong kiểm thử."""
    def __init__(self, store: Database, *, approved_vnd=0):
        if type(approved_vnd) is not int or not 0 <= approved_vnd < 300_000:
            raise ValueError("INVALID_LIMIT")
        self.store, self.limit = store, approved_vnd

    def reserve(self, aid, provider, estimate, *, parent=None):
        if not self.limit or provider != "MOCK_SEARCH":
            raise Fault("PROVIDER_DISABLED")
        if type(estimate) is not int or not 0 < estimate <= self.limit:
            raise Fault("INVALID_ESTIMATE")
        with self.store.connect() as db:
            job = db.execute("SELECT status FROM jobs WHERE analysis_id=?", (aid,)).fetchone()
            if not job or job[0] != "RUNNING":
                raise Fault("INACTIVE_JOB")
            if db.execute("SELECT count(*) FROM api_usage WHERE analysis_id=?", (aid,)).fetchone()[0] >= 10:
                raise Fault("REQUEST_LIMIT")
            if parent is not None:
                previous = db.execute("""SELECT attempt FROM api_usage WHERE usage_id=?
                    AND analysis_id=? AND provider=? AND state!='RESERVED'
                    AND NOT EXISTS(SELECT 1 FROM api_usage WHERE parent_id=?)""",
                    (parent, aid, provider, parent)).fetchone()
                if not previous or previous[0] != 1:
                    raise Fault("INVALID_RETRY")
            cost, held = totals(db)
            if cost + held + estimate > self.limit:
                raise Fault("BUDGET_EXCEEDED")
            uid, stamp = uuid4().hex, now()
            db.execute("""INSERT INTO api_usage(usage_id,analysis_id,provider,estimate,created_at,
                updated_at,state,attempt,parent_id) VALUES(?,?,?,?,?,?,'RESERVED',?,?)""",
                (uid, aid, provider, estimate, stamp, stamp, 2 if parent else 1, parent))
        return uid

    def pending(self, uid):
        with self.store.connect() as db:
            if not db.execute("""UPDATE api_usage SET state='PENDING_RECONCILIATION',updated_at=?
                    WHERE usage_id=? AND state='RESERVED'""",(now(),uid)).rowcount:
                raise Fault("INVALID_RESERVATION")

    def reconcile(self, uid, billed, proof_ref):
        if type(billed) is not int or not 0 <= billed < 2**63 or not isinstance(proof_ref,str) or not proof_ref.strip():
            raise Fault("EVIDENCE_REQUIRED")
        with self.store.connect() as db:
            if not db.execute("""UPDATE api_usage SET state=?,actual=?,updated_at=?,proof_ref=?
                 WHERE usage_id=? AND state IN ('RESERVED','PENDING_RECONCILIATION')""",
                 ("SETTLED" if billed else "RELEASED", billed, now(), proof_ref, uid)).rowcount:
                raise Fault("INVALID_RESERVATION")
