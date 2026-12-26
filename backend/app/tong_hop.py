"""S06. Tổng hợp tín hiệu đủ điều kiện, không cần mô hình hay truy cập mạng."""
import json
from itertools import combinations
from math import fsum
from pydantic import ValidationError
from .truy_hoi import url_key

from .hop_dong import (Assessment, Claim, ClaimAssessment, ClaimSet, Coverage, Link,
                       NewsDocument, Snapshot, SourceDocument, Verification, VerificationReport, digest)


def pair_hash(claim, passage):
    return digest(json.dumps([claim, passage], ensure_ascii=False, separators=(",", ":")))


def unique(items, attr):
    out = {getattr(x, attr):x for x in items}
    if len(out) != len(items):
        raise ValueError("Trùng " + attr)
    return out


def sufficiency(items, independent):
    """S06 §22–25 cho các đoạn cùng chiều. items là [(tầng, trực tiếp, đầy đủ)], independent(i, j) cho biết có căn cứ độc lập không.

    Một nguồn A trực tiếp, đầy đủ thì đủ. Hai nguồn B cần căn cứ độc lập. Trả (mức đủ, chỉ số các nguồn làm căn cứ).
    """
    whole = [i for i, (tier, direct, complete) in enumerate(items) if direct and complete and tier in ("A", "B")]
    for i in whole:
        if items[i][0] == "A":
            return "SUFFICIENT", (i,)
    for i, j in combinations(whole, 2):
        if independent(i, j):
            return "SUFFICIENT", (i, j)
    return ("LIMITED" if any(t in ("A", "B") for t, _, _ in items) else "INSUFFICIENT"), ()


CONCLUSIONS = {("SUPPORTED", "SUFFICIENT"): "SUPPORTED_BY_EVIDENCE", ("REFUTED", "SUFFICIENT"): "REFUTED_BY_EVIDENCE",
               ("SUPPORTED", "LIMITED"): "LIMITED_SUPPORT", ("REFUTED", "LIMITED"): "LIMITED_REFUTATION"}


def basis(label, items=(), links=None, *, conflict=False, method="MODEL"):
    """S06 §22–33 cho một mệnh đề khi kiểm tin. items là các đoạn cùng chiều với label, đã có quality.

    links là quan hệ từng cặp theo thứ tự items. Trả mức đủ, nhận định, căn cứ quyết định và giới hạn. Không dùng xác suất mô hình.
    """
    links = links or {}
    out = dict(sufficiency="INSUFFICIENT", conclusion="NO_CONCLUSIVE_EVIDENCE", documents=len({i["url"] for i in items}),
               groups=len({i.get("group") or i["url"] for i in items}), independent=False, method=method, used=[],
               reason="Chưa có đoạn nào đủ điều kiện làm căn cứ.", limits=[])
    if conflict:
        return out | dict(sufficiency="CONFLICTED", conclusion="CONFLICTING_EVIDENCE",
                          reason="Có căn cứ ở cả hai chiều và chưa giải thích được khác biệt. Hệ thống không chọn bên có nhiều bài hơn hoặc có điểm AI cao hơn.")
    if label not in ("SUPPORTED", "REFUTED") or not items:
        return out
    pair = lambda i, j: links.get((i, j), ("UNKNOWN", ""))
    rows = [(i["quality"]["tier"], i["quality"]["direct"], i["quality"]["complete"]) for i in items]
    level, chosen = sufficiency(rows, lambda i, j: pair(i, j)[0] == "INDEPENDENCE_SUPPORTED")
    if level != "SUFFICIENT":  # hai bài viết riêng cũng đủ, chọn sau cặp có phóng viên hoặc hãng tin rõ ràng (H-38)
        level, chosen = sufficiency(rows, lambda i, j: pair(i, j)[0] == "SEPARATE_REPORTS")
    names = [i["quality"].get("name") or i.get("host") or i.get("title") for i in items]
    limits = [] if len(chosen) == 1 else [x for i in (chosen or range(len(items))) for x in items[i]["quality"]["limits"]]
    if level == "SUFFICIENT" and len(chosen) == 1:
        what = "là số liệu chính thức cho chỉ tiêu này" if items[chosen[0]]["quality"].get("type") == "OFFICIAL_DATA" else "là nguồn gốc của thông tin này"
        reason = f"Đủ căn cứ. {names[chosen[0]]} {what}, đoạn trả lời trực tiếp và đủ các chi tiết của mệnh đề."
    elif level == "SUFFICIENT":
        reason = f"Đủ căn cứ. {names[chosen[0]]} và {names[chosen[1]]} cùng xác nhận. " + pair(*chosen)[1]
    elif out["documents"] == 1:
        reason = "Căn cứ hạn chế. Chỉ có một nguồn thứ cấp, chưa có tài liệu gốc hoặc nguồn độc lập thứ hai."
    else:
        why = [pair(i, j) for i, j in combinations(range(len(items)), 2)]
        same = next((w for s, w in why if s == "DEPENDENT" and w != "Cùng một bài."), None)
        if out["groups"] == 1:
            reason = f"Căn cứ hạn chế. {out['documents']} bài này có chung nguồn gốc nên chỉ tính là một. {same or ''}".rstrip()
        else:
            reason = f"Căn cứ hạn chế. Có {out['documents']} bài thứ cấp cùng chiều nhưng chưa có hai bài vừa đủ chi tiết vừa có dấu hiệu lấy tin độc lập."
    return out | dict(sufficiency=level, conclusion=CONCLUSIONS.get((label, level), "NO_CONCLUSIVE_EVIDENCE"), independent=len(chosen) == 2,
                      used=[items[i]["url"] for i in chosen or range(len(items))], reason=reason, limits=list(dict.fromkeys(limits)))


def check_corrections(evidence, items):
    """S06 §27. Đính chính phải dẫn tới một đoạn có thật và không tạo vòng."""
    replacements = {a.evidence.evidence_id:a.superseded_by for a in evidence if a.superseded_by}
    for key in replacements:
        seen = set()
        while key in replacements:
            if key in seen:
                raise ValueError("Vòng đính chính")
            seen.add(key)
            key = replacements[key]
        if key not in items:
            raise ValueError("Không có bản đính chính")


def assess(claim: Claim, sources: tuple[SourceDocument, ...], evidence: tuple[Assessment, ...],
           predictions: tuple[Verification, ...], links: tuple[Link, ...], config: Snapshot,
           *, attempted: bool, error: str | None = None) -> ClaimAssessment:
    if (not claim.selected and attempted) or (not attempted and (evidence or predictions or links)):
        raise ValueError("Sai phạm vi đã thử")
    docs = unique(sources, "source_id")
    items = unique([a.evidence for a in evidence], "evidence_id")
    check_corrections(evidence, items)
    outputs = unique(predictions, "evidence_id")
    if not outputs.keys() <= items.keys():
        raise ValueError("Dự đoán mồ côi")
    relations = {}
    for link in links:
        k = frozenset([link.left,link.right])
        if len(k) != 2 or not k <= items.keys() or k in relations:
            raise ValueError("Sai liên kết phụ thuộc")
        relations[k] = link.status
    groups = {}
    witnesses, used, warnings = [], [], []
    if error:
        warnings.append(error)
    for a in evidence:
        e = a.evidence
        source = docs.get(e.source_id)
        if not source or e.claim_id != claim.claim_id:
            raise ValueError("Đoạn không liên kết được")
        e.passage_span.check(source.content, e.passage_text)
        p = outputs.get(e.evidence_id)
        if p and (p.model_id != config.model_id or p.checkpoint_id != config.checkpoint_id
                  or p.pair_hash != pair_hash(claim.normalized_claim, e.passage_text)):
            raise ValueError("Không khớp mô hình hoặc đầu vào")
        if not a.usable:
            warnings.append("EXCLUDED:" + e.evidence_id)
            continue
        if not p or p.status != "SUCCESS":
            warnings.append("MODEL_UNAVAILABLE:" + e.evidence_id)
            continue
        # model_copy(update=...) có thể bỏ qua kiểm tra hợp đồng ở biên S05.
        try:
            p = Verification.model_validate(dict(p))
        except ValidationError:
            warnings.append("INVALID_PREDICTION:" + e.evidence_id)
            continue
        probs = p.probabilities
        strength = max(probs)
        direction = probs.index(strength)
        if strength < config.confidence or direction == 2:
            warnings.append(("LOW_CONFIDENCE:" if strength < config.confidence else "NEI:") + e.evidence_id)
            continue
        if not (a.direct and a.suitable):
            warnings.append("NOT_DIRECT_OR_SUITABLE:" + e.evidence_id)
            continue
        signal = strength * (1.0 if a.tier == "A" else config.tier_b)
        g = groups.setdefault(e.evidence_group_id, [0.,0.])
        g[direction] = max(g[direction], signal)
        used.append(e.evidence_id)
        if a.complete:
            witnesses.append(a)

    support, refute = (max((v[i] for v in groups.values()), default=0.) for i in (0,1))

    def result(verdict, sufficiency, reason, score=None):
        return ClaimAssessment(claim_id=claim.claim_id, attempted=attempted, verdict=verdict,
            sufficiency=sufficiency, score=score, support=support, refutation=refute,
            used_evidence_ids=tuple(used), reason=reason, warnings=tuple(warnings))

    if not attempted:
        return result("NOT_VERIFIED","INSUFFICIENT",claim.selection_reason if not claim.selected else "Chưa thử kiểm chứng.")
    if support and refute:
        return result("CONFLICTING_EVIDENCE","CONFLICTED","Có tín hiệu trái chiều chưa phân giải.")
    if not used:
        failed = error or any(v.startswith(("MODEL_UNAVAILABLE:", "INVALID_PREDICTION:")) for v in warnings)
        return result("PROCESSING_FAILED" if failed else "NO_CONCLUSIVE_EVIDENCE", "INSUFFICIENT",
                      "Thiếu kết quả do lỗi xử lý." if failed else "Chưa có đoạn đủ căn cứ kết luận.")
    def independent(i, j):
        l,r = witnesses[i].evidence,witnesses[j].evidence
        left,right = docs[l.source_id],docs[r.source_id]
        return (l.evidence_group_id != r.evidence_group_id and url_key(left.url) != url_key(right.url)
                and left.content_hash != right.content_hash
                and relations.get(frozenset([l.evidence_id,r.evidence_id])) == "INDEPENDENCE_SUPPORTED")

    level, chosen = sufficiency([(a.tier, a.direct, a.complete) for a in witnesses], independent)
    ids = [witnesses[i].evidence.evidence_id for i in chosen]
    proof = ("Nguồn A trực tiếp và đủ điều kiện " + ids[0] if len(ids) == 1 else
             f"Hai B độc lập có căn cứ {ids[0]} và {ids[1]}" if ids else None)
    if level != "SUFFICIENT":
        return result("LIMITED_SUPPORT" if support else "LIMITED_REFUTATION","LIMITED",
                      "Thiếu căn cứ trực tiếp đầy đủ hoặc chưa chứng minh độc lập.")
    return result("SUPPORTED_BY_EVIDENCE" if support else "REFUTED_BY_EVIDENCE",
                  "SUFFICIENT", proof, 50 + 50*(support-refute))


# S06 §25/31/33. Mức đủ, đã thử, có tín hiệu hỗ trợ, có tín hiệu bác bỏ.
CLAIM_STATES = {
    "SUPPORTED_BY_EVIDENCE": ("SUFFICIENT", True, True, False),
    "REFUTED_BY_EVIDENCE": ("SUFFICIENT", True, False, True),
    "LIMITED_SUPPORT": ("LIMITED", True, True, False),
    "LIMITED_REFUTATION": ("LIMITED", True, False, True),
    "CONFLICTING_EVIDENCE": ("CONFLICTED", True, True, True),
    "NO_CONCLUSIVE_EVIDENCE": ("INSUFFICIENT", True, False, False),
    "NOT_VERIFIED": ("INSUFFICIENT", False, False, False),
    "PROCESSING_FAILED": ("INSUFFICIENT", True, False, False),
}


def check_outcome(outcome, selected):
    """Chặn trạng thái mâu thuẫn trước khi tạo cảnh báo trọng tâm hay tính bao phủ."""
    a = ClaimAssessment.model_validate(dict(outcome))
    state = (a.sufficiency, a.attempted, a.support > 0, a.refutation > 0)
    if CLAIM_STATES.get(a.verdict) != state or (a.attempted and not selected):
        raise ValueError("Nhận định không khớp trạng thái kiểm chứng")
    ids = a.used_evidence_ids
    if (len(ids) != len(set(ids)) or any(not k.strip() for k in ids)
            or bool(ids) != bool(a.support or a.refutation)
            or (a.sufficiency == "CONFLICTED" and len(ids) < 2)):
        raise ValueError("Sai căn cứ của tín hiệu")
    if (a.score is not None) != (a.sufficiency == "SUFFICIENT"):
        raise ValueError("Điểm không khớp mức đủ")
    if a.score is not None and abs(a.score-(50+50*(a.support-a.refutation))) > 1e-9:
        raise ValueError("Sai căn cứ chấm điểm")


def report(analysis_id: str, doc: NewsDocument, pool: ClaimSet, outcomes: tuple[ClaimAssessment, ...],
           config: Snapshot, *, fatal=False) -> VerificationReport:
    pool.check(doc, config)
    by_id = unique(outcomes, "claim_id")
    claims = [c for c in pool.claims if c.checkability_status != "NON_CHECKABLE"]
    if by_id.keys() != {c.claim_id for c in claims}:
        raise ValueError("Thiếu hoặc thừa kết quả claim")
    weights = dict(zip(("HIGH","MEDIUM","LOW"),config.weights,strict=True))
    verified, reasons, warnings = [], [], list(doc.warnings)
    critical = set()
    for c in claims:
        a = by_id[c.claim_id]
        check_outcome(a, c.selected)
        if a.score is not None:
            verified.append(c)
        if c.is_critical_claim is None:
            critical.add("CRITICAL_UNKNOWN")
        elif c.is_critical_claim:
            if a.verdict == "REFUTED_BY_EVIDENCE":
                critical.add("CRITICAL_REFUTED")
            if a.verdict == "CONFLICTING_EVIDENCE":
                critical.add("CRITICAL_CONFLICT")
            elif a.score is None:
                critical.add("CRITICAL_UNRESOLVED")
    n = len(claims)
    k = sum(c.selected for c in claims)
    attempted = sum(a.attempted for a in outcomes)
    v = len(verified)
    total = sum(weights[c.importance_level] for c in claims) if all(c.importance_level for c in claims) else None
    covered = sum(weights[c.importance_level] for c in verified) if all(c.importance_level for c in verified) else None
    cw = covered/total if total else None
    partial = (fsum(weights[c.importance_level]*by_id[c.claim_id].score for c in verified)/covered
               if covered and not fatal else None)
    if fatal: reasons.append("INTEGRITY_ERROR")
    if n == 0: reasons.append("NO_CLAIMS_DETECTED")
    if v == 0: reasons.append("NO_SCORED_CLAIM")
    if total is None: reasons.append("MISSING_IMPORTANCE")
    if doc.scope.extraction_completeness != "FULL": reasons.append("PARTIAL_EXTRACTION")
    reasons.extend(sorted(critical - {"CRITICAL_REFUTED"}))
    if cw is not None and cw < config.minimum_coverage: reasons.append("LOW_WEIGHTED_COVERAGE")
    warnings.extend(sorted(critical))
    if n and all(c.is_critical_claim is False for c in claims):
        warnings.append("NO_CRITICAL_CLAIM")
    if config.execution_mode == "MOCK":
        warnings.append("SYNTHETIC_ONLY")
    if fatal: verdict = "PROCESSING_ERROR"
    elif "CRITICAL_REFUTED" in critical: verdict = "CORE_CONTENT_REFUTED"
    elif "CRITICAL_CONFLICT" in critical: verdict = "CORE_CONTENT_CONFLICTED"
    elif critical: verdict = "CORE_CONTENT_UNRESOLVED"
    elif not v: verdict = "NO_VERIFICATION_BASIS"
    elif reasons or v < n: verdict = "PARTIALLY_VERIFIED"
    elif all(a.refutation > 0 for a in outcomes):
        # S06 §54 chưa đặt tên cho trường hợp không có trọng tâm và tất cả bị bác bỏ.
        verdict = None
        warnings.append("ALL_REFUTED_WITHOUT_CRITICAL")
    elif any(a.refutation > 0 for a in outcomes): verdict = "MIXED_ACCURACY"
    else: verdict = "SUPPORTED_WITHIN_SCOPE"
    coverage = Coverage(detected=n,selected=k,attempted=attempted,verified=v,
        selection_ratio=k/n if n else None,attempt_ratio=attempted/n if n else None,
        verified_ratio=v/n if n else None,weighted=cw)
    explanation = (f"Đủ căn cứ cho {v}/{n} mệnh đề trong phần đọc được." if n
                   else "Không phát hiện mệnh đề thực tế trong phần đọc được.")
    if verdict is None:
        explanation += " Không có mệnh đề trọng tâm. Tất cả mệnh đề đều bị bác bỏ."
    if reasons: explanation += " Chưa đủ điều kiện công bố điểm toàn đầu vào."
    return VerificationReport(analysis_id=analysis_id,report_id="REP-"+analysis_id,
        execution_mode=config.execution_mode, config=config, scope=doc.scope, claim_assessments=outcomes,
        coverage=coverage,assessed_content_score=partial,document_score=None if reasons else partial,
        verdict=verdict,warnings=tuple(dict.fromkeys(warnings)),unavailable_reasons=tuple(reasons),
        explanation=explanation)
