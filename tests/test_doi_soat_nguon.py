from datetime import UTC, datetime, timedelta
from io import StringIO
import json

import pytest

from backend.app.ban_chup import ArchiveSearch, Capture, input_hash
from backend.app.doi_soat_nguon import Receipt, inspect_archive
from backend.app.hop_dong import Snapshot, digest
from backend.app.mo_phong import FULL, WHEN, offline_example
from backend.app.van_ban import normalize
from M03.chay import load_capture, source_report


def altered(edit):
    archive,doc=offline_example()
    data=archive.data.model_dump(mode="json")
    grant=archive.grant.model_dump(mode="json")
    edit(data["pages"],grant["registry"])
    for page in data["pages"]:
        if page["body"]:
            page.update(body_sha256=digest(page["body"]))
    raw=json.dumps(data)
    grant["archive_sha256"]=digest(raw)
    receipt=Receipt.model_validate_json(json.dumps(grant))
    return ArchiveSearch(raw.encode(),receipt,doc,clock=lambda:WHEN),doc


def observed(row):
    return {x.evidence.source_id:x for x in row.assessments}


def test_screening():
    archive,doc=offline_example()
    runs=inspect_archive(archive,doc)
    ids=[]
    for rows in runs.values():
        row,=rows
        items=observed(row)
        assert row.pool.candidates==tuple(a.evidence for a in row.assessments)
        assert {k:a.tier for k,a in items.items()}=={"P1":"A","P2":"B","P3":"D","P4":"C"}
        assert items["P3"].hard_checks[3]=="FAIL" and items["P4"].hard_checks[3]=="UNKNOWN"
        assert items["P1"].usable and items["P2"].usable and not row.warnings
        assert all("Khác số tiền" in items[key].reason for key in ("P1","P2"))
        assert items["P1"].evidence.evidence_group_id==items["P2"].evidence.evidence_group_id
        ids.append(items["P1"].evidence.evidence_group_id)
        assert [link.status for link in row.links].count("DEPENDENT")==1
        assert [link.status for link in row.links].count("UNKNOWN")==5
        assert row.pool.excluded==("P5:METADATA_ONLY",)
    assert len(set(ids))==1
    assert runs["TFIDF"][0].pool.copy_signals==runs["BM25"][0].pool.copy_signals
    assert len(runs["TFIDF"][0].pool.copy_signals)==10


@pytest.mark.parametrize("before,after,hc",[
    ("An Bình","Tân Phú",2),("doanh thu","lợi nhuận",5),("2025","2024",3)])
def test_different_business_period_or_measure(before,after,hc):
    def edit(pages,registry):
        pages[0]["body"]=pages[0]["body"].replace(before,after)
    row=inspect_archive(*altered(edit))["TFIDF"][0]
    item=observed(row)["P1"]
    assert item.tier=="D" and item.hard_checks[hc]=="FAIL" and not item.usable


@pytest.mark.parametrize("edit",[
    lambda p,r:p[0].update(status="PARTIAL"),
    lambda p,r:p[0].update(body=p[0]["body"].replace("đạt","không đạt")),
    lambda p,r:p[0].update(body="Đây chỉ là dự báo.\n"+p[0]["body"]),
    lambda p,r:p[0].update(body=p[0]["body"].replace("đạt","có thể đạt")),
    lambda p,r:r[0].update(kind="SELF_REPORT"),
    lambda p,r:r[0].update(entity="Tân Phú"),
    lambda p,r:r.clear(),
])
def test_unknown_never_promoted(edit):
    row=inspect_archive(*altered(edit))["BM25"][0]
    p1=[x for x in row.assessments if x.evidence.source_id=="P1"]
    assert p1 and all(x.tier=="C" and not x.usable for x in p1)


def test_no_usable_or_conflicting_amounts():
    row=inspect_archive(*altered(lambda p,r:r.clear()))["BM25"][0]
    assert row.warnings==("NO_ELIGIBLE_EVIDENCE",)
    def edit(pages,registry):
        pages[1]["body"]=pages[1]["body"].replace("350000","360000")
    row=inspect_archive(*altered(edit))["TFIDF"][0]
    assert row.warnings==("DIFFERENT_AMOUNTS",)
    assert sum(x.usable for x in row.assessments)==2


def test_reject_irrelevant_registry():
    for edit in (lambda p,r:r.append(r[0]),lambda p,r:r[0].update(source_id="P5")):
        with pytest.raises(ValueError,match="REGISTRY_CONTEXT"):
            inspect_archive(*altered(edit))


def test_self_via_redirect_or_origin():
    archive,doc=offline_example()
    source=normalize(doc.original_text,kind="url",url=FULL,scope=doc.scope,
                     original_url=FULL,retrieved_at=WHEN)
    data=archive.data.model_dump(mode="json")
    data["input_sha256"]=input_hash(source)
    data["pages"][0]["redirects"]=[FULL,"https://tin.example/report"]
    data["pages"][1]["origin_url"]=FULL
    raw=Capture.model_validate_json(json.dumps(data)).model_dump_json()
    grant=archive.grant.model_copy(update={"archive_sha256":digest(raw)})
    stored=ArchiveSearch(raw.encode(),grant,source,clock=lambda:WHEN)
    out=stored.candidates(source,stored.selected[0],Snapshot())
    assert {"P1:SELF","P2:SELF"}<=set(out.excluded)
    assert inspect_archive(stored,source)["TFIDF"][0].warnings==("NO_ELIGIBLE_EVIDENCE",)


def test_command_uses_only_granted_archive(tmp_path):
    archive,doc=offline_example()
    key=archive.grant.archive_sha256
    for folder in ("phep","ban_chup"):
        (tmp_path/folder).mkdir()
    path=tmp_path/"ban_chup"/(key+".json")
    path.write_bytes(archive.data.model_dump_json().encode())
    with pytest.raises(FileNotFoundError):
        load_capture(tmp_path,key,StringIO(doc.original_text))
    grant=archive.grant.model_copy(update={"valid_until":datetime.now(UTC)+timedelta(days=1)})
    (tmp_path/"phep"/(key+".json")).write_bytes(grant.model_dump_json().encode())
    runs=inspect_archive(*load_capture(tmp_path,key,StringIO(doc.original_text)))
    assert runs==inspect_archive(archive,doc)
    with pytest.raises(ValueError,match="INVALID_ID"):load_capture(tmp_path,"../x",StringIO())
    with pytest.raises(ValueError,match="INPUT_DRIFT"):load_capture(tmp_path,key,StringIO("Khác"))
    path.write_bytes(b"{}")
    with pytest.raises(ValueError,match="ARCHIVE_HASH"):load_capture(tmp_path,key,StringIO(doc.original_text))


def test_demo_no_verdict_or_raw_data():
    result=source_report(None)
    assert result["execution_mode"]=="MOCK" and result["network_calls"]==0
    assert result["s05_status"]=="NOT_RUN" and result["document_score"] is None
    assert result["selected"]==1 and set(result["results"])=={"TFIDF","BM25"}
    text=json.dumps(result,ensure_ascii=False)
    for private in ("https://","An Bình","350 tỷ","500 tỷ","SUPPORTED","REFUTED","NEI"):
        assert private not in text


def test_archive_full_boundary_without_checkpoint():
    from backend.app.dieu_phoi import run_archive
    from M03.chay import archive_report
    archive,doc=offline_example()
    result,traces=run_archive("test",archive,doc)
    assert result.execution_mode=="MOCK" and result.config.model_id=="unavailable"
    assert result.document_score is result.assessed_content_score is None
    assert result.coverage.attempted==1 and result.coverage.verified==0
    assert result.claim_assessments[0].verdict=="PROCESSING_FAILED"
    assert {v.status for t in traces for v in t.verifications}=={"FAILED","SKIPPED"}
    assert all(v.probabilities is None for t in traces for v in t.verifications)
    assert archive_report(None)["network_calls"]==0
    with pytest.raises(ValueError,match="ARCHIVE_CONTEXT"):
        run_archive("test",archive,normalize("Khác",kind="text",url=None,scope=doc.scope))


def test_pair_adapter_permuted_labels_and_failure():
    from dataclasses import replace
    from backend.app.doi_soat_nguon import screen
    from backend.app.tong_hop import pair_hash
    from backend.app.xac_minh import Prediction, verify_pairs
    archive,doc=offline_example()
    claim=archive.selected[0]
    config=Snapshot()
    reviewed=screen(archive,doc,claim,config)
    received=[]

    def adapter(one,two):
        received.append((one,two))
        return Prediction(config.model_id,config.checkpoint_id,pair_hash(one,two),
                          ("NEI","SUPPORTED","REFUTED"),(.1,.2,.7),True)

    results=verify_pairs(claim,reviewed.assessments,config,predict=adapter)
    assert received==[(claim.normalized_claim,a.evidence.passage_text) for a in reviewed.assessments if a.usable]
    for assessment,value in zip(reviewed.assessments,results,strict=True):
        assert value.probabilities==((.2,.7,.1) if assessment.usable else None)
    for change in (dict(input_hash="wrong"),dict(checkpoint_id="other"),dict(integrity_preserved=False),
                   dict(labels=("NEI","NEI","REFUTED")),dict(probabilities=(.1,.1,.1)),
                   dict(probabilities=(float("nan"),0.,1.))):
        values=verify_pairs(claim,reviewed.assessments,config,
                            predict=lambda a,b:replace(adapter(a,b),**change))
        assert all(v.probabilities is None for v in values)
        assert {v.status for v in values}=={"FAILED","SKIPPED"}


@pytest.mark.parametrize("period,measure,hc,status",[
    ("Quý 3/2025","doanh thu hợp nhất",3,"PASS"),
    ("Quý III năm 2025","doanh thu hợp nhất",3,"PASS"),
    ("Quý II năm 2025","doanh thu hợp nhất",3,"FAIL"),
    ("Năm 2025","doanh thu hợp nhất",3,"FAIL"),
    ("Quý III năm 2024","doanh thu hợp nhất",3,"FAIL"),
    ("Quý III năm 2025","doanh thu riêng lẻ",4,"FAIL"),
    ("Quý III năm 2025","doanh thu",4,"UNKNOWN"),
    ("Quý III năm 2025","lợi nhuận hợp nhất",5,"FAIL"),
    ("Quý III năm 2025","doanh thu thuần hợp nhất",5,"UNKNOWN"),
])
def test_reporting_period_scope_and_attribute(period,measure,hc,status):
    from backend.app.ban_chup import Page
    from backend.app.doi_soat_nguon import assess
    from backend.app.hop_dong import AnalysisRequest, Evidence, Span
    from backend.app.van_ban import extract, read_text
    archive,_=offline_example()
    sentence="Công ty An Bình ghi nhận doanh thu hợp nhất quý III năm 2025 đạt 500 tỷ đồng."
    doc=read_text(AnalysisRequest(request_id="quarter",input_type="text",content=sentence))
    claim,=extract(doc,Snapshot()).claims
    text=f"{period}, Công ty An Bình đạt {measure} 350000 triệu đồng."
    page=Page(source_id="P1",original_url="https://tin.example/q3",retrieved_at=WHEN,
        published_at=WHEN,body_sha256=digest(text),body=text,status="COMPLETE",permission_ref="demo")
    e=Evidence(claim_id=claim.claim_id,evidence_id="e",source_id="P1",passage_text=text,
        passage_span=Span(start=0,end=len(text)),tfidf=.9,bm25=1.,evidence_group_id="g")
    item=assess(claim,e,page,archive.grant.registry[0])
    assert item.hard_checks[hc]==status
    assert item.tier=={"PASS":"A","FAIL":"D","UNKNOWN":"C"}[status]
    assert item.usable==(status=="PASS")
    if item.usable:
        assert "Khác số tiền" in item.reason


def test_context_flags_omitted_negation_and_keeps_valid_heading():
    from backend.app.doi_soat_nguon import assess
    from backend.app.hop_dong import Span
    archive,doc=offline_example()
    e=observed(inspect_archive(archive,doc)["TFIDF"][0])["P1"].evidence
    for prefix,tier in (("Chưa có căn cứ cho rằng ","D"),("Báo cáo tài chính\n","A"),
                        ("Dự kiến\n","C")):
        body=prefix+e.passage_text
        page=archive.data.pages[0].model_copy(update={"body":body,"body_sha256":digest(body),
                                                     "title":prefix.strip()})
        quote=e.model_copy(update={"passage_span":Span(start=len(prefix),end=len(body))})
        item=assess(archive.selected[0],quote,page,archive.grant.registry[0])
        assert item.tier==tier and item.usable==(tier=="A")
        if tier=="D":
            assert item.hard_checks[1]=="FAIL"


def test_follow_origin_through_redirect_and_reject_unrelated_capture():
    from backend.app.doi_soat_nguon import screen_pool
    def edit(pages,registry):
        pages[0].update(redirects=["https://tin.example/report"])
        pages[2].update(origin_url=pages[1]["original_url"])
    archive,doc=altered(edit)
    claim=archive.selected[0]
    row=inspect_archive(archive,doc)["BM25"][0]
    items=observed(row)
    assert len({items[k].evidence.evidence_group_id for k in ("P1","P2","P3")})==1
    assert sum(link.status=="DEPENDENT" for link in row.links)==3
    unrelated,_=offline_example()
    with pytest.raises(ValueError,match="POOL_DRIFT"):
        screen_pool(archive,claim,unrelated.candidates(doc,claim,Snapshot()))


def test_self_citation_and_altered_search_results_do_not_reach_nli():
    from backend.app.doi_soat_nguon import screen_pool
    archive,doc=altered(lambda p,r:p[1].update(origin_url=p[1]["original_url"]))
    row=inspect_archive(archive,doc)["TFIDF"][0]
    assert not observed(row)["P2"].usable
    q,other=row.pool.queries
    changed=q.model_copy(update={"source_ids":tuple(reversed(q.source_ids))})
    with pytest.raises(ValueError,match="POOL_DRIFT"):
        screen_pool(archive,archive.selected[0],row.pool.model_copy(update={"queries":(changed,other)}))


# S04 §§7–20. Chỉ dùng địa danh và số liệu giả định trong kho MOCK.
POPULATION="Dân số tỉnh An Bình năm 2024 là 2,4 triệu người."
SOURCE="Năm 2024, dân số của tỉnh An Bình đạt 2.300.000 người."


def statistics_archive(*bodies, sentence=POPULATION, edit=None):
    from backend.app.hop_dong import AnalysisRequest
    from backend.app.truy_hoi import query_texts
    from backend.app.van_ban import read_text, extract
    archive,_=offline_example()
    data=archive.data.model_dump(mode="json")
    grant=archive.grant.model_dump(mode="json")
    doc=read_text(AnalysisRequest(input_type="text",request_id="stats",content=sentence))
    claim,=extract(doc,Snapshot()).claims
    data["input_sha256"]=input_hash(doc)
    data["pages"]=data["pages"][:len(bodies)]
    grant["registry"]=[]
    for page,body in zip(data["pages"],bodies,strict=True):
        page.update(body=body,body_sha256=digest(body),title="Niên giám thống kê")
        grant["registry"].append(dict(source_id=page["source_id"],entity="tỉnh An Bình",
            kind="STATISTICAL_NEWS" if page["origin_url"] else "OFFICIAL_STATISTICS",
            publisher="Nguồn giả lập",review_ref="fixture"))
    if edit:
        edit(data["pages"],grant["registry"])
    for q,(kind,text) in zip(data["searches"],query_texts(claim),strict=True):
        q.update(query_id=f"{claim.claim_id}-{kind}",query_sha256=digest(text),
                 sources=[p["source_id"] for p in data["pages"]])
    raw=json.dumps(data)
    grant["archive_sha256"]=digest(raw)
    receipt=Receipt.model_validate_json(json.dumps(grant))
    return ArchiveSearch(raw.encode(),receipt,doc,clock=lambda:WHEN),doc


def test_statistics_sources_and_nli_boundary():
    from backend.app.dieu_phoi import run_archive
    archive,doc=statistics_archive(SOURCE, "Dân số tại tỉnh An Bình năm 2024 là 2300 nghìn người.",
        "Năm 2024, dân số tại tỉnh Tân Bình đạt 2,4 triệu người.")
    for method,(row,) in inspect_archive(archive,doc).items():
        items=observed(row)
        assert {k:item.tier for k,item in items.items()}=={"P1":"A","P2":"B","P3":"D"}
        assert "Khác giá trị" in items["P1"].reason and not row.warnings
        assert "thống kê gốc" in items["P2"].reason
        assert items["P1"].evidence.evidence_group_id==items["P2"].evidence.evidence_group_id
        report,(trace,)=run_archive("stats",archive,doc,ranker=method)
        assert report.document_score is None and report.coverage.verified==0
        assert {a.evidence.source_id:v.status for a,v in zip(trace.assessments,trace.verifications,
                strict=True)}=={"P1":"FAILED","P2":"FAILED","P3":"SKIPPED"}
        assert all(p.probabilities is None for p in trace.verifications)
        assert row.pool.archive_sha256==archive.grant.archive_sha256
    changed=statistics_archive(SOURCE,"Dân số của tỉnh An Bình năm 2024 đạt 2,1 triệu người.")
    assert inspect_archive(*changed)["TFIDF"][0].warnings==("DIFFERENT_AMOUNTS",)


@pytest.mark.parametrize("text,hc,status",[
    ("Dân số tỉnh An Bình năm 2023 là 2,4 triệu người.",4,"FAIL"),
    ("Dân số tỉnh An Bình quý III năm 2024 là 2,4 triệu người.",4,"FAIL"),
    ("Dân số tỉnh An Bình là 2,4 triệu người.",4,"UNKNOWN"),
    ("Dân số Việt Nam năm 2024 là 2,4 triệu người.",5,"FAIL"),
    ("Dân số thành phố An Bình năm 2024 là 2,4 triệu người.",5,"FAIL"),
    ("Dân số An Bình năm 2024 là 2,4 triệu người.",5,"UNKNOWN"),
    ("Dân số tỉnh An Bình năm 2024 là 2,4 triệu hộ.",6,"FAIL"),
    ("Dân số trung bình tỉnh An Bình năm 2024 là 2,4 triệu người.",6,"UNKNOWN"),
    ("Năm 2024, số người thất nghiệp tỉnh An Bình là 2,4 triệu người.",3,"FAIL"),
    ("Năm 2024, dân số tỉnh An Bình ước tính là 2,4 triệu người.",2,"UNKNOWN"),
    ("Năm 2024, dân số tỉnh An Bình là 2.4 triệu người.",2,"UNKNOWN"),
])
def test_statistics_scope_period_metric(text,hc,status):
    item,=inspect_archive(*statistics_archive(text))["BM25"][0].assessments
    assert item.hard_checks[hc-1]==status and not item.usable
    assert item.tier==("D" if status=="FAIL" else "C")
    assert f"HC{hc:02}" in item.reason


@pytest.mark.parametrize("text,tier",[
    ("Năm 2024, tỉ lệ thất nghiệp tại tỉnh An Bình đạt 2,6 phần trăm.","A"),
    ("Năm 2024, tỷ lệ thất nghiệp tỉnh An Bình là 2,6 điểm phần trăm.","D"),
    ("Năm 2024, số người thất nghiệp tại tỉnh An Bình là 2400 người.","D"),
    ("Năm 2024, tỷ lệ thất nghiệp ở tỉnh An Bình đạt 102%.","C"),
])
def test_unemployment_metric_and_scale(text,tier):
    archive,doc=statistics_archive(text,sentence="Tỷ lệ thất nghiệp ở tỉnh An Bình năm 2024 là 2,4%.")
    item,=inspect_archive(archive,doc)["TFIDF"][0].assessments
    assert item.tier==tier and item.usable==(tier=="A")
    if tier=="D":
        assert item.hard_checks[5]=="FAIL"


@pytest.mark.parametrize("edit",[
    lambda p,r:p[0].update(title="Dân cư khu vực thành thị"),
    lambda p,r:p[0].update(status="PARTIAL"),
    lambda p,r:r[0].update(entity="Việt Nam"),
    lambda p,r:r[0].update(kind="AUDITED_STATEMENT"),
    lambda p,r:r[0].update(kind="STATISTICAL_NEWS"),
    lambda p,r:p[0].update(origin_url="https://tin.example/source"),
    lambda p,r:r.clear(),
])
def test_statistics_no_unverified_promotion(edit):
    row=inspect_archive(*statistics_archive(SOURCE,edit=edit))["TFIDF"][0]
    item,=row.assessments
    assert item.tier=="C" and not item.usable and row.warnings==("NO_ELIGIBLE_EVIDENCE",)


def test_statistics_requires_linked_content_and_permission():
    from backend.app.doi_soat_nguon import assess
    archive,doc=statistics_archive(SOURCE)
    item,=inspect_archive(archive,doc)["TFIDF"][0].assessments
    for delta in (dict(permission_ref=None),dict(body_sha256="0"*64)):
        page=archive.data.pages[0].model_copy(update=delta)
        with pytest.raises(ValueError,match="EVIDENCE_CONTEXT"):
            assess(archive.selected[0],item.evidence,page,archive.grant.registry[0])


def test_circular_provenance_is_not_secondary_confirmation():
    def circular(pages,registry):
        pages[0]["origin_url"]=pages[1]["original_url"]
        registry[0]["kind"]="STATISTICAL_NEWS"
    archive,doc=statistics_archive(SOURCE,"Dân số của tỉnh An Bình năm 2024 đạt 2,1 triệu người.",
                                   edit=circular)
    row=inspect_archive(archive,doc)["TFIDF"][0]
    assert len(row.assessments)==2 and row.links[0].status=="DEPENDENT"
    assert all(a.tier=="C" and "vòng" in a.reason for a in row.assessments)
    assert row.warnings==("NO_ELIGIBLE_EVIDENCE",)


def test_ambiguous_origin_after_redirect_does_not_promote_secondary():
    archive,doc=altered(lambda p,r:p[2].update(redirects=[p[0]["original_url"]]))
    items=observed(inspect_archive(archive,doc)["BM25"][0])
    assert items["P1"].usable and items["P2"].tier=="C"
    assert "nhiều tài liệu" in items["P2"].reason
