"""S08 ST01..06. Điều phối MOCK, bản lưu và nhánh máy chủ có quyền."""
from typing import Literal

from pydantic import model_validator

from . import mo_phong
from .hop_dong import (AnalysisRequest, Assessment, ClaimSet, Contract, Link, NewsDocument,
    Snapshot, SourceDocument, Text, Verification, VerificationReport, LABELS)
from .tong_hop import assess, report
from .truy_hoi import CandidateEvidenceSet, retrieve
from .van_ban import extract


class Trace(Contract):
    candidates: CandidateEvidenceSet
    assessments: tuple[Assessment,...]
    source_relations: tuple[Link,...]
    verifications: tuple[Verification,...]
    error_code: Text | None = None

    @model_validator(mode="after")
    def complete(self):
        if self.error_code:
            if self.verifications:
                raise ValueError("Không nhận dự đoán thay lỗi")
        else:
            if self.candidates.candidates != tuple(x.evidence for x in self.assessments):
                raise ValueError("Mất dấu vết ứng viên")
            if tuple(x.evidence_id for x in self.verifications)!=tuple(x.evidence.evidence_id for x in self.assessments):
                raise ValueError("Mất dấu vết cặp")
        return self


class Bundle(Contract):
    execution_mode: Literal["MOCK"] = "MOCK"
    disclaimer: Text = "DỮ LIỆU MÔ PHỎNG. Không dùng để đánh giá tin thật."
    document: NewsDocument
    claims: ClaimSet
    sources: tuple[SourceDocument,...]
    traces: tuple[Trace,...]
    report: VerificationReport

    def audit(self):
        self.claims.check(self.document,self.report.config)
        if self.report.execution_mode!=self.execution_mode or self.report.scope!=self.document.scope:
            raise ValueError("Sai phiên hoặc phạm vi")
        expected = [c.claim_id for c in self.claims.claims if c.selected]
        if expected!=[t.candidates.claim_id for t in self.traces]:
            raise ValueError("Sai danh sách claim")
        versions=(Snapshot(),Snapshot(configuration_id="m03-g1-v1"),Snapshot(configuration_id="m03-g6-v1"))
        if self.report.config not in versions or self.sources!=mo_phong.ARCHIVE:
            raise ValueError("Sai phiên bản bộ thử")
        if self.report.config == Snapshot():
            if self.document.original_text is None or extract(self.document,self.report.config)!=self.claims:
                raise ValueError("Sai dữ kiện hoặc vị trí claim")
        sources={s.source_id:s for s in self.sources}
        for trace in self.traces:
            for e in trace.candidates.candidates:
                if e.claim_id!=trace.candidates.claim_id or e.source_id not in sources:
                    raise ValueError("Sai liên kết ứng viên")
                e.passage_span.check(sources[e.source_id].content,e.passage_text)
        check = summarize(self.report.analysis_id,self.document,self.claims,self.sources,self.traces,self.report.config)
        if check!=self.report:
            raise ValueError("Sai tổng hợp")
        return self

    def public(self):
        return expose_predictions(self.model_dump(mode="json"))


def expose_predictions(obj):
    for row in obj["traces"]:
        for p in row["verifications"]:
            values=p["probabilities"]
            if values is not None:
                first,second,_=sorted(values,reverse=True)
                p.update(label=LABELS[values.index(first)],confidence=first,margin=first-second)
            else:
                p.update(label=None,confidence=None,margin=None)
    obj["label_order"]=list(LABELS)
    return obj


def summarize(analysis_id,doc,pool,sources,traces,config):
    done={t.candidates.claim_id:t for t in traces}
    outcomes=[]
    for c in pool.claims:
        if c.checkability_status=="NON_CHECKABLE":
            continue
        t=done.get(c.claim_id)
        outcomes.append(assess(c,sources,t.assessments if t else (),t.verifications if t else (),
                               t.source_relations if t else (),config,attempted=t is not None,
                               error=t.error_code if t else None))
    return report(analysis_id,doc,pool,tuple(outcomes),config)


def archive_config(mode, registry, model_id, ranker, version="m03-h13"):
    if registry is None and model_id is not None:
        raise ValueError("MODEL_UNAVAILABLE")
    model = registry.resolve(model_id) if registry is not None else None
    config = Snapshot(execution_mode=mode,
                      configuration_id=version+"-"+(registry.pin if model else "no-model"),
                      ranker=ranker, model_id=model.model_id if model else "unavailable",
                      checkpoint_id=model.checkpoint_sha256 if model else "unavailable")
    return config, model


def run_archive(analysis_id, archive, doc, ranker="TFIDF", *, registry=None, model_id=None):
    """S01–06. Không có registry thì giữ lỗi S05 và null, không thay bằng MOCK."""
    from .xac_minh import verify_pairs
    config, model = archive_config(archive.mode, registry, model_id, ranker)
    predict = registry.predictor(model) if model else None
    return process_archive(analysis_id, archive, doc, config,
        lambda c, items: verify_pairs(c, items, config, predict=predict))


def process_archive(analysis_id, archive, doc, config, verify, *,
                    progress=lambda *args: None, checkpoint=lambda *args: None):
    """Cùng ranh giới truy hồi và tính điểm cho cả worker và lệnh nội bộ."""
    from .ban_chup import input_hash
    from .doi_soat_nguon import screen_pool
    archive.check_time()
    if archive.data.input_sha256 != input_hash(doc) or archive.mode != config.execution_mode:
        raise ValueError("ARCHIVE_CONTEXT")
    selected = archive.selected
    pools, reviews = [], []
    progress("S03",0,len(selected))
    for i, claim in enumerate(selected, 1):
        pools.append(archive.candidates(doc, claim, config))
        progress("S03",i,len(selected))
    checkpoint("S03", pools)
    progress("S04",0,len(selected))
    for i, (claim, pool) in enumerate(zip(selected,pools,strict=True), 1):
        reviews.append(screen_pool(archive, claim, pool))
        progress("S04",i,len(selected))
    checkpoint("S04", reviews)
    traces = []
    progress("S05",0,len(selected))
    for i, (claim, reviewed) in enumerate(zip(selected,reviews,strict=True), 1):
        archive.check_time()
        failures = [q.status for q in reviewed.pool.queries if q.status != "OK"]
        failures.extend(x.rsplit(":",1)[-1] for x in reviewed.pool.excluded
                        if x.endswith((":TIMEOUT",":ACCESS_DENIED",":NOT_READ")))
        if failures and not reviewed.pool.candidates:
            traces.append(Trace(candidates=reviewed.pool, assessments=(), source_relations=(),
                                verifications=(), error_code="S03_" + failures[0]))
        else:
            predictions = verify(claim, reviewed.assessments)
            traces.append(Trace(candidates=reviewed.pool, assessments=reviewed.assessments,
                                source_relations=reviewed.links, verifications=predictions))
        progress("S05",i,len(selected))
    checkpoint("S05", traces)
    progress("S06",0,1)
    archive.check_time()
    traces = tuple(traces)
    result = summarize(analysis_id, doc, archive.claim_set, archive.sources, traces, config)
    progress("S06",1,1)
    return result, traces


async def run_online(analysis_id, request, *, store, permit, key, authorize, review,
                     verify_input=None, verified_full_sha256=None, registry=None,
                     confirmed=None, saved_intake=None, save_intake=None):
    """Chỉ backend có quyền. Nối lại từ bản đã lưu, không tải lại sau xác nhận."""
    from .nguon_html import fetch_news
    from .tim_truc_tuyen import collect
    from .van_ban import read_text
    if request.execution_mode != "LIVE":
        raise ValueError("LIVE_REQUIRED")
    if request.model_id is not None and registry is None:
        raise ValueError("MODEL_UNAVAILABLE")
    if registry is not None:
        registry.resolve(request.model_id)
    if confirmed is not None:
        confirmed = NewsDocument.model_validate_json(confirmed.model_dump_json())
        if (not confirmed.scope.user_confirmed or confirmed.scope.extraction_completeness != "PARTIAL"
                or verified_full_sha256 is not None):
            raise ValueError("INVALID_CONFIRMATION")
        if request.input_type == "url":
            from .nguon_html import recheck_intake
            original = recheck_intake(request, saved_intake, verify_input)
        else:
            original = read_text(request)
        if (original.scope.extraction_completeness != "PARTIAL"
                or confirmed.model_copy(update={"scope":original.scope}) != original
                or confirmed.scope.assessment_scope != original.scope.assessment_scope
                or confirmed.scope.scope_reason != original.scope.scope_reason):
            raise ValueError("SCOPE_DRIFT")
        doc = confirmed
    elif request.input_type == "url":
        if verify_input is None:
            raise ValueError("PAGE_PERMISSION_REQUIRED")
        intake = await fetch_news(request, authorize=authorize, verify=verify_input,
                                  verified_full_sha256=verified_full_sha256)
        doc = intake.document
        if intake.status == "NEED_USER_ACTION" and save_intake is not None:
            save_intake(analysis_id, intake)
    else:
        doc = read_text(request)
    if doc.scope.extraction_completeness == "PARTIAL" and not doc.scope.user_confirmed:
        return doc
    archive = await collect(doc, store=store, analysis_id=analysis_id, permit=permit, key=key,
                            authorize=authorize, review=review)
    report, traces = run_archive(analysis_id, archive, doc, registry=registry, model_id=request.model_id)
    return archive, report, traces


def run(analysis_id: str, request: AnalysisRequest, config: Snapshot, *,
        progress=lambda stage,finished,total: None, confirmed: NewsDocument | None = None,
        checkpoint=lambda stage,data: None):
    mo_phong.validate_request(request,config)
    if confirmed is None:
        progress("S01",0,1)
        doc=mo_phong.intake(request,config)
        checkpoint("S01",doc)
        progress("S01",1,1)
        if doc.scope.extraction_completeness=="PARTIAL":
            return doc
    else:
        doc=confirmed
        if not doc.scope.user_confirmed or doc.scope.extraction_completeness!="PARTIAL":
            raise ValueError("MISSING_CONFIRMATION")
        original=mo_phong.intake(request,config)
        if doc.model_copy(update={"scope":original.scope})!=original or (
            doc.scope.assessment_scope!=original.scope.assessment_scope or doc.scope.scope_reason!=original.scope.scope_reason):
            raise ValueError("SCOPE_DRIFT")
    progress("S02",0,1)
    pool=extract(doc,config)
    checkpoint("S02",pool)
    selected=[c for c in pool.claims if c.selected]
    progress("S02",1,1)
    sources=mo_phong.ARCHIVE
    results={}
    for stage in ("S03","S04","S05"):
        progress(stage,0,len(selected))
        for i,c in enumerate(selected,1):
            state=results.setdefault(c.claim_id,dict(assessments=(),source_relations=(),verifications=()))
            if "error_code" not in state:
                try:
                    if stage=="S03":
                        state["candidates"]=retrieve(doc,c,sources,config)
                    elif stage=="S04":
                        state["assessments"],state["source_relations"]=mo_phong.review(c,state["candidates"],sources)
                    else:
                        state["verifications"]=mo_phong.verify(c,state["assessments"],config)
                except TimeoutError:
                    state["error_code"]=stage+"_TIMEOUT"
                    state.setdefault("candidates",CandidateEvidenceSet(claim_id=c.claim_id,queries=(),candidates=(),excluded=()))
            progress(stage,i,len(selected))
        field={"S03":"candidates","S04":"assessments","S05":"verifications"}[stage]
        checkpoint(stage,{k:(v[field],v.get("error_code"),v["source_relations"] if stage=="S04" else ())
                          for k,v in results.items()})
    progress("S06",0,1)
    traces=tuple(Trace(**v) for v in results.values())
    summary=summarize(analysis_id,doc,pool,sources,traces,config)
    output=Bundle(document=doc,claims=pool,sources=sources,traces=traces,report=summary)
    progress("S06",1,1)
    return output
