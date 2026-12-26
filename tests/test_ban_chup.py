"""Bản chụp hoàn toàn giả, không đọc phiếu hoặc gọi nhà cung cấp."""
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
import unicodedata

import pytest

from backend.app.ban_chup import ArchiveSearch, Grant, PageGrant, input_hash
from backend.app.hop_dong import AnalysisRequest, Snapshot, digest
from backend.app.truy_hoi import LocalSearch, query_texts, retrieve
from backend.app.van_ban import extract, read_text

NOW=datetime(2026,1,1,tzinfo=UTC)
TEXT="Năm 2025, Công ty An Bình đạt doanh thu 500 tỷ đồng."


def sample():
    doc=read_text(AnalysisRequest(request_id="archive",input_type="text",content=TEXT))
    claim=extract(doc,Snapshot()).claims[0]
    pages=[]
    for k,body in (("s1",TEXT.replace("500","350")),("s2",TEXT.replace("2025","2024")),
                   ("s3",None),("s4",None)):
        p=dict(source_id=k,original_url="https://tin.example/"+k,retrieved_at=NOW.isoformat(),
               status={"s3":"METADATA_ONLY","s4":"TIMEOUT"}.get(k,"COMPLETE"))
        if body:p.update(body=body,body_sha256=digest(body),permission_ref="local")
        pages.append(p)
    events=[dict(query_id=claim.claim_id+"-"+kind,query_sha256=digest(text),attempt=1,
                 collected_at=NOW.isoformat(),sources=keys,status="OK")
            for (kind,text),keys in zip(query_texts(claim),[["s1","s2","s3"],["s4","s1"]],strict=True)]
    return doc,claim,dict(version="retrieval-1",permission_ref="local",mode="MOCK",provider="test",
                          input_sha256=input_hash(doc),capture_id="demo",captured_at=NOW.isoformat(),
                          pages=pages,searches=events)


def load(doc,data,**override):
    raw=json.dumps(data).encode() if isinstance(data,dict) else data
    fields=dict(archive_sha256=sha256(raw).hexdigest(),mode="MOCK",reference="local",
                valid_until=NOW+timedelta(hours=2))
    return ArchiveSearch(raw,Grant(**(fields|override)),doc,clock=lambda:NOW)


def test_shared_pool_and_spans():
    doc,claim,data=sample()
    archive=load(doc,data)
    for ranker in ("TFIDF","BM25"):
        out=archive.candidates(doc,claim,Snapshot(ranker=ranker))
        assert {e.source_id for e in out.candidates}=={"s1","s2"} and len(out.candidates)==2
        assert set(out.excluded)=={"s3:METADATA_ONLY","s4:TIMEOUT"}
        assert all(q.provider=="test" and q.collected_at==NOW for q in out.queries)
        assert out.document_id==doc.document_id and out.retrieval_method==ranker
        assert out.archive_sha256==archive.grant.archive_sha256
        assert out.summary.model_dump()==dict(queries_executed=2,search_results=5,
            documents_retrieved=2,candidate_count=2,processing_status="PARTIAL")
        assert [s.content_status for s in out.source_trace]==["COMPLETE","COMPLETE","METADATA_ONLY","TIMEOUT"]
        assert all(s.source_domain=="tin.example" for s in out.source_trace)
        for e in out.candidates:
            e.passage_span.check(next(s.content for s in archive.sources if s.source_id==e.source_id),
                                 e.passage_text)


def test_no_fallback_for_failure_or_missing_event():
    doc,claim,data=sample()
    data["searches"]=data["searches"][:1]
    data["searches"][0].update(sources=[],status="TIMEOUT")
    data["pages"]=[]
    out=load(doc,data).candidates(doc,claim,Snapshot())
    assert [(q.status,q.attempt) for q in out.queries]==[("TIMEOUT",1),("NO_CAPTURE",0)]
    assert not out.candidates
    with pytest.raises(ValueError,match="PROVIDER_REQUIRED"):
        retrieve(doc,claim,(),Snapshot(execution_mode="REPLAY"))
    with pytest.raises(ValueError,match="PROVIDER_MODE"):
        retrieve(doc,claim,(),Snapshot(execution_mode="REPLAY"),provider=LocalSearch(()))


@pytest.mark.parametrize("status",["TIMEOUT","LIMIT","ERROR","NO_CAPTURE","OK"])
def test_archive_empty_vs_failure(status):
    from backend.app.dieu_phoi import run_archive
    doc,claim,data=sample()
    data["pages"]=[]
    for event in data["searches"]:
        event.update(sources=[],status=status)
    if status=="NO_CAPTURE":
        data["searches"]=[]
    result,(trace,)=run_archive("empty",load(doc,data),doc)
    failed=status!="OK"
    assert trace.error_code==("S03_"+status if failed else None)
    assert result.claim_assessments[0].verdict==("PROCESSING_FAILED" if failed else "NO_CONCLUSIVE_EVIDENCE")
    assert result.document_score is None and not trace.verifications


def test_retry_preserves_failed_attempt():
    doc,claim,data=sample()
    first=data["searches"][0]
    data["searches"].insert(0,dict(first,status="TIMEOUT",sources=[]))
    first.update(attempt=2)
    # DEP-22. Thử lại chiếm luôn lượt thứ hai của claim.
    with pytest.raises(ValueError,match="CLAIM_SEARCH_LIMIT"):load(doc,data)
    data["searches"].pop()
    data["pages"].pop()
    archive=load(doc,data)
    pool=archive.candidates(doc,claim,Snapshot())
    assert pool.queries[0].attempt==2 and pool.queries[1].status=="NO_CAPTURE"
    assert pool.summary.queries_executed==2 and pool.summary.processing_status=="PARTIAL"
    assert archive.data.searches[0].status=="TIMEOUT"
    data["searches"][0].update(status="OK")
    with pytest.raises(ValueError,match="INVALID_RETRY"):load(doc,data)


def test_permissions_and_context():
    doc,claim,data=sample()
    archive=load(doc,data)
    for bad in (dict(reference="other"),dict(mode="REPLAY"),dict(valid_until=NOW),
                dict(archive_sha256="0"*64)):
        with pytest.raises(ValueError):load(doc,data,**bad)
    part=read_text(AnalysisRequest(request_id="excerpt",input_type="text",content=TEXT,excerpt=True))
    with pytest.raises(ValueError,match="INPUT_DRIFT"):load(part,data)
    with pytest.raises(ValueError,match="ARCHIVE_CONTEXT"):
        archive.candidates(doc,claim,Snapshot(execution_mode="REPLAY"))
    with pytest.raises(ValueError,match="CLAIM_DRIFT"):
        archive.candidates(doc,claim.model_copy(update={"normalized_claim":"other"}),Snapshot())
    partial=dict(data,input_sha256=input_hash(part))
    with pytest.raises(ValueError,match="SCOPE_NOT_CONFIRMED"):load(part,partial)
    archive.clock=lambda:NOW+timedelta(days=1)
    with pytest.raises(ValueError,match="OUTSIDE_PERMISSION_WINDOW"):
        archive.candidates(doc,claim,Snapshot())
    data["mode"]="REPLAY"
    with pytest.raises(ValueError,match="FIXTURE_IN_REPLAY"):load(doc,data,mode="REPLAY")


@pytest.mark.parametrize("change",[
    lambda d:d.update(ground_truth="SUPPORTED"),
    lambda d:d["pages"][0].update(permission_ref=None),
    lambda d:d["pages"][0].update(body="tampered"),
    lambda d:d["pages"][0].update(retrieved_at="2026-01-01T00:00:00"),
    lambda d:d["pages"][0].update(redirects=["https://tin.example/s1#x"]),
    lambda d:d["pages"][0].update(original_url="http://127.0.0.1"),
    lambda d:d["pages"][2].update(snippet="Không dùng"),
    lambda d:d["pages"][2].update(body="Không dùng"),
    lambda d:d["searches"][0].update(query_sha256="f"*64),
    lambda d:d["searches"][0].update(query_id="C9999-DIRECT"),
    lambda d:d["searches"][0].update(sources=["missing"]),
    lambda d:d["searches"][0].update(sources=["s1","s1"]),
    lambda d:d["searches"][0].update(sources=["s1"]*6),
    lambda d:d["searches"].extend(d["searches"]*5),
    lambda d:d["pages"].append(dict(d["pages"][0],source_id="orphan")),
])
def test_reject_drift(change):
    doc,_,data=sample()
    change(data)
    with pytest.raises(ValueError):load(doc,data)


def test_reject_duplicate_key():
    doc,_,data=sample()
    raw=b'{"mode":"REPLAY",'+json.dumps(data).encode()[1:]
    with pytest.raises(ValueError,match="DUPLICATE_JSON_KEY"):load(doc,raw)


def replay_sample():
    # Fixture ngoại tuyến. Không có yêu cầu mạng tới các địa chỉ kiểm thử.
    doc,claim,data=sample()
    data["mode"]="REPLAY"
    for page in data["pages"]:
        page["original_url"]="https://news.invalid.vn/"+page["source_id"]
    data["pages"][0]["redirects"]=["https://news.invalid.vn/redirected"]
    data["pages"][1]["status"]="PARTIAL"
    rights=tuple(PageGrant(source_id=p["source_id"],reference="local",scope=p["status"],
            final_url=p.get("redirects",[p["original_url"]])[-1],body_sha256=p["body_sha256"],
            valid_from=NOW,valid_until=NOW+timedelta(minutes=10))
            for p in data["pages"] if "body" in p)
    return doc,claim,data,rights


def test_replay_requires_exact_external_permissions():
    doc,claim,data,rights=replay_sample()
    for wrong in ((),rights[:1],rights+rights[:1],rights+(rights[0].model_copy(update={"source_id":"s3"}),)):
        with pytest.raises(ValueError,match="PAGE_PERMISSION_SET"):
            load(doc,data,mode="REPLAY",page_grants=wrong)
    archive=load(doc,data,mode="REPLAY",page_grants=rights)
    assert len(archive.sources)==2
    pool=archive.candidates(doc,claim,Snapshot(execution_mode="REPLAY"))
    source=pool.source_trace[0]
    assert source.original_url.endswith("/s1") and source.final_url.endswith("/redirected")
    assert source.body_sha256==rights[0].body_sha256
    archive.clock=lambda:NOW+timedelta(minutes=10)
    with pytest.raises(ValueError,match="PAGE_PERMISSION_EXPIRED"):
        archive.candidates(doc,claim,Snapshot(execution_mode="REPLAY"))
    with pytest.raises(ValueError,match="PAGE_PERMISSION_EXPIRED"):
        archive.search("missing","DIRECT","x")


@pytest.mark.parametrize("edit",[
    dict(reference="other"),dict(final_url="https://news.invalid.vn/s1"),
    dict(body_sha256="0"*64),dict(scope="PARTIAL"),dict(valid_from=NOW+timedelta(seconds=1))])
def test_page_grant_cannot_be_reused(edit):
    doc,_,data,rights=replay_sample()
    wrong=(rights[0].model_copy(update=edit),rights[1])
    with pytest.raises(ValueError,match="PAGE_PERMISSION_MISMATCH|PAGE_COLLECTION_WINDOW"):
        load(doc,data,mode="REPLAY",page_grants=wrong)


def changed_texts(a,b):
    doc,claim,data=sample()
    for p,body in zip(data["pages"][:2],(a,b),strict=True):
        p.update(body=body,body_sha256=digest(body))
    archive=load(doc,data)
    return archive.candidates(doc,claim,Snapshot())


def test_copy_signals_accent_and_original():
    body=TEXT.replace("500","350")
    out=changed_texts(body,unicodedata.normalize("NFD",body))
    assert {x.source_id for x in out.candidates}=={"s1"}
    assert "s2:DUPLICATE" in out.excluded
    pair,=[p for p in out.copy_signals if p.left=="s1"]
    assert pair.same_text and not pair.same_url and pair.cosine==pytest.approx(1.)
    out=changed_texts(unicodedata.normalize("NFD",TEXT),body)
    assert "s1:SELF" in out.excluded
    assert any(p.left is None and p.right=="s1" and p.same_text for p in out.copy_signals)


def test_cosine_cannot_establish_copying():
    a="Năm 2025, Công ty An Bình trả cho Công ty An Phú 500 tỷ đồng."
    b="Năm 2025, Công ty An Phú trả cho Công ty An Bình 500 tỷ đồng."
    row=changed_texts(a,b)
    pair,=[p for p in row.copy_signals if p.left=="s1"]
    assert pair.cosine==pytest.approx(1.) and not pair.same_text
    assert len({e.evidence_group_id for e in row.candidates})==2
    assert {e.source_id for e in row.candidates}=={"s1","s2"}


def test_copy_indicators_preserve_numeric_and_negation_changes():
    row=changed_texts(TEXT.replace("500","350"),TEXT.replace("đạt","chưa đạt"))
    pair,=[p for p in row.copy_signals if p.left=="s1"]
    assert pair.different_numbers and pair.different_negation_terms and 0<pair.cosine<1
    assert len(row.candidates)==2 and not pair.same_text


def test_backend_only_fresh_intake_rejects_stored_data_and_mixed_modes():
    # Test hợp đồng bằng dữ liệu giả trong RAM, không phải lượt LIVE.
    from backend.app.ban_chup import FreshCapture
    from backend.app.doi_soat_nguon import FreshReceipt, inspect_archive
    doc,claim,stored,rights=replay_sample()
    data=FreshCapture.model_validate_json(json.dumps(dict(stored,mode="LIVE")))
    grant=FreshReceipt(archive_sha256=digest(data.model_dump_json()),mode="LIVE",reference="local",
                       valid_until=NOW+timedelta(hours=1),page_grants=rights)
    source=ArchiveSearch.fresh(data,grant,doc,clock=lambda:NOW)
    assert source.mode=="LIVE"
    assert len(inspect_archive(source,doc)["BM25"][0].assessments)==2
    with pytest.raises(ValueError):
        ArchiveSearch(data.model_dump_json().encode(),grant,doc,clock=lambda:NOW)
    with pytest.raises(ValueError,match="LIVE_CONTEXT"):
        ArchiveSearch.fresh(load(doc,stored,mode="REPLAY",page_grants=rights).data,grant,doc,clock=lambda:NOW)
    with pytest.raises(ValueError,match="ARCHIVE_HASH"):
        ArchiveSearch.fresh(data.model_copy(update={"capture_id":"other"}),grant,doc,clock=lambda:NOW)
    with pytest.raises(ValueError,match="PAGE_PERMISSION_SET"):
        ArchiveSearch.fresh(data,grant.model_copy(update={"page_grants":()}),doc,clock=lambda:NOW)
    source.clock=lambda:NOW+timedelta(minutes=11)
    with pytest.raises(ValueError,match="PAGE_PERMISSION_EXPIRED"):
        inspect_archive(source,doc)


def test_summary_and_provenance_survive_serialization():
    from backend.app.truy_hoi import CandidateEvidenceSet
    doc,claim,data=sample()
    archive=load(doc,data)
    pool=archive.candidates(doc,claim,Snapshot())
    assert CandidateEvidenceSet.model_validate_json(pool.model_dump_json())==pool
    raw=pool.model_dump(mode="json")
    raw["summary"]["candidate_count"]+=1
    with pytest.raises(ValueError,match="SEARCH_SUMMARY_DRIFT"):
        CandidateEvidenceSet.model_validate_json(json.dumps(raw))
    raw["source_trace"].pop()
    with pytest.raises(ValueError,match="SOURCE_TRACE_DRIFT"):
        CandidateEvidenceSet.model_validate_json(json.dumps(raw))


def test_neutral_query_omits_entire_quantity_preserving_date_and_unit():
    raw="Quý III/2025, Công ty An Bình đạt doanh thu 1.234,56 tỷ đồng."
    doc=read_text(AnalysisRequest(request_id="quarter",input_type="text",content=raw))
    claim,=extract(doc,Snapshot()).claims
    direct,neutral=query_texts(claim)
    assert direct[1]==raw and neutral[1]==raw.replace("1.234,56 ","")


def test_unsent_limit_only_allowed_in_fresh_capture():
    from backend.app.ban_chup import FreshCapture
    from backend.app.doi_soat_nguon import FreshReceipt
    doc,claim,data=sample()
    data["pages"]=[]
    for event in data["searches"]:
        event.update(status="LIMIT",sources=[],attempt=0)
    for mode in ("MOCK","REPLAY"):
        with pytest.raises(ValueError,match="INVALID_UNSENT_QUERY"):
            load(doc,dict(data,mode=mode),mode=mode)
    data["mode"]="LIVE"
    capture=FreshCapture.model_validate_json(json.dumps(data))
    grant=FreshReceipt(archive_sha256=digest(capture.model_dump_json()),mode="LIVE",reference="local",
                       valid_until=NOW+timedelta(hours=1))
    source=ArchiveSearch.fresh(capture,grant,doc,clock=lambda:NOW)
    pool=source.candidates(doc,claim,Snapshot(execution_mode="LIVE"))
    assert all(q.status=="LIMIT" and q.attempt==0 for q in pool.queries)
    assert pool.summary.queries_executed==0 and pool.summary.processing_status=="FAILED"
    for bad in (dict(status="OK"), dict(sources=["x"]), dict(status="ERROR")):
        invalid=[dict(data["searches"][0],**bad)]
        with pytest.raises(ValueError,match="INVALID_UNSENT_QUERY"):
            FreshCapture.model_validate_json(json.dumps(dict(data,searches=invalid)))
    first=data["searches"][0]
    for prior in (first,dict(first,status="TIMEOUT",attempt=1)):
        with pytest.raises(ValueError,match="INVALID_UNSENT_QUERY"):
            FreshCapture.model_validate_json(json.dumps(dict(data,searches=[prior,first])))
