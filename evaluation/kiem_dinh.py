"""S01, S02 và S04. Chỉ nhận bảng tham chiếu đã khóa và đầu ra độc lập, không đọc phiếu."""
from collections import Counter
from math import fsum
from time import perf_counter_ns
from typing import Literal

from pydantic import model_validator

from backend.app.hop_dong import Contract, Text, NewsDocument, ClaimSet, Snapshot, Link, Span, digest
from backend.app.doi_soat_nguon import screen_pool
from M02.benchmark.measures import matches, intake
from .chi_so import division, fingerprint, index
from .truy_hoi import percentiles


class Target(Contract):
    article_id: Text
    side: Literal["dev"]
    kind: Literal["url","text"]
    blocks: tuple[Text,...]
    title: Text | None
    facts: tuple[Text,...]
    claims: tuple[Text,...]
    important: tuple[int,...]  # vị trí bắt đầu từ 0 trong claims
    supported_url: bool

    @model_validator(mode="after")
    def check(self):
        if (self.supported_url and self.kind!="url" or len(set(self.important))!=len(self.important)
                or any(i<0 or i>=len(self.claims) for i in self.important)):
            raise ValueError("INVALID_REFERENCE")
        return self


class Observation(Contract):
    document: NewsDocument | None
    extraction_approved: bool | None = None
    detected: ClaimSet | None
    config: Snapshot
    error: Text | None = None
    # Bảng ghép được cung cấp từ phía đánh giá, cặp (dự đoán, tham chiếu), chỉ số từ 0.
    block_alignment: tuple[tuple[int,int],...] | None = None
    claim_alignment: tuple[tuple[int,int],...]
    intake_facts: tuple[bool|None,...]
    claim_facts: tuple[bool|None,...]  # theo thứ tự các cặp ghép

    @model_validator(mode="after")
    def check(self):
        if self.extraction_approved and self.document is None:
            raise ValueError("APPROVED_MISSING_EXTRACTION")
        if self.detected is not None:
            if self.document is None or self.error:
                raise ValueError("INVALID_STAGE")
            self.detected.check(self.document,self.config)
        elif not self.error or self.claim_alignment:
            raise ValueError("MISSING_FAILURE")
        if len(self.claim_facts)!=len(self.claim_alignment):
            raise ValueError("FACT_ALIGNMENT")
        return self


def pin(targets):
    return fingerprint(index((r.article_id,r.model_dump(mode="json")) for r in targets))


def _fraction(values):
    n=len(values)
    correct=sum(x is True for x in values)
    unknown=sum(x is None for x in values)
    return dict(n=n,preserved=correct,unknown=unknown,
                rate=None if unknown else division(correct,n))


def _prf(tp,pred,ref):
    return dict(tp=tp,predicted=pred,reference=ref,precision=division(tp,pred),
                recall=division(tp,ref),f1=division(2*tp,pred+ref))


def document_stages(targets,observed,*,expected_hash):
    """Giữ lỗi trong mẫu số. Không thay nửa câu bằng tương đương tự đoán."""
    targets=tuple(targets)
    roster=index((r.article_id,r) for r in targets)
    runs=index(observed)
    if not roster or pin(targets)!=expected_hash or not runs.keys()<=roster.keys():
        raise ValueError("ROSTER_MISMATCH")
    if len({o.config for o in runs.values()})>1:
        raise ValueError("MIXED_CONFIG")
    result={}
    for kind in ("url","text"):
        rows=[r for r in targets if r.kind==kind]
        if not rows:
            continue
        failures={}
        metadata=[]
        intake_checks=[]
        claim_checks=[]
        counts=Counter()
        for target in rows:
            key=target.article_id
            run=runs.get(key)
            doc=run.document if run else None
            if not run or run.error:
                failures[key]=run.error if run else "MISSING"
            if doc and doc.input_type!=kind:
                raise ValueError("INPUT_TYPE")
            if target.supported_url and doc and run.extraction_approved is None:
                raise ValueError("EXTRACTION_REVIEW_REQUIRED")
            metadata.append(dict(valid_supported_url=target.supported_url,success=bool(doc and run.extraction_approved),
              reference_metadata={"title":target.title},predicted_metadata={"title":doc.title if doc else None}))
            blocks=[b.text for b in doc.blocks] if doc else []
            bm=matches(blocks,target.blocks,run.block_alignment if run else None)
            counts["block_tp"]+=bm["tp"]
            counts["blocks_out"]+=len(blocks)
            counts["blocks_ref"]+=len(target.blocks)
            if doc:
                if len(run.intake_facts)!=len(target.facts):
                    raise ValueError("FACT_ROSTER")
                intake_checks.extend(run.intake_facts)
            else:
                if run and run.intake_facts:
                    raise ValueError("FACT_WITHOUT_INPUT")
                intake_checks.extend([False]*len(target.facts))
            predicted=[c for c in run.detected.claims if c.checkability_status!="NON_CHECKABLE"] if (
                        run and run.detected) else []
            pairs=run.claim_alignment if run else ()
            aligned=matches(predicted,target.claims,pairs)
            counts["tp"]+=aligned["tp"]
            counts["pred"]+=len(predicted)
            counts["ref"]+=len(target.claims)
            counts["important"]+=len(target.important)
            counts["important_hit"]+=sum(predicted[i].selected and j in target.important for i,j in pairs)
            if run:
                claim_checks.extend(run.claim_facts)
        result[kind]=dict(n=len(rows),failures=failures,
            supported_url_title=intake(metadata) if kind=="url" else None,
            blocks=_prf(counts["block_tp"],counts["blocks_out"],counts["blocks_ref"]),
            intake_facts=_fraction(intake_checks),
            claims=_prf(counts["tp"],counts["pred"],counts["ref"]),
            important_at_5=dict(hit=counts["important_hit"],n=counts["important"],
                                recall=division(counts["important_hit"],counts["important"])),
            matched_claim_facts=_fraction(claim_checks))
    return dict(reference_hash=expected_hash,
                config=next((o.config.model_dump(mode="json") for o in runs.values()),None),groups=result)


class Rating(Contract):
    side: Literal["dev"]
    eligibility: Literal["ELIGIBLE","REJECTED","CONDITIONAL","UNKNOWN","N/A"]
    tier: Literal["A","B","C","D"] | None


def rating_pin(rows):
    return fingerprint(index((key,value.model_dump(mode="json")) for key,value in rows))


def evidence_stages(reference,observed,*,expected_hash):
    """Đối chiếu theo ID cặp. CONDITIONAL không phải quyết định loại bằng chứng."""
    truth=index(reference)
    outputs=index(observed)
    if not truth or rating_pin(truth.items())!=expected_hash or not outputs.keys()<=truth.keys():
        raise ValueError("ROSTER_MISMATCH")
    table=Counter()
    tiers="ABCD"
    matrix=[[0]*4 for _ in tiers]
    incomplete=[]
    ungraded=[]
    for key,ref in truth.items():
        got=outputs.get(key)
        table[ref.eligibility,got.eligibility if got else "MISSING"]+=1
        if got is None:
            incomplete.append(key)
        if ref.tier is None:
            continue
        if not got or got.tier is None:
            ungraded.append(key)
        else:
            matrix[tiers.index(ref.tier)][tiers.index(got.tier)]+=1
    yes,no="ELIGIBLE","REJECTED"
    actual=Counter(r.eligibility for r in truth.values())
    correct=table[yes,yes]
    accepted=correct+table[no,yes]
    per_class={}
    absent=[]
    for i,code in enumerate(tiers):
        support=sum(matrix[i])
        predicted=sum(row[i] for row in matrix)
        if not support:
            absent.append(code)
        per_class[code]=dict(n=support,predicted=predicted,
            f1=division(2*matrix[i][i],support+predicted) or 0.)
    return dict(n=len(truth),reference_hash=expected_hash,missing=incomplete,
        binary_n=actual[yes]+actual[no],reference_counts=dict(actual),
        eligibility_table={a+" -> "+b:n for (a,b),n in sorted(table.items())},
        precision=division(correct,accepted) if not incomplete else None,
        recall=division(correct,actual[yes]) if not incomplete else None,
        invalid_rejection=division(table[no,no],actual[no]) if not incomplete else None,
        tier_order=list(tiers),matrix_on_available=matrix,ungraded=ungraded,
        per_class_on_available=per_class,absent_on_available=absent,
        tier_macro_f1=fsum(row["f1"] for row in per_class.values())/4
                      if not ungraded and any(map(sum,matrix)) else None)


class PairReview(Contract):
    """Quan hệ giữa hai đoạn cụ thể của cùng claim, không tự suy từ mã nhóm."""
    side: Literal["dev"]
    archive_sha256: Text
    claim_id: Text
    link: Link

    @model_validator(mode="after")
    def check(self):
        if self.link.left==self.link.right:
            raise ValueError("SELF_PAIR")
        for value in (self.archive_sha256,self.link.left,self.link.right):
            if len(value)!=64 or set(value)-set("0123456789abcdef"):
                raise ValueError("INVALID_LOCATOR")
        return self

    @property
    def key(self):
        return fingerprint([self.archive_sha256,self.claim_id,*sorted((self.link.left,self.link.right))])


def passage_id(source_id,span:Span):
    """Trong một bản lưu, vị trí ổn định khi thứ tự xếp hạng thay đổi."""
    return fingerprint([source_id,span.start,span.end])


def dependency_pin(rows):
    return rating_pin((r.key,r) for r in rows)


def dependency_metrics(reference,observed,*,expected_hash):
    refs=index((r.key,r) for r in reference)
    runs=index((r.key,r) for r in observed)
    if not refs or dependency_pin(refs.values())!=expected_hash or not runs.keys()<=refs.keys():
        raise ValueError("ROSTER_MISMATCH")
    table=Counter()
    missing=[]
    for key,ref in refs.items():
        if key not in runs:
            missing.append(key)
        table[ref.link.status,runs[key].link.status if key in runs else "MISSING"]+=1
    yes,no="DEPENDENT","INDEPENDENCE_SUPPORTED"
    counts=Counter(ref.link.status for ref in refs.values())
    tp=table[yes,yes]
    fp=table[no,yes]
    uncertain=("UNKNOWN","LIKELY_DEPENDENT")
    unsafe=sum(table[code,no] for code in uncertain)
    return dict(n=len(refs),reference_hash=expected_hash,missing=missing,
        reference_counts=dict(counts),binary_n=counts[yes]+counts[no],
        confusion={a+" -> "+b:n for (a,b),n in sorted(table.items())},
        precision=division(tp,tp+fp) if not missing else None,
        recall=division(tp,counts[yes]) if not missing else None,
        unknown_exact=division(table["UNKNOWN","UNKNOWN"],counts["UNKNOWN"]) if not missing else None,
        unsupported_independence_on_available=unsafe)


def collect_screening(archive,doc,method,*,dev_archive_sha256):
    """Quan sát trước khi ghép chuẩn. Đếm cả lượt không tìm được tài liệu."""
    if archive.grant.archive_sha256!=dev_archive_sha256:
        raise ValueError("DEV_CAPTURE_MISMATCH")
    archive.check_time()
    config=Snapshot(execution_mode=archive.mode,configuration_id="m03-h5-v1",ranker=method,
                    model_id="not-run",checkpoint_id="not-run")
    pages={p.source_id:p for p in archive.data.pages}
    timings=[]
    pairs=[]
    expected=traced=empty=0
    for claim in archive.selected:
        pool=archive.candidates(doc,claim,config)
        expected+=len(pool.candidates)
        empty+=int(not pool.candidates)
        start=perf_counter_ns()
        row=screen_pool(archive,claim,pool)
        timings.append(perf_counter_ns()-start)
        addresses={}
        originals={e.evidence_id:e for e in pool.candidates}
        for item in row.assessments:
            e=item.evidence
            page=pages[e.source_id]
            if e.evidence_id in addresses or e.evidence_id not in originals:
                raise ValueError("EVIDENCE_ID")
            original=originals[e.evidence_id]
            if (e.source_id,e.passage_span,e.claim_id)!=(original.source_id,original.passage_span,claim.claim_id):
                raise ValueError("EVIDENCE_DRIFT")
            e.passage_span.check(page.body,e.passage_text)
            addresses[e.evidence_id]=passage_id(e.source_id,e.passage_span)
            if (page.final_url and page.retrieved_at and page.body_sha256==digest(page.body)
                    and page.permission_ref and item.reason.strip()):
                traced+=1
        for link in row.links:
            mapped=Link(left=addresses[link.left],right=addresses[link.right],
                        status=link.status,reason=link.reason)
            pairs.append(PairReview(side="dev",archive_sha256=archive.grant.archive_sha256,
                                    claim_id=claim.claim_id,link=mapped))
    return tuple(pairs),dict(execution_mode=archive.mode,ranker=method,claims=len(timings),
        empty=empty,candidates=expected,traced=traced,traceability=division(traced,expected),
        latency=percentiles(timings))
