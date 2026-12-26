"""TC-S06 — đầu vào tổng hợp cố định, không suy diễn hiệu năng mô hình."""
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from backend.app.hop_dong import (Assessment, Block, Claim, ClaimSet, ClaimSpan, Evidence, Link,
    NewsDocument, Scope, Snapshot, SourceDocument, Span, Verification, digest)
from backend.app.tong_hop import assess, pair_hash, report

CFG = Snapshot()
WHEN = datetime(2026,12,19,tzinfo=UTC)
SUP, REF, NEI = (.9,.05,.05), (.05,.9,.05), (.02,.01,.97)


def setup_claims(levels, flags, partial=False):
    text = ""
    claims, blocks = [], []
    for i,(level,flag) in enumerate(zip(levels,flags,strict=True)):
        sentence = f"Chỉ tiêu {i} đạt 10."
        start = len(text)
        text += sentence + "\n"
        span = ClaimSpan(start=start,end=len(text)-1,block_id=str(i))
        blocks.append(Block(**span.model_dump(exclude={"quote"}),text=sentence,role="paragraph",
                            raw_span=Span(start=start,end=len(text)-1)))
        claims.append(Claim(claim_id=f"C{i}",original_spans=(span,),original_text=sentence,
             normalized_claim=sentence,checkability_status="CHECKABLE",integrity_status="PASSED",
             is_critical_claim=flag,criticality_reason="Giả lập",importance_level=level,
             priority_score=.8,selected=i<5,selection_reason="Top-5" if i<5 else "Ngoài Top-5"))
    scope = (Scope(extraction_completeness="PARTIAL", assessment_scope="EXTRACTED_CONTENT_ONLY",
                   scope_reason="Một phần",user_confirmed=True,confirmation_ref="ok",confirmed_at=WHEN)
             if partial else Scope(extraction_completeness="FULL",assessment_scope="FULL_INPUT",scope_reason="Đủ"))
    doc = NewsDocument(document_id="D",input_type="text",normalized_text=text,raw_sha256=digest(text),
                       blocks=tuple(blocks),scope=scope,language="vi")
    return doc,ClaimSet(document_id="D",claims=tuple(claims))


def evaluate(kinds, predictions, *, relation=None, same_group=False, copied=False, claim=None, config=CFG,
             fail=False, indirect=False, replaced=False, corrections=None, corrupt=None):
    if claim is None:
        claim = setup_claims(["HIGH"],[True])[1].claims[0]
    docs, items, results = [], [], []
    for i,(tier,probs) in enumerate(zip(kinds,predictions,strict=True)):
        text = "Đoạn đối chiếu " + str(0 if copied else i)
        key = str(i)
        docs.append(SourceDocument(source_id=key,url="https://mock.example/"+key,content=text,
                                  content_hash=digest(text),retrieved_at=WHEN))
        e = Evidence(claim_id=claim.claim_id,evidence_id=key,source_id=key,passage_text=text,
                     passage_span=Span(start=0,end=len(text)),tfidf=.7,bm25=3.,
                     evidence_group_id="g" if same_group else key)
        items.append(Assessment(evidence=e,tier=tier,eligibility="ELIGIBLE",hard_checks=("PASS",)*7,
                    quality=(2,)*5,direct=not indirect,complete=True,suitable=True,reason="fixture",
                    superseded_by="1" if replaced and i==0 else (corrections or {}).get(key)))
        results.append(Verification(evidence_id=key,model_id=config.model_id,checkpoint_id=config.checkpoint_id,
               pair_hash=pair_hash(claim.normalized_claim,text),status="FAILED" if fail else "SUCCESS",
               probabilities=None if fail else probs, reason="fixture",integrity_preserved=not fail))
    if corrupt:
        results[0] = results[0].model_copy(update=corrupt)
    links = () if not relation else (Link(left="0",right="1",status=relation,reason="Đối chiếu cách đo"),)
    return assess(claim,tuple(docs),tuple(items),tuple(results),links,config,attempted=claim.selected)


@pytest.mark.parametrize("kinds,probs,score,verdict",[
    ("A",[SUP],95,"SUPPORTED_BY_EVIDENCE"), ("A",[REF],5,"REFUTED_BY_EVIDENCE"),
    ("B",[SUP],None,"LIMITED_SUPPORT"), ("A"+"C"*10,[REF]+[SUP]*10,5,"REFUTED_BY_EVIDENCE"),
    ("AA",[SUP,REF],None,"CONFLICTING_EVIDENCE"), ("AB",[REF,SUP],None,"CONFLICTING_EVIDENCE"),
    ("A",[(.45,.43,.12)],None,"NO_CONCLUSIVE_EVIDENCE"), ("A",[NEI],None,"NO_CONCLUSIVE_EVIDENCE"),
    ("",[],None,"NO_CONCLUSIVE_EVIDENCE"), ("A",[(.7,.3,0.)],85,"SUPPORTED_BY_EVIDENCE")])
def test_s06_signals(kinds,probs,score,verdict):
    result = evaluate(kinds,probs)
    assert result.score == score and result.verdict == verdict


def test_independence_is_not_group_count():
    for relation in (None,"UNKNOWN","DEPENDENT","LIKELY_DEPENDENT"):
        assert evaluate("BB",[SUP,SUP],relation=relation).score is None
    ok = "INDEPENDENCE_SUPPORTED"
    for option in ({"same_group":True},{"copied":True}):
        assert evaluate("BB",[SUP,SUP],relation=ok,**option).score is None
    result = evaluate("BB",[SUP,SUP],relation=ok)
    assert result.score == 77 and result.support == .54 and "độc lập" in result.reason
    assert evaluate("A"*11,[SUP]*11,copied=True).score == 95
    assert evaluate("A",[SUP],indirect=True).score is None
    assert evaluate("AA",[SUP,REF],replaced=True).score == 5


def test_model_failure():
    assert evaluate("A",[SUP],fail=True).verdict == "PROCESSING_FAILED"
    for invalid in [(1.,1.,0.),(float("nan"),.1,.9),(-1.,1.,1.),(1.,),None]:
        with pytest.raises(ValidationError):
            evaluate("A",[invalid])


def scenario(levels, critical, outputs, partial=False, cfg=CFG):
    doc,pool = setup_claims(levels,critical,partial)
    outcomes = tuple(evaluate("A" if p else "",[p] if p else [],claim=c,config=cfg)
                     for c,p in zip(pool.claims,outputs,strict=True))
    return report("T",doc,pool,outcomes,cfg)


def test_guard_and_coverage():
    levels = ["HIGH","MEDIUM","LOW","LOW","LOW"]
    x = scenario(levels,[True]+[False]*4,[REF]+[SUP]*4)
    assert x.document_score == 61.25 and x.verdict == "CORE_CONTENT_REFUTED"
    assert "CRITICAL_REFUTED" in x.warnings
    mixed = scenario(levels,[True]+[False]*4,[SUP,REF,SUP,SUP,SUP])
    assert mixed.verdict == "MIXED_ACCURACY"
    y = scenario(["LOW"]*10,[True]+[False]*9,[REF]+[SUP]*4+[None]*5)
    assert y.coverage.weighted == .5 and y.assessed_content_score == 77
    assert y.document_score is None and y.verdict == "CORE_CONTENT_REFUTED"
    outside = scenario(["LOW"]*6,[False]*5+[True],[SUP]*5+[None])
    assert outside.coverage.weighted > .7 and outside.document_score is None
    assert outside.verdict == "CORE_CONTENT_UNRESOLVED"


def test_scope_unknown_and_weights():
    x = scenario(["HIGH"]*4,[True]*4,[SUP]*4,True)
    assert x.coverage.verified == 4 and x.assessed_content_score == 95 and x.document_score is None
    assert scenario(["LOW"],[None],[SUP]).document_score is None
    assert scenario(["LOW"],[False],[SUP]).document_score == 95
    no_core = scenario(["LOW"],[False],[REF])
    assert no_core.document_score == 5 and no_core.verdict is None
    assert "ALL_REFUTED_WITHOUT_CRITICAL" in no_core.warnings
    assert scenario([None],[True],[SUP]).assessed_content_score is None
    assert scenario(["HIGH"],[True],[NEI]).assessed_content_score is None
    with pytest.raises(ValidationError):
        Snapshot(margin_gate=.2)
    with pytest.raises(ValidationError):
        Snapshot(top_k=6)


def test_missing_or_crosswired_claim():
    doc,pool = setup_claims(["HIGH"],[True])
    with pytest.raises(ValueError):
        report("T",doc,pool,(),CFG)
    with pytest.raises(ValueError):
        pool.check(doc.model_copy(update={"document_id":"other"}),CFG)


@pytest.mark.parametrize("change", [
    {"verdict":"REFUTED_BY_EVIDENCE"},
    {"verdict":"CONFLICTING_EVIDENCE","sufficiency":"CONFLICTED"},
    {"verdict":"LIMITED_SUPPORT","sufficiency":"LIMITED","refutation":.5,"used_evidence_ids":("x",)},
    {"verdict":"NOT_VERIFIED"},
    {"verdict":"UNKNOWN"},
    {"support":.9},
    {"used_evidence_ids":("orphan",)},
])
def test_no_spurious_critical_warning_from_invalid_outcome(change):
    # S06 §31/33/55. Chỉ có nhãn chưa đủ để cảnh báo.
    doc, pool = setup_claims(["HIGH"], [True])
    a = evaluate("", [], claim=pool.claims[0]).model_copy(update=change)
    with pytest.raises(ValueError):
        report("T", doc, pool, (a,), CFG)


@pytest.mark.parametrize("change", [
    {"probabilities":(.9,.9,0.)},
    {"probabilities":(float("nan"),0.,1.)},
    {"probabilities":None},
    {"integrity_preserved":False},
])
def test_tc_s06_14_15_isolate_invalid_prediction_after_copy(change):
    bad = evaluate("A", [SUP], corrupt=change)
    assert bad.score is None and bad.verdict == "PROCESSING_FAILED"
    assert "INVALID_PREDICTION:0" in bad.warnings
    mixed = evaluate("AA", [SUP,REF], corrupt=change)
    assert mixed.score == 5 and mixed.used_evidence_ids == ("1",)
    assert "INVALID_PREDICTION:0" in mixed.warnings


def test_tc_s06_27_correction_chain_cannot_erase_both_directions():
    with pytest.raises(ValueError):
        evaluate("AAA", [SUP,REF,SUP], corrections={"0":"1", "1":"0"})
    end = evaluate("AAA", [SUP,SUP,REF], corrections={"0":"1", "1":"2"})
    assert end.score == 5 and end.used_evidence_ids == ("2",)


def test_tc_s06_22_24_only_opinions_have_no_coverage():
    doc, pool = setup_claims(["LOW"], [False])
    opinion = pool.claims[0].model_copy(update={"selected":False, "checkability_status":"NON_CHECKABLE"})
    result = report("T", doc, pool.model_copy(update={"claims":(opinion,)}), (), CFG)
    assert result.coverage.detected == 0 and result.coverage.weighted is None
    assert result.coverage.attempt_ratio is result.coverage.verified_ratio is result.coverage.selection_ratio is None
    assert result.document_score is None and "NO_CLAIMS_DETECTED" in result.unavailable_reasons


def test_tc_s06_28_29_coverage_overlapping_critical_alerts():
    doc, pool = setup_claims(["HIGH","LOW","LOW"], [True]*3)
    outcomes = (evaluate("A",[REF],claim=pool.claims[0]), evaluate("AA",[SUP,REF],claim=pool.claims[1]),
                evaluate("",[],claim=pool.claims[2]))
    before = report("T", doc, pool, outcomes, CFG)
    assert before == report("T", doc, pool, outcomes, CFG)
    assert before.verdict == "CORE_CONTENT_REFUTED" and before.document_score is None
    assert {"CRITICAL_REFUTED","CRITICAL_CONFLICT","CRITICAL_UNRESOLVED"} <= set(before.warnings)
    updated = Snapshot(configuration_id="test-weights", weights=(6,2,1))
    after = report("T", doc, pool, outcomes, updated)
    assert before.config.weights == (3,2,1) and before.coverage.weighted == .6
    assert after.config == updated and after.coverage.weighted == .75 and after.document_score is None
