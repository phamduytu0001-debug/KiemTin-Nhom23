"""S08. Một tiến trình xử lý, hủy hợp tác, không phát lại job bị ngắt."""
from contextlib import contextmanager, ExitStack
import json
import os

from pydantic_core import to_json

from . import dieu_phoi
from .hop_dong import AnalysisRequest, NewsDocument, Scope, digest
from .kho import Database, Fault
from .tac_vu import (check_confirmation, check_replay_stages, event, job, snapshot,
                     transition, replay_session)


@contextmanager
def exclusive(path):
    with path.open("a+b") as file:
        file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise Fault("WORKER_LOCKED") from exc
        yield  # đóng file để nhả khóa ngay cả khi worker thoát bất thường


class Cancelled(Exception):
    pass


def check(db, aid):
    state = db.execute("SELECT status FROM jobs WHERE analysis_id=?", (aid,)).fetchone()[0]
    if state == "CANCEL_REQUESTED":
        raise Cancelled
    if state != "RUNNING":
        raise Fault("INACTIVE_JOB")


class Worker:
    def __init__(self, store: Database, *, replay=None):
        self.store, self.active = store, False
        self.replay = replay

    @contextmanager
    def session(self):
        # Một kho có thể có nhiều SQLite REPLAY và một SQLite MOCK.
        # Khóa chung chặn hai lượt cùng chiếm thiết bị, khóa DB giữ tương thích.
        root = self.replay.root if self.replay else self.store.path.parent
        with ExitStack() as locks:
            for path in dict.fromkeys((root/"worker.lock", self.store.path.with_suffix(".lock"))):
                locks.enter_context(exclusive(path))
            with self.store.connect() as db:
                stale = db.execute("""SELECT analysis_id FROM jobs WHERE status IN
                                     ('RUNNING','CANCEL_REQUESTED')""").fetchall()
                for row in stale:
                    transition(db, row[0], "INTERRUPTED",code="WORKER_INTERRUPTED")
                db.execute("""UPDATE api_usage SET state='PENDING_RECONCILIATION',
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE state='RESERVED'""")
            self.active = True
            try:
                yield self
            finally:
                self.active = False

    def claim(self):
        if not self.active:
            raise Fault("WORKER_INACTIVE")
        with self.store.connect() as db:
            if db.execute("SELECT 1 FROM jobs WHERE status IN ('RUNNING','CANCEL_REQUESTED')").fetchone():
                raise Fault("WORKER_BUSY")
            row = db.execute("SELECT * FROM jobs WHERE status='QUEUED' ORDER BY rowid LIMIT 1").fetchone()
            if row:
                transition(db, row["analysis_id"], "RUNNING")
            return row

    def tick(self):
        row = self.claim()
        if row is None:
            return False
        aid = row["analysis_id"]

        def progress(stage, finished, total):
            with self.store.connect() as db:
                check(db, aid)
                db.execute("UPDATE jobs SET stage=?,finished=?,total=? WHERE analysis_id=?",
                           (stage, finished, total, aid))
                event(db, aid, "PROGRESS")

        def checkpoint(stage, data):
            raw = to_json(data).decode()
            with self.store.connect() as db:
                check(db, aid)
                db.execute("INSERT INTO artifacts VALUES(?,?,?,?)",(aid,stage,raw,digest(raw)))
                event(db, aid, "STAGE_SAVED", digest(raw))

        try:
            if digest(row["payload"]) != row["payload_hash"]:
                raise ValueError("REQUEST_DRIFT")
            config = snapshot(row)
            replay = config.execution_mode == "REPLAY"
            confirmed = None
            if row["scope_doc"]:
                if digest(aid+row["scope_doc"]) != row["scope_token"]:
                    raise ValueError("SCOPE_DRIFT")
                confirmed = (Scope if replay else NewsDocument).model_validate_json(row["scope_doc"])
            if replay:
                session = replay_session(self.replay, config)
                fields = json.loads(row["payload"])
                req = session.request(fields["request_id"],fields["model_id"])
                if req.model_dump(exclude={"content"}) != fields or digest(req.request_id)!=row["request_key"]:
                    raise ValueError("REQUEST_DRIFT")
                if confirmed is not None:
                    from .phat_lai import fingerprint
                    if not confirmed.user_confirmed:
                        raise ValueError("SCOPE_DRIFT")
                    with self.store.connect(False) as db:
                        check_confirmation(db, aid, confirmed)
                        check_replay_stages(db, aid, {"S01":fingerprint(session.document())})
                out = session.process(aid, config, confirmed, progress=progress, checkpoint=checkpoint)
            else:
                if self.replay is not None:
                    raise ValueError("MODE_MISMATCH")
                req = AnalysisRequest.model_validate_json(row["payload"])
                out = dieu_phoi.run(aid, req, config, progress=progress, checkpoint=checkpoint,
                                    confirmed=confirmed)
            self.publish(aid,out)
        except Cancelled:
            with self.store.connect() as db:
                transition(db, aid, "CANCELLED")
        except Exception as exc:
            # Chỉ ghi mã lỗi, không sao chép đầu vào từ ngoại lệ.
            code = "DATA_CONTRACT" if isinstance(exc,ValueError) else "INTERNAL"
            if isinstance(exc, Fault) and exc.code == "REPLAY_UNAVAILABLE":
                code = exc.code
            with self.store.connect() as db:
                if job(db, aid)["status"] == "CANCEL_REQUESTED":
                    transition(db, aid, "CANCELLED")
                else:
                    transition(db, aid, "FAILED", code=code)
        return True

    def publish(self, aid, out):
        if isinstance(out, NewsDocument):
            encoded = (out.scope if self.replay else out).model_dump_json()
            token = digest(aid + out.model_dump_json())
            with self.store.connect() as db:
                check(db, aid)
                db.execute("UPDATE jobs SET scope_doc=?,scope_token=?,warnings=? WHERE analysis_id=?",
                           (encoded,token,json.dumps(out.warnings),aid))
                transition(db, aid, "WAITING_USER")
            return
        if self.replay:
            self.replay.open(out.report.config)
            encoded = out.record().model_dump_json()
        else:
            out.audit()
            encoded = out.model_dump_json()
        warnings = list(dict.fromkeys((*out.document.warnings,*out.report.warnings,
            *(t.error_code for t in out.traces if t.error_code))))
        if any(v.fallback_from for t in out.traces for v in t.verifications):
            warnings.append("CPU_FALLBACK_LATENCY")
        if any(t.candidates.summary and t.candidates.summary.processing_status != "COMPLETED"
               for t in out.traces):
            warnings.append("INCOMPLETE_SEARCH")
        partial = any(t.error_code or any(v.status=="FAILED" for v in t.verifications) for t in out.traces)
        state = ("PARTIAL_RESULT" if partial else
                 "COMPLETED_WITH_WARNING" if warnings else "COMPLETED")
        with self.store.connect() as db:
            check(db, aid)
            if self.replay:
                check_confirmation(db, aid, out.document.scope)
                check_replay_stages(db, aid, out.stages)
            db.execute("UPDATE jobs SET result=?, result_hash=?, warnings=? WHERE analysis_id=?",
                       (encoded,digest(encoded),json.dumps(warnings),aid))
            transition(db, aid, state, ref=digest(encoded))
