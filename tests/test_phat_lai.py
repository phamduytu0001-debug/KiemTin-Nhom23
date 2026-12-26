"""S08 REPLAY bằng kho tạm tự tạo. Không dùng dữ liệu đã thu hay nhà cung cấp."""
from dataclasses import replace
from datetime import datetime, timedelta, UTC
import json

from fastapi.testclient import TestClient
import pytest

from backend.app.api import create_app
from backend.app.ban_chup import Capture, Page, PageGrant, SearchEvent, input_hash
from backend.app.doi_soat_nguon import Receipt, RegistryEntry
from backend.app.hop_dong import AnalysisRequest, Snapshot, digest, LABELS
from backend.app.kho import Database, Fault, totals
from backend.app.nguon_html import Article, adapt_article
from backend.app.phat_lai import Permit, Replay
from backend.app.tac_vu import Queue, job
from backend.app.tong_hop import pair_hash
from backend.app.truy_hoi import query_texts
from backend.app.van_ban import extract, read_text
from backend.app.worker import Worker
from backend.app.xac_minh import Prediction

API = "/api/v1/analyses"
TEXT = "Năm 2025, Công ty An Bình đạt doanh thu 500 tỷ đồng."
BODY = TEXT.replace("500", "350")


def fixture(root, *, url=False, partial=False, registry=None):
    at = datetime.now(UTC) - timedelta(minutes=1)
    end = at + timedelta(hours=1)
    def make(sid, text):
        target = "https://news.invalid.vn/"+sid
        page = Page(source_id=sid, original_url=target, retrieved_at=at, status="COMPLETE",
                    body=text, body_sha256=digest(text), permission_ref="local")
        rights = PageGrant(source_id=sid, reference="local", final_url=target, scope="COMPLETE",
                           body_sha256=digest(text), valid_from=at, valid_until=end)
        return page, rights
    news, consent = make("article", TEXT)
    page, rights = make("report", BODY)
    request = AnalysisRequest(request_id="test", execution_mode="REPLAY", input_type="url" if url else "text",
                              content=news.original_url if url else TEXT, excerpt=partial and not url)
    if url:
        article = Article(news.original_url, news.final_url, at, TEXT, None, 0)
        info = dict(article=news, input_grant=consent, verified_full_sha256=None if partial else digest(TEXT))
        doc = adapt_article(request, article, verify=lambda _: consent,
                            verified_full_sha256=info["verified_full_sha256"]).document
    else:
        doc = read_text(request)
        info = dict(text=TEXT, excerpt=partial)
    whole = read_text(AnalysisRequest(input_type="text", content=TEXT, request_id="whole"))
    claim, = extract(whole, Snapshot()).claims
    events = tuple(SearchEvent(query_id=claim.claim_id+"-"+k,query_sha256=digest(q),collected_at=at,
                               status="OK", sources=(page.source_id,), attempt=1) for k,q in query_texts(claim))
    capture = Capture(version="retrieval-1", mode="REPLAY", provider="offline-fixture", capture_id="mockcase",
                      permission_ref="review", captured_at=at, input_sha256=input_hash(doc),
                      pages=(page,), searches=events)
    raw = capture.model_dump_json()
    key = digest(raw)
    entry = RegistryEntry(source_id="report", publisher="Nguồn giả lập", entity="An Bình",
                          kind="AUDITED_STATEMENT", review_ref="example")
    receipt = Receipt(archive_sha256=key, mode="REPLAY", reference="review", valid_until=end,
                      page_grants=(rights,), registry=(entry,))
    permit = Permit(receipt=receipt, allow_internal_report=True, **info)
    for name, data in (("ban_chup",raw),("phep_phat_lai",permit.model_dump_json())):
        folder = root/name
        folder.mkdir()
        (folder/(key+".json")).write_bytes(data.encode())
    return Database(root/"queue.sqlite"), Replay(root,key,registry), request


def tick(store,replay):
    with Worker(store,replay=replay).session() as worker:
        assert worker.tick()


@pytest.mark.parametrize("url",[True,False])
@pytest.mark.parametrize("partial",[True,False])
def test_offline_job_and_reload(tmp_path,url,partial):
    db,r,req=fixture(tmp_path,url=url,partial=partial)
    with TestClient(create_app(db,replay=r)) as api:
        assert api.get("/api/v1/health").json()["live_enabled"] is False
        assert api.get("/api/v1/models").json()["models"]==[]
        created = api.post(API,json=req.model_dump())
        assert created.status_code==202 and created.json()["execution_mode"]=="REPLAY"
        aid=created.json()["analysis_id"]
        assert api.post(API,json=req.model_dump()).json()["analysis_id"]==aid
        tick(db,r)
        path=API+"/"+aid
        if partial:
            state=api.get(path).json()
            assert state["status"]=="WAITING_USER" and state["confirmation"]["extracted"]==TEXT
            with db.connect(False) as sql:
                assert sql.execute("SELECT stage FROM artifacts").fetchone()[0]=="S01"
                assert TEXT not in str(dict(job(sql,aid)))
            assert api.post(path+"/confirm",json=dict(token="0"*64,accept_limited_scope=True)).status_code==409
            token=state["confirmation"]["token"]
            assert api.post(path+"/confirm",json=dict(token=token,accept_limited_scope=True)).status_code==202
            tick(Database(db.path),r)
        assert api.get(path).json()["status"]=="PARTIAL_RESULT"
        data=api.get(path+"/report").json()
        assert data["execution_mode"]=="REPLAY" and data["network_calls"]==0
        assert data["archive_sha256"]==r.key and data["captured_at"]
        assert data["report"]["scope"]["user_confirmed"] is partial
        assert data["report"]["document_score"] is None
        assert data["traces"][0]["verifications"][0]["status"]=="FAILED"
        assert data["traces"][0]["verifications"][0]["label"] is None
        assert Queue(db,replay=r).report(aid)==data
        with db.connect(False) as sql:
            assert totals(sql)==(0,0)
            rows=list(sql.execute("SELECT * FROM artifacts ORDER BY stage"))
            assert [x["stage"] for x in rows]==["S01","S02","S03","S04","S05"]
            stored=str(dict(job(sql,aid)))+str([dict(x) for x in rows])
            assert BODY not in stored and TEXT not in stored and "news.invalid.vn" not in stored
        with pytest.raises(Fault, match="REPLAY_UNAVAILABLE"):
            Queue(db).report(aid)


@pytest.mark.parametrize("change",["drift","removed","expired","source","wrong_mode","grant","gt"])
def test_recheck_before_read(tmp_path,change):
    store,r,req=fixture(tmp_path)
    queue=Queue(store,replay=r)
    aid=queue.submit(req)["analysis_id"]
    tick(store,r)
    path=tmp_path/"phep_phat_lai"/(r.key+".json")
    data=json.loads(path.read_bytes())
    if change=="expired":
        r=replace(r,clock=lambda:datetime.now(UTC)+timedelta(days=1))
    elif change=="removed":
        path.rename(path.with_suffix(".quarantine"))
    elif change=="source":
        (tmp_path/"ban_chup"/(r.key+".json")).write_bytes(b"{}")
    else:
        if change=="wrong_mode":
            data["receipt"]["mode"]="MOCK"
        elif change=="grant":
            data["receipt"]["page_grants"]=[]
        elif change=="gt":
            data["label"]="SUPPORTED"
        else:
            data["receipt"]["registry"][0]["review_ref"]="new"
        path.write_text(json.dumps(data),encoding="utf8")
    with TestClient(create_app(store,replay=r)) as api:
        state = api.get(API+"/"+aid).json()
        assert state["status"] == "PARTIAL_RESULT" and not state["report_available"]
        assert state["report_error_code"] == "REPLAY_UNAVAILABLE"
        rep=api.get(API+"/"+aid+"/report")
        assert rep.status_code==403 and rep.json()=={"error_code":"REPLAY_UNAVAILABLE"}


def test_queue_never_falls_back_or_uses_changed_grant(tmp_path):
    db,r,req=fixture(tmp_path)
    with TestClient(create_app(db,replay=r)) as api:
        for wrong in (dict(content=BODY), dict(execution_mode="MOCK"), dict(execution_mode="LIVE"),
                      dict(model_id="M01"), dict(excerpt=True), dict(key=r.key)):
            assert api.post(API,json=req.model_dump()|wrong).status_code==422
    queue=Queue(db,replay=r)
    aid=queue.submit(req)["analysis_id"]
    p=tmp_path/"phep_phat_lai"/(r.key+".json")
    p.write_bytes(p.read_bytes()+b" ")
    tick(db,r)
    assert queue.get(aid)["error_code"]=="REPLAY_UNAVAILABLE"
    assert not queue.get(aid)["report_available"]


def test_status_cannot_leak_expired_article(tmp_path):
    db,r,req=fixture(tmp_path,url=True,partial=True)
    aid=Queue(db,replay=r).submit(req)["analysis_id"]
    tick(db,r)
    late=replace(r,clock=lambda:datetime.now(UTC)+timedelta(days=1))
    with TestClient(create_app(db,replay=late)) as api:
        status=api.get(API+"/"+aid)
        assert status.status_code==403 and TEXT not in status.text
        assert api.post(API+"/"+aid+"/cancel").json()["status"]=="CANCELLED"


def test_replay_does_not_repeat_inference_or_change_ranker(tmp_path):
    class Registry:
        pin="a"*64
        device="cpu"
        calls=0
        def resolve(self,mid):
            from types import SimpleNamespace
            assert mid in ("M01",None)
            return SimpleNamespace(model_id="M01",checkpoint_sha256="b"*64)
        def predictor(self,m):
            def infer(claim,evidence):
                self.calls+=1
                assert (claim,evidence)==(TEXT,BODY)
                return Prediction(m.model_id,m.checkpoint_sha256,pair_hash(claim,evidence),LABELS,(.02,.93,.05),True)
            return infer
    stub=Registry()
    db,r,req=fixture(tmp_path,registry=stub,partial=True)
    queue=Queue(db,replay=r)
    aid=queue.submit(req)["analysis_id"]
    tick(db,r)
    queue.confirm(aid,queue.get(aid)["confirmation"]["token"])
    tick(db,replace(r,ranker="BM25"))
    for _ in range(2):
        data=queue.report(aid)["report"]
        assert data["config"]["ranker"]=="TFIDF"
        assert data["assessed_content_score"]==pytest.approx(3.5)
        assert data["document_score"] is None
    assert stub.calls==1
    stub.device="cuda"
    with pytest.raises(Fault,match="REPLAY_UNAVAILABLE"):
        queue.report(aid)
    stub.device="cpu"
    with db.connect() as sql:
        sql.execute("DELETE FROM artifacts WHERE stage='S03'")
    with pytest.raises(Fault,match="INVALID_REPORT"):
        queue.report(aid)


@pytest.mark.parametrize("fault", ["missing", "event", "duplicate", "corrupt"])
def test_reject_broken_resume_before_s02(tmp_path, fault):
    db,r,req = fixture(tmp_path,partial=True)
    queue = Queue(db,replay=r)
    aid = queue.submit(req)["analysis_id"]
    tick(db,r)
    queue.confirm(aid, queue.get(aid)["confirmation"]["token"])
    with db.connect() as sql:
        if fault == "missing":
            sql.execute("DELETE FROM artifacts")
        elif fault == "event":
            sql.execute("DELETE FROM events WHERE event='STAGE_SAVED'")
        elif fault == "duplicate":
            from backend.app.tac_vu import event
            event(sql, aid, "SCOPE_CONFIRMED", "unrelated")
        else:
            sql.execute("UPDATE artifacts SET data='{}'")
    tick(db,r)
    assert queue.get(aid)["status"] == "FAILED"
    with db.connect(False) as sql:
        assert not sql.execute("SELECT 1 FROM events WHERE stage='S02'").fetchone()


@pytest.mark.parametrize("partial", [True,False])
@pytest.mark.parametrize("target", ["stage","confirmation"])
def test_read_requires_consistent_event_history(tmp_path,partial,target):
    from backend.app.tac_vu import event
    db,r,req = fixture(tmp_path,partial=partial)
    queue = Queue(db,replay=r)
    aid = queue.submit(req)["analysis_id"]
    tick(db,r)
    if partial:
        queue.confirm(aid, queue.get(aid)["confirmation"]["token"])
        tick(db,r)
    with db.connect() as sql:
        if target == "stage":
            sql.execute("UPDATE events SET ref='other' WHERE event='STAGE_SAVED' AND stage='S04'")
        else:
            event(sql, aid, "SCOPE_CONFIRMED", "unrelated")
    with pytest.raises(Fault,match="INVALID_REPORT"):
        queue.report(aid)


def test_cached_view_rechecks_input_grant(tmp_path):
    from backend.app.tac_vu import checked_report
    db,r,req = fixture(tmp_path,url=True)
    path = tmp_path/"phep_phat_lai"/(r.key+".json")
    data = json.loads(path.read_bytes())
    now = datetime.now(UTC)
    data["input_grant"]["valid_until"] = (now+timedelta(minutes=1)).isoformat()
    path.write_text(json.dumps(data),encoding="utf8")
    r = replace(r,clock=lambda:now)
    aid = Queue(db,replay=r).submit(req)["analysis_id"]
    tick(db,r)
    with db.connect(False) as sql:
        view = checked_report(sql,job(sql,aid),r)
    now += timedelta(minutes=2)
    view.archive.check_time()  # Quyền trang bằng chứng vẫn còn.
    with pytest.raises(Fault,match="REPLAY_UNAVAILABLE"):
        view.public()


def test_cli_separate_database_and_worker(tmp_path,monkeypatch):
    from M03 import chay
    from types import SimpleNamespace
    root = tmp_path/"kiem-local"
    root.mkdir()
    _,r,_ = fixture(root,partial=True,url=True)
    monkeypatch.setattr(chay,"DB_PATH",tmp_path/"mock.sqlite")
    opts = ["--phien-thu","local","--ban-chup",r.key]

    def worker(argv, **kwargs):
        args = argv[argv.index("worker"):]
        assert args == ["worker",*opts]
        assert chay.main(args)["processed"]
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(chay.subprocess,"run",worker)
    first = chay.main(["phat-lai",*opts])
    aid = first["analysis_id"]
    assert first["status"] == "WAITING_USER"
    state = chay.main(["status",aid,*opts])
    last = chay.main(["confirm",aid,"--token",state["confirmation"]["token"],*opts])
    assert last["status"] == "PARTIAL_RESULT" and last["document_score"] is None
    assert chay.main(["report",aid,*opts])["execution_mode"] == "REPLAY"
    assert (root/"phat_lai"/(r.key+".sqlite")).is_file()
    assert not list(tmp_path.rglob("mock.sqlite"))


@pytest.mark.parametrize("args", [["phat-lai"], ["demo","--ban-chup","a"*64],
                                  ["phat-lai","--ban-chup","../anything"]])
def test_cli_rejects_mixed_modes_before_storage(tmp_path,monkeypatch,args):
    from M03 import chay
    monkeypatch.setattr(chay,"DB_PATH",tmp_path/"mock.sqlite")
    with pytest.raises(SystemExit) as err:
        chay.main(args)
    assert err.value.code == 2 and not list(tmp_path.iterdir())


def test_single_worker_per_runtime_across_modes(tmp_path):
    db,r,req = fixture(tmp_path)
    other = Database(tmp_path/"phat_lai"/("f"*64+".sqlite"))
    mock = Database(tmp_path/"mock.sqlite")
    aid = Queue(db,replay=r).submit(req)["analysis_id"]
    with Worker(db,replay=r).session() as worker:
        assert worker.claim()
        for competing in (Worker(other,replay=replace(r,key="f"*64)),Worker(mock)):
            with pytest.raises(Fault,match="WORKER_LOCKED"):
                with competing.session():
                    pytest.fail("second worker")
        assert Queue(db,replay=r).get(aid)["status"] == "RUNNING"
    with Worker(mock).session() as worker:
        assert not worker.tick()
    with Worker(db,replay=r).session() as restarted:
        assert not restarted.tick()
        assert Queue(db,replay=r).get(aid)["status"] == "INTERRUPTED"


def test_interruption_after_confirmation_does_not_repeat_s01(tmp_path):
    db,r,req = fixture(tmp_path,partial=True)
    q = Queue(db,replay=r)
    aid = q.submit(req)["analysis_id"]
    tick(db,r)
    q.confirm(aid,q.get(aid)["confirmation"]["token"])
    with Worker(db,replay=r).session() as worker:
        assert worker.claim()
    with Worker(Database(db.path),replay=r).session() as worker:
        assert not worker.tick()
    assert q.submit(req)["status"] == "INTERRUPTED"
    with db.connect(False) as sql:
        assert [a[0] for a in sql.execute("SELECT stage FROM artifacts")] == ["S01"]
        assert job(sql,aid)["scope_doc"] is None
        assert totals(sql) == (0,0)


@pytest.mark.parametrize("value",[1,"true",False,None])
def test_grant_needs_explicit_boolean_before_submission(tmp_path,value):
    db,r,req = fixture(tmp_path)
    path = tmp_path/"phep_phat_lai"/(r.key+".json")
    permit = json.loads(path.read_bytes())
    permit["allow_internal_report"] = value
    path.write_text(json.dumps(permit),encoding="utf8")
    with pytest.raises(Fault,match="REPLAY_UNAVAILABLE"):
        Queue(db,replay=r).submit(req)
    with db.connect(False) as sql:
        assert sql.execute("SELECT count(*) FROM jobs").fetchone()[0] == 0
