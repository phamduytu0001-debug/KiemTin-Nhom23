"""T02/T03 trên văn bản tự tạo, không có đầu vào chuẩn từ benchmark."""
from datetime import datetime, UTC
import unicodedata

import pytest
from pydantic import ValidationError

from backend.app import dieu_phoi as core, mo_phong as mock
from backend.app.hop_dong import AnalysisRequest, NewsDocument, Scope, Snapshot, digest
from backend.app.truy_hoi import rankings, query_texts, retrieve
from backend.app.van_ban import extract, read_text

CFG=Snapshot()


def request(s, kind="text", **kwargs):
    return AnalysisRequest(input_type=kind,content=s,request_id="r1",**kwargs)


def test_s01_normalize_technical_only():
    raw=unicodedata.normalize("NFD","  TS. An chưa tăng 7,5%.\r\n\r\n  Nếu đủ vốn, dự kiến tăng 8%. ")
    doc=read_text(request(raw))
    assert doc.normalized_text=="TS. An chưa tăng 7,5%.\nNếu đủ vốn, dự kiến tăng 8%."
    assert doc.raw_sha256==digest(raw) and len(doc.blocks)==2
    for b in doc.blocks:
        assert b.text==doc.normalized_text[b.start:b.end]
        assert b.text==unicodedata.normalize("NFC",raw[b.raw_span.start:b.raw_span.end].strip())
    cs=extract(doc,CFG).claims
    assert len(cs)==2 and "7,5%" in cs[0].quantities
    assert "chưa" in cs[0].normalized_claim and "dự kiến" in cs[1].normalized_claim


@pytest.mark.parametrize("n",[15000,15001,30000])
def test_no_truncation(n):
    tail=" Đính chính ngày 03/05/2026."
    doc=read_text(request("a"*(n-len(tail))+tail))
    assert len(doc.normalized_text)==n and doc.normalized_text.endswith(tail)
    assert ("LONG_TEXT" in doc.warnings)==(n>15000)


def test_unsafe_or_out_of_scope_inputs():
    for bad in (" ","a"*30001):
        with pytest.raises(ValidationError):request(bad)
    for extra in ({"ground_truth":"SUPPORTED"},{"labels":[0]},{"context":"không được"}, {"mode":"other"}):
        with pytest.raises(ValidationError):request("Bài thử",**extra)
    for url in ("file:///abc","http://localhost","https://mau.example@other.example","https://mau.example/toan-van?x=1"):
        with pytest.raises(ValueError,match="ALLOWLIST"):core.run("a",request(url,"url"),CFG)
    for option in ({"model_id":"../../x.pt"},{"execution_mode":"LIVE"},{"execution_mode":"REPLAY"}):
        with pytest.raises(ValueError):core.run("a",request("Thử",**option),CFG)


def test_dedup_context_order_and_top5():
    text="Đảo A tăng 10%. Đảo A tăng 10%. Đảo A không tăng 10%. Họ có 2 trạm. Tôi thích nơi này."
    text+="".join(f" Năm 202{i}, đảo A tăng {i}%." for i in range(6))
    doc=read_text(request(text))
    result=core.run("a",request(text),CFG)
    assert result.claims==extract(doc,CFG)
    assert len(result.claims.claims[0].original_spans)==2
    assert result.claims.claims[2].checkability_status=="CONTEXT_REQUIRED"
    assert not result.claims.claims[2].selected
    c=result.report.coverage
    assert (c.detected,c.selected,c.attempted,c.verified)==(9,5,5,0)
    assert result.report.assessed_content_score is None
    assert all(p.probabilities is None for t in result.traces for p in t.verifications)
    assert len(result.traces)==5


def test_empty_denominator_and_table():
    x=core.run("a",request("Tôi thích nơi này."),CFG)
    assert x.report.coverage.detected==0 and x.report.coverage.weighted is None
    assert x.report.coverage.verified_ratio is None and x.report.document_score is None
    y=core.run("a",request("Năm | Số liệu\n2026 | 85,5%"),CFG)
    assert "TABLE_REQUIRES_CONTEXT" in y.document.warnings and not y.traces


def test_retrieval_same_corpus_and_scope():
    doc=read_text(request(mock.ARTICLE))
    claim=extract(doc,CFG).claims[0]
    pool=retrieve(doc,claim,mock.ARCHIVE,CFG)
    assert len(pool.queries)==2 and len(pool.candidates)==3
    assert all(x.tfidf>0 and x.bm25>0 for x in pool.candidates)
    assert [x.tfidf for x in pool.candidates]==sorted([x.tfidf for x in pool.candidates],reverse=True)
    b=retrieve(doc,claim,mock.ARCHIVE,Snapshot(ranker="BM25"))
    assert {x.source_id for x in b.candidates}=={x.source_id for x in pool.candidates}
    assert [x.bm25 for x in b.candidates]==sorted([x.bm25 for x in b.candidates],reverse=True)
    assert rankings("xyz",["abc"])==[(0.,0.)]
    self_doc=read_text(request(mock.ARCHIVE[0].content))
    own=retrieve(self_doc,extract(self_doc,CFG).claims[0],mock.ARCHIVE,CFG)
    assert "S1:SELF" in own.excluded
    money=extract(read_text(request("Năm 2025, doanh thu đạt 500 tỷ đồng.")),CFG).claims[0]
    direct,neutral=query_texts(money)
    assert "500" in direct[1] and "500" not in neutral[1] and "2025" in neutral[1]


def test_mock_end_to_end_and_diagnostics():
    events=[]
    x=core.run("a",request(mock.FULL,"url"),CFG,progress=lambda *p:events.append(p))
    assert list(dict.fromkeys(e[0] for e in events))==["S01","S02","S03","S04","S05","S06"]
    assert x.report.document_score==59.0 and x.report.verdict=="MIXED_ACCURACY"
    assert x.report.coverage.verified==2 and x.execution_mode=="MOCK"
    z=core.Bundle.model_validate_json(x.model_dump_json()).audit()
    assert z==x and x==core.run("a",request(mock.FULL,"url"),CFG)
    assert all(any(a.eligibility=="REJECTED" for a in t.assessments) for t in x.traces)
    items=[p for t in x.public()["traces"] for p in t["verifications"]]
    assert all(p["margin"]==pytest.approx(.85) for p in items if p["status"]=="SUCCESS")
    assert all(p["label"] is None for p in items if p["status"]=="SKIPPED")
    with pytest.raises(ValueError):x.model_copy(update={"report":x.report.model_copy(update={"document_score":99.})}).audit()


def test_confirmation_is_not_scope_expansion():
    req=request(mock.PARTIAL,"url")
    pending=core.run("a",req,CFG)
    assert isinstance(pending,NewsDocument)
    with pytest.raises(ValueError):extract(pending,CFG)
    s=Scope(**{**pending.scope.model_dump(),"user_confirmed":True,
               "confirmation_ref":"A","confirmed_at":datetime.now(UTC)})
    doc=pending.model_copy(update={"scope":s})
    x=core.run("a",req,CFG,confirmed=doc)
    assert x.report.assessed_content_score==95 and x.report.document_score is None
    assert x.report.scope==s and x.report.coverage.weighted==1
    with pytest.raises(ValueError):core.run("a",request(mock.FULL,"url"),CFG,confirmed=doc)


def test_isolated_timeout(monkeypatch):
    original=core.retrieve
    def fail_one(doc,c,*args):
        if c.claim_id=="C0001":raise TimeoutError()
        return original(doc,c,*args)
    monkeypatch.setattr(core,"retrieve",fail_one)
    result=core.run("a",request(mock.FULL,"url"),CFG)
    assert result.report.coverage.attempted==2 and result.report.coverage.verified==1
    assert result.report.claim_assessments[0].verdict=="PROCESSING_FAILED"
    assert result.traces[0].verifications==() and result.report.document_score is None
    assert result.report.assessed_content_score==5


def test_compound_preserve_attribution_and_negation():
    head="Theo báo cáo năm 2025, Công ty A dự kiến đạt "
    s=head+"doanh thu 500 tỷ đồng và lợi nhuận 50 tỷ đồng."
    single=head+"lợi nhuận 50 tỷ đồng."
    result=core.run("a",request(s+" "+single),CFG).audit()
    x,y=result.claims.claims
    assert x.original_text==y.original_text==s
    assert x.normalized_claim==head+"doanh thu 500 tỷ đồng."
    assert y.normalized_claim==single and len(y.original_spans)==2
    assert y.original_spans[1].quote==single
    for guard in ("không","chưa","chỉ khi"):
        raw=s.replace("dự kiến",guard)
        only,=extract(read_text(request(raw)),CFG).claims
        assert only.normalized_claim==raw
    point=extract(read_text(request("Mức giảm là 2 điểm phần trăm.")),CFG).claims[0]
    assert point.quantities==("2 điểm phần trăm",)


def test_s02_preserves_source_period_and_comparison():
    head="Theo Công ty Minh An, doanh thu quý III năm 2025 "
    text=head+"đạt 500 tỷ đồng, tăng 20% so với cùng kỳ."
    a,b=core.run("a", request(text), CFG).audit().claims.claims
    assert a.normalized_claim==head+"đạt 500 tỷ đồng."
    assert b.normalized_claim==head+"tăng 20% so với cùng kỳ."
    assert a.context_text==b.context_text==a.original_text==b.original_text==text
    assert b.temporal_context==("quý III năm 2025", "cùng kỳ")
    assert "500 tỷ đồng" in a.quantities and "20%" in b.quantities
    for prefix in ("Nếu đủ vốn, ", "Chỉ khi hết hạn, ", "Không phải ", "Trừ khi được hoãn, "):
        guarded=prefix+text
        c,=extract(read_text(request(guarded)),CFG).claims
        assert c.normalized_claim==guarded


def test_s02_opinion_mixed_fact_and_modality():
    opinion="Đây là một kết quả rất đáng khích lệ."
    fact="tỉ lệ thất nghiệp ở tỉnh An Bình tăng 2 điểm phần trăm."
    mixed="Đáng lo là "+fact
    quoted="Theo ông An, nếu đủ vốn, Công ty B có thể tăng 7,5%."
    text="\n".join([opinion,"Tôi không thích phương án đó.",mixed,quoted])
    result=core.run("opinion",request(text),CFG).audit()
    first,second,third,fourth=result.claims.claims
    assert first.checkability_status==second.checkability_status=="NON_CHECKABLE"
    assert third.normalized_claim==fact and third.context_text==third.original_text==mixed
    assert third.quantities==("2 điểm phần trăm",)
    assert fourth.normalized_claim==quoted and fourth.quantities==("7,5%",)
    assert result.report.coverage.detected==2 and result.report.coverage.attempted==2


def test_s02_context_does_not_merge_or_retrieve_ambiguous_repetitions():
    mention="Doanh nghiệp này ghi nhận doanh thu tăng 20%."
    text="\n".join(["Công ty A và Công ty B đã ký kết.", mention,
                    "Công ty C và Công ty D đã ký kết.", mention,
                    "Năm ngoái, Công ty X tăng 7%.", "Theo ông ấy, tổng số đã đạt 6 triệu USD.",
                    "Tăng 20%."])
    result=core.run("context",request(text),CFG).audit()
    claims=result.claims.claims
    assert len(claims)==7 and len(result.traces)==2
    assert result.report.coverage.detected==7
    assert claims[1].original_spans!=claims[3].original_spans
    assert claims[4].temporal_context==("Năm ngoái",)
    for index in (1,3,4,5,6):
        c=claims[index]
        assert not c.selected and c.checkability_status=="CONTEXT_REQUIRED"
        assert c.integrity_status=="UNRESOLVED" and "UNRESOLVED_REFERENCE" in c.warnings
        assert c.original_text==c.normalized_claim


def test_s02_duplicate_title_keeps_spans_and_distinct_scope():
    title="Ngày 8 tháng 3 năm 2026, vùng A có diện tích 1.205,7 km²"
    text="\n".join([title,title+".",title.replace("vùng A","vùng B")+".",
                    title.replace("2026","2025")+".",title.replace("có","không có")+"."])
    doc=read_text(request(text))
    claims=extract(doc,CFG).claims
    assert len(claims)==4 and len(claims[0].original_spans)==2
    assert claims[0].quantities[-1]=="1.205,7 km²"
    assert claims[0].temporal_context==("Ngày 8 tháng 3 năm 2026",)
    for span in claims[0].original_spans:
        span.check(doc.normalized_text,span.quote or claims[0].original_text)
    assert claims[0].original_spans[1].quote==title+"."


def test_neutral_dates_and_shared_document_pool():
    from backend.app.hop_dong import SourceDocument
    doc=read_text(request("Năm 2025, đảo Giả Lập có 12 trạm đo."))
    claim=extract(doc,CFG).claims[0]
    neutral=query_texts(claim)[1][1]
    assert "12" not in neutral and "2025" in neutral and "trạm đo" in neutral
    def source(i,text,url):
        return SourceDocument(source_id=str(i),content=text,content_hash=digest(text),
                              url=url,retrieved_at=mock.WHEN)
    content="Đảo Giả Lập có 12 trạm đo. Tuy nhiên 2 trạm chưa hoạt động."
    docs=(source(1,content,"https://A.example/data"),
          source(2,content,"https://B.example/data"),
          source(3,content+" Trạm sau sẽ hoạt động.","https://a.example:443/data#title"))
    pool=retrieve(doc,claim,docs,CFG)
    assert len(pool.excluded)==2 and all(s.endswith(":DUPLICATE") for s in pool.excluded)
    assert "chưa hoạt động" in pool.candidates[0].passage_text
    more=tuple(source(i,f"Đảo Giả Lập có {i} trạm đo.",f"https://z.example/{i}") for i in range(10))
    tf=retrieve(doc,claim,more,CFG)
    bm=retrieve(doc,claim,more,Snapshot(ranker="BM25"))
    assert tf.queries==bm.queries and len(tf.candidates)==len(bm.candidates)==5
    assert {x.source_id for x in tf.candidates}=={x.source_id for x in bm.candidates}


def test_hard_checks_dominate_quality():
    from backend.app.tham_dinh import grade
    doc=read_text(request(mock.ARTICLE))
    claim=extract(doc,CFG).claims[0]
    e=retrieve(doc,claim,mock.ARCHIVE,CFG).candidates[0]
    good=("PASS",)*7
    def result(hc=good,eq=(2,)*5,primary=True):
        return grade(e,hc,eq,"Test",direct=True,complete=True,suitable=True,primary=primary)
    assert result().tier=="A" and result(primary=False).tier=="B"
    for i in range(7):
        for code,tier in (("FAIL","D"),("UNKNOWN","C")):
            out=result(good[:i]+(code,)+good[i+1:])
            assert out.tier==tier and not out.usable and f"HC{i+1:02}" in out.reason
    assert not result(eq=(0,2,2,2,2)).usable
    assert not result(eq=(2,"UNKNOWN",2,2,2)).usable
