"""Kiểm thử API/worker độc lập benchmark. Từng ca có SQLite tạm riêng."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient
import pytest

from backend.app.api import create_app
from backend.app import dieu_phoi, mo_phong
from backend.app.hop_dong import AnalysisRequest, digest
from backend.app.kho import Database, Fault, Budget, totals
from backend.app.tac_vu import Queue, QUEUE_LIMIT, job
from backend.app.worker import Worker

URL = "/api/v1/analyses"
REQ = dict(request_id="id_1",input_type="url",content=mo_phong.FULL)


@pytest.fixture
def db(tmp_path):
    return Database(tmp_path / "test.sqlite")


@pytest.fixture
def client(db):
    with TestClient(create_app(db)) as c:
        yield c


def submit(db, key="first"):
    return Queue(db).submit(AnalysisRequest(**{**REQ,"request_id":key}))["analysis_id"]


def tick(db):
    with Worker(db).session() as w:
        return w.tick()


def test_full_api_and_trace(client,db):
    assert client.get("/api/v1/health").json()["live_enabled"] is False
    assert client.get("/api/v1/models").json()["models"] == []
    assert client.get(URL+"/bad").status_code == 404
    new = client.post(URL,json=REQ)
    assert new.status_code==202 and new.json()["status"]=="QUEUED"
    aid = new.json()["analysis_id"]
    path = URL+"/"+aid
    assert client.get(path+"/report").status_code == 409
    assert tick(db)
    status = client.get(path).json()
    assert status["status"]=="COMPLETED_WITH_WARNING" and status["progress"]["finished"]==1
    bundle = client.get(path+"/report").json()
    assert bundle["report"]["document_score"]==59 and bundle["execution_mode"]=="MOCK"
    assert client.post(path+"/cancel").status_code==409
    assert client.post(URL,json=REQ).json()["analysis_id"]==aid
    assert not tick(db)
    with db.connect(False) as sql:
        assert job(sql,aid)["payload"] is None
        rows=sql.execute("SELECT * FROM artifacts ORDER BY stage").fetchall()
        assert [r["stage"] for r in rows]==["S01","S02","S03","S04","S05"]
        assert all(digest(r["data"])==r["sha256"] for r in rows)
        logs=[tuple(r) for r in sql.execute("SELECT * FROM events")]
        assert "Giả Lập" not in repr(logs) and REQ["content"] not in repr(logs)
        assert totals(sql)==(0,0)


def test_no_secrets_or_ground_truth(client):
    for bad in ({"model_id":"PRIVATE/path"},{"label":"PRIVATE"},{"context":"PRIVATE"},
                {"execution_mode":"LIVE"},{"input_type":"url","content":"http://PRIVATE/"}):
        r=client.post(URL,json={**REQ,**bad})
        assert r.status_code==422 and "PRIVATE" not in r.text
    assert client.get(URL+"/other").status_code==404


def test_link_in_text_never_fetched(db,client):
    s="https://mau.example/toan-van\nBản tin có số 8."
    aid=client.post(URL,json={**REQ,"input_type":"text","content":s}).json()["analysis_id"]
    tick(db)
    data=Queue(db).report(aid)
    assert data["document"]["normalized_text"]==s and data["report"]["document_score"] is None


def test_parallel_clicks_and_cap(db):
    with ThreadPoolExecutor(6) as pool:
        ids=list(pool.map(lambda _:submit(db),range(12)))
    assert len(set(ids))==1
    with pytest.raises(Fault,match="CONFLICT"):
        Queue(db).submit(AnalysisRequest(input_type="text",content="khác",request_id="first"))
    for i in range(QUEUE_LIMIT-1):
        submit(db,str(i))
    with pytest.raises(Fault,match="QUEUE_FULL"):
        submit(db,"more")
    assert Queue(db).cancel(ids[0])["status"]=="CANCELLED"
    assert submit(db,"more")!=ids[0]


@pytest.mark.parametrize("data",[
    {"content":mo_phong.PARTIAL},
    {"input_type":"text","excerpt":True,"content":mo_phong.ARTICLE}
])
def test_partial_reload_and_explicit_consent(client,db,data):
    aid=client.post(URL,json={**REQ,**data}).json()["analysis_id"]
    path=URL+"/"+aid
    tick(db)
    assert not tick(Database(db.path))
    state=client.get(path).json()
    assert state["status"]=="WAITING_USER" and not state["report_available"]
    confirmation=state["confirmation"]
    assert "Giả Lập" in confirmation["extracted"]
    payload={"token":confirmation["token"],"accept_limited_scope":True}
    for diff,code in (({"token":"0"*64},409),({"accept_limited_scope":False},422),({"scope":"FULL_INPUT"},422)):
        assert client.post(path+"/confirm",json={**payload,**diff}).status_code==code
    assert client.post(path+"/confirm",json=payload).status_code==202
    assert client.post(path+"/confirm",json=payload).status_code==409
    tick(Database(db.path))
    r=client.get(path+"/report").json()["report"]
    assert r["scope"]["user_confirmed"] and r["scope"]["confirmation_ref"]
    assert r["scope"]["assessment_scope"]==confirmation["scope"]
    assert r["assessed_content_score"] is not None and r["document_score"] is None
    with db.connect() as sql:
        sql.execute("DELETE FROM events WHERE event='SCOPE_CONFIRMED'")
    assert client.get(path+"/report").status_code==500


def test_cancel_while_waiting(client,db):
    path=URL+"/"+client.post(URL,json={**REQ,"content":mo_phong.PARTIAL}).json()["analysis_id"]
    tick(db)
    assert client.post(path+"/cancel").json()["status"]=="CANCELLED"
    assert client.post(path+"/cancel").json()["status"]=="CANCELLED"
    assert client.get(path+"/report").status_code==409 and not tick(db)


def test_cancel_at_last_boundary(db,monkeypatch):
    aid=submit(db)
    original=dieu_phoi.run
    def interrupted(*args,**kwargs):
        result=original(*args,**kwargs)
        assert Queue(db).cancel(aid)["status"]=="CANCEL_REQUESTED"
        return result
    monkeypatch.setattr(dieu_phoi,"run",interrupted)
    tick(db)
    assert Queue(db).get(aid)["status"]=="CANCELLED"
    with pytest.raises(Fault,match="NOT_READY"):
        Queue(db).report(aid)


def test_no_duplicate_worker_or_replay(db):
    aid=submit(db)
    with Worker(db).session() as w:
        assert w.claim()
        with pytest.raises(Fault,match="WORKER_LOCKED"):
            tick(Database(db.path))
        with pytest.raises(Fault,match="BUSY"):
            w.tick()
        assert Queue(db).get(aid)["status"]=="RUNNING"
        Queue(db).cancel(aid)
    assert not tick(db)
    assert Queue(db).get(aid)["status"]=="INTERRUPTED"
    assert submit(db)==aid and not tick(db)
    assert submit(db,"new")!=aid and tick(db)


def test_crash_between_stages_and_pending_budget(db):
    aid=submit(db)
    # Tiến trình con chỉ thao tác với DB tạm riêng của ca kiểm thử.
    code = """
import sys,os
sys.path.insert(0,'.')
from backend.app.kho import Database,Budget
from backend.app.worker import Worker
from backend.app import dieu_phoi
db=Database(sys.argv[1])
def crash(*a):
    Budget(db,approved_vnd=100).reserve(sys.argv[2],"MOCK_SEARCH",60)
    os._exit(12)
dieu_phoi.retrieve=crash
with Worker(db).session() as w:
    w.tick()
"""
    proc=subprocess.run([sys.executable,"-I","-B","-X","utf8","-c",code,str(db.path),aid],
                        cwd=Path(__file__).resolve().parents[1],timeout=30)
    assert proc.returncode==12
    assert not tick(Database(db.path))
    assert Queue(db).get(aid)["status"]=="INTERRUPTED"
    with db.connect(False) as sql:
        assert {r[0] for r in sql.execute("SELECT stage FROM artifacts")}=={"S01","S02"}
        assert totals(sql)==(0,60)
        assert sql.execute("SELECT state FROM api_usage").fetchone()[0]=="PENDING_RECONCILIATION"


def test_failed_and_partial_do_not_invent_predictions(db,monkeypatch):
    aid=submit(db)
    def timeout(*a):
        raise TimeoutError("PRIVATE")
    monkeypatch.setattr(dieu_phoi,"retrieve",timeout)
    tick(db)
    assert Queue(db).get(aid)["status"]=="PARTIAL_RESULT"
    bundle=Queue(db).report(aid)
    assert "PRIVATE" not in str(bundle) and bundle["report"]["document_score"] is None
    other=submit(db,"second")
    with db.connect() as sql:
        sql.execute("UPDATE jobs SET snapshot='{}' WHERE analysis_id=?",(other,))
    tick(db)
    status=Queue(db).get(other)
    assert status["status"]=="FAILED" and status["error_code"]=="DATA_CONTRACT"


def test_forged_report_refused_even_with_matching_hash(db):
    aid=submit(db)
    tick(db)
    with db.connect() as sql:
        raw=job(sql,aid)["result"]
        other=raw.replace('"document_score":59.0','"document_score":99.0')
        assert raw!=other
        sql.execute("UPDATE jobs SET result=?,result_hash=?",(other,digest(other)))
    with pytest.raises(Fault,match="INVALID_REPORT"):
        Queue(db).report(aid)


def test_recovery_is_read_only_and_rejects_missing_artifact(db):
    from M03.kiem_tra import inventory
    first=submit(db)
    tick(db)
    other=submit(db,"waiting")
    inventory(db.path)
    assert Queue(db).get(other)["status"]=="QUEUED"
    with db.connect() as sql:
        sql.execute("DELETE FROM artifacts WHERE analysis_id=? AND stage='S02'",(first,))
    with pytest.raises(SystemExit,match="công đoạn"):
        inventory(db.path)


def test_missing_publication_event(db):
    aid=submit(db)
    tick(db)
    with db.connect() as sql:
        sql.execute("DELETE FROM events WHERE event='COMPLETED_WITH_WARNING'")
    with pytest.raises(Fault,match="INVALID_REPORT"):
        Queue(db).report(aid)
