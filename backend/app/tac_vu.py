"""S08. Các thao tác API trên hàng đợi cục bộ và báo cáo có kiểm tra toàn vẹn."""
from datetime import datetime, UTC
import json
from uuid import uuid4

from .dieu_phoi import Bundle
from .hop_dong import AnalysisRequest, NewsDocument, Scope, Snapshot, digest
from .kho import Database, Fault, now, hold_pending
from .mo_phong import validate_request

RESULTS = ("COMPLETED", "COMPLETED_WITH_WARNING", "PARTIAL_RESULT")
QUEUE_LIMIT = 10


def job(db, aid):
    row = db.execute("SELECT * FROM jobs WHERE analysis_id=?", (aid,)).fetchone()
    if row is None:
        raise Fault("NOT_FOUND", 404)
    return row


def event(db, aid, name, ref=None):
    db.execute("""INSERT INTO events(analysis_id,created_at,event,stage,finished,total,ref)
        SELECT analysis_id,?,?,stage,finished,total,? FROM jobs WHERE analysis_id=?""",
        (now(), name, ref, aid))


def transition(db, aid, status, *, ref=None, code=None):
    terminal = status in (*RESULTS,"FAILED","CANCELLED","INTERRUPTED")
    db.execute("""UPDATE jobs SET status=?, error_code=?,
        payload=CASE WHEN ? THEN NULL ELSE payload END,
        scope_doc=CASE WHEN ? THEN NULL ELSE scope_doc END WHERE analysis_id=?""",
        (status, code, terminal, terminal, aid))
    if terminal or status=="CANCEL_REQUESTED":
        hold_pending(db, aid)
    event(db, aid, status, ref or code)


def replay_session(replay, config):
    if replay is None:
        raise Fault("REPLAY_UNAVAILABLE", 403)
    return replay.open(config)


def status(row, replay=None):
    try:
        config = snapshot(row)
        mode = config.execution_mode
    except (TypeError, ValueError):
        if row["status"] not in ("FAILED","INTERRUPTED","CANCELLED"):
            raise Fault("INVALID_SNAPSHOT",500) from None
        mode = None
    unit = "claims" if row["stage"] in ("S03","S04","S05") else "stage"
    answer = dict(analysis_id=row["analysis_id"], created_at=row["created_at"],
                  status=row["status"], current_stage=row["stage"], execution_mode=mode,
                  progress=dict(finished=row["finished"], total=row["total"], unit=unit),
                  warnings=json.loads(row["warnings"]), error_code=row["error_code"],
                  report_available=row["status"] in RESULTS)
    if mode == "REPLAY" and answer["report_available"]:
        # Trạng thái xử lý vẫn giữ nguyên khi quyền xem báo cáo đã hết.
        try:
            replay_session(replay, config)
        except Fault as exc:
            answer.update(report_available=False, report_error_code=exc.code)
    if row["status"] == "WAITING_USER":
        doc = waiting_doc(row, replay)
        answer["confirmation"] = dict(token=row["scope_token"], scope=doc.scope.assessment_scope,
                                      reason=doc.scope.scope_reason, extracted=doc.normalized_text)
    return answer


def waiting_doc(row, replay=None):
    if row["status"] != "WAITING_USER":
        raise Fault("NOT_WAITING")
    config = snapshot(row)
    if config.execution_mode == "REPLAY":
        doc = replay_session(replay, config).document()
        if (doc.scope.extraction_completeness != "PARTIAL" or row["scope_doc"] != doc.scope.model_dump_json()
                or digest(row["analysis_id"]+doc.model_dump_json()) != row["scope_token"]):
            raise Fault("INVALID_SCOPE",500)
        return doc
    if not row["scope_doc"] or digest(row["analysis_id"]+row["scope_doc"]) != row["scope_token"]:
        raise Fault("INVALID_SCOPE",500)
    return NewsDocument.model_validate_json(row["scope_doc"])


def snapshot(row):
    if digest(row["snapshot"]) != row["snapshot_hash"]:
        raise ValueError("SNAPSHOT_DRIFT")
    return Snapshot.model_validate_json(row["snapshot"])


def check_confirmation(db, aid, scope):
    refs = [r[0] for r in db.execute(
        "SELECT ref FROM events WHERE analysis_id=? AND event='SCOPE_CONFIRMED'", (aid,))]
    if scope.extraction_completeness == "PARTIAL":
        if not scope.user_confirmed or refs != [scope.confirmation_ref]:
            raise ValueError("SCOPE_DRIFT")
    elif refs:
        raise ValueError("SCOPE_DRIFT")


def check_replay_stages(db, aid, expected):
    """Đối chiếu cả nhật ký và dữ liệu trước khi nối lại hoặc trả kết quả."""
    rows = db.execute("SELECT stage,data,sha256 FROM artifacts WHERE analysis_id=?", (aid,)).fetchall()
    events = db.execute("""SELECT stage,ref FROM events WHERE analysis_id=?
                           AND event='STAGE_SAVED' ORDER BY seq""", (aid,)).fetchall()
    refs = {row["stage"]:row["sha256"] for row in rows}
    if (refs.keys() != expected.keys()
            or [(e["stage"],e["ref"]) for e in events] != [(k,refs[k]) for k in expected]
            or any(digest(r["data"]) != r["sha256"]
                   or json.loads(r["data"]) != {"sha256": expected[r["stage"]]} for r in rows)):
        raise ValueError("REPLAY_STAGE_DRIFT")


class Queue:
    def __init__(self, store: Database, *, replay=None):
        self.store, self.replay = store, replay

    def submit(self, req: AnalysisRequest):
        if self.replay is not None:
            session = self.replay.open()
            if (req.execution_mode != "REPLAY" or req.model_id == "unavailable"
                    or session.request(req.request_id, req.model_id) != req):
                raise Fault("REPLAY_REQUEST_MISMATCH",422)
            try:
                config = session.config(req.model_id)[0]
            except ValueError:
                raise Fault("MODEL_UNAVAILABLE",422) from None
        else:
            config = Snapshot()
            try:
                validate_request(req, config)
            except ValueError as exc:
                raise Fault(str(exc),422) from None
        key = digest(req.request_id)
        payload = req.model_dump_json(exclude={"content"} if self.replay else None)
        snap = config.model_dump_json()
        with self.store.connect() as db:
            old = db.execute("SELECT * FROM jobs WHERE request_key=?", (key,)).fetchone()
            if old:
                if old["payload_hash"] != digest(payload) or (self.replay and old["snapshot_hash"]!=digest(snap)):
                    raise Fault("IDEMPOTENCY_CONFLICT")
                return status(old, self.replay)
            count = db.execute("SELECT count(*) FROM jobs WHERE status IN ('QUEUED','WAITING_USER')").fetchone()[0]
            if count >= QUEUE_LIMIT:
                raise Fault("QUEUE_FULL",429)
            aid = "ANL"+uuid4().hex
            db.execute("""INSERT INTO jobs(analysis_id,request_key,payload_hash,payload,
                snapshot,snapshot_hash,created_at,status) VALUES(?,?,?,?,?,?,?,'QUEUED')""",
                (aid, key, digest(payload), payload, snap, digest(snap), now()))
            event(db, aid, "QUEUED")
            return status(job(db, aid), self.replay)

    def get(self, aid):
        with self.store.connect(False) as db:
            return status(job(db, aid), self.replay)

    def cancel(self, aid):
        with self.store.connect() as db:
            state = job(db, aid)["status"]
            if state in ("QUEUED","WAITING_USER"):
                transition(db, aid, "CANCEL_REQUESTED")
                transition(db, aid, "CANCELLED")
            elif state == "RUNNING":
                transition(db, aid, "CANCEL_REQUESTED")
            elif state not in ("CANCEL_REQUESTED","CANCELLED"):
                raise Fault("JOB_FINISHED")
            return status(job(db, aid), self.replay)

    def confirm(self, aid, token):
        with self.store.connect() as db:
            row = job(db, aid)
            doc = waiting_doc(row, self.replay)
            if row["scope_token"] != token:
                raise Fault("SCOPE_CHANGED")
            ref = "CNF"+uuid4().hex
            scope = Scope(**{**doc.scope.model_dump(), "user_confirmed":True,
                            "confirmation_ref":ref, "confirmed_at":datetime.now(UTC)})
            confirmed = (scope if snapshot(row).execution_mode == "REPLAY" else
                         doc.model_copy(update={"scope":scope})).model_dump_json()
            db.execute("UPDATE jobs SET scope_doc=?,scope_token=? WHERE analysis_id=?",
                       (confirmed, digest(aid+confirmed), aid))
            event(db, aid, "SCOPE_CONFIRMED",ref)
            transition(db, aid, "QUEUED")
            return status(job(db, aid), self.replay)

    def report(self, aid):
        with self.store.connect(False) as db:
            row = job(db, aid)
            if row["status"] not in RESULTS:
                raise Fault("REPORT_NOT_READY")
            return checked_report(db,row,self.replay).public()


def checked_report(db,row,replay=None):
    aid=row["analysis_id"]
    try:
        if not row["result"] or digest(row["result"]) != row["result_hash"]:
            raise ValueError
        config = snapshot(row)
        if config.execution_mode == "REPLAY":
            from .phat_lai import Record
            session = replay_session(replay, config)
            record = Record.model_validate_json(row["result"])
            check_replay_stages(db, aid, record.stages)
            bundle = session.process(aid, config, record.report.scope, saved=record)
        else:
            bundle = Bundle.model_validate_json(row["result"]).audit()
        scope = bundle.document.scope
        if bundle.report.analysis_id != aid or bundle.report.config != config:
            raise ValueError
        check_confirmation(db, aid, scope)
    except (ValueError, TypeError, KeyError, AttributeError):
        raise Fault("INVALID_REPORT",500) from None
    if not db.execute("SELECT 1 FROM events WHERE analysis_id=? AND event=? AND ref=?",
                      (aid,row["status"],row["result_hash"])).fetchone():
        raise Fault("INVALID_REPORT",500)
    return bundle
