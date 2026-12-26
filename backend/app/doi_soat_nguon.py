"""S01–04. Đối chiếu số liệu doanh nghiệp và thống kê dân số, thất nghiệp có địa bàn."""
from dataclasses import dataclass
from decimal import Decimal
import re
from typing import Literal
import unicodedata

from pydantic import Field

from .ban_chup import ArchiveSearch, FreshGrant, Grant, Key, Page, input_hash
from .hop_dong import Assessment, Contract, Link, Snapshot, Text, digest
from .tham_dinh import grade, relations
from .truy_hoi import CandidateEvidenceSet, query_texts, url_key


class RegistryEntry(Contract):
    """Mô tả tài liệu đã khảo sát trong đúng bản lưu, không phải đáp án theo claim."""
    source_id: Key
    publisher: Text = Field(max_length=180)
    entity: Text = Field(max_length=180)
    # Với thống kê, entity là địa bàn đã rà trong tài liệu, gồm cấp hành chính nếu có.
    kind: Literal["AUDITED_STATEMENT","FINANCIAL_NEWS","SELF_REPORT",
                  "OFFICIAL_STATISTICS","STATISTICAL_NEWS"]
    review_ref: Key


class Receipt(Grant):
    registry: tuple[RegistryEntry,...] = Field(default=(),max_length=25)


class FreshReceipt(FreshGrant):
    registry: tuple[RegistryEntry,...] = Field(default=(),max_length=25)


class Screening(Contract):
    pool: CandidateEvidenceSet
    assessments: tuple[Assessment,...]
    links: tuple[Link,...]
    warnings: tuple[str,...]


@dataclass(frozen=True)
class FinancialFact:
    entity: str
    year: str | None
    quarter: int | None
    metric: str
    scope: str | None
    amount: Decimal


@dataclass(frozen=True)
class Statistic:
    entity: str
    year: str | None
    quarter: int | None
    metric: str
    unit: str
    amount: Decimal


# Chỉ nhận phát biểu đơn, khẳng định. Không suy năm, quý, phạm vi từ ngày đăng.
PERIOD=(r"(?:năm |quý (?P<quarter>III|II|IV|I|[1-4])(?:/| năm | ))"
        r"(?P<year>[12][0-9]{3})")
COMPANY=r"công ty (?P<entity>[^\W\d_]+(?: [^\W\d_]+){0,7}?)"
METRIC=(r"(?P<metric>doanh thu(?: thuần)?|lợi nhuận(?: trước thuế| sau thuế)?|doanh số)"
        r"(?: (?P<scope>hợp nhất|riêng lẻ|công ty mẹ))?")
MONEY=r"(?P<value>[0-9]{1,15}(?:,[0-9]{1,6})?) (?P<scale>nghìn |triệu |tỷ )?đồng\.?"
PATTERNS=tuple(re.compile(pattern,re.I) for pattern in (
    rf"(?:{PERIOD},? )?{COMPANY} (?:đạt|ghi nhận) {METRIC} {MONEY}",
    rf"{COMPANY} (?:ghi nhận )?{METRIC} {PERIOD} đạt {MONEY}",
    rf"{METRIC} (?:của )?{COMPANY} {PERIOD} (?:là|đạt) {MONEY}"))
QUARTERS={"i":1,"ii":2,"iii":3,"iv":4,"1":1,"2":2,"3":3,"4":4,None:None}
SCALES={"":1,"nghìn ":10**3,"triệu ":10**6,"tỷ ":10**9}
LIMITATION=re.compile(r"\b(?:chưa|không|nếu|chỉ khi|dự kiến|dự báo|kế hoạch|ước tính|phủ nhận|đính chính)\b",re.I)

# S04 §11. Không đổi số người thành tỷ lệ, mức thành biến động hay ngược lại.
STAT_METRIC=r"(?P<metric>dân số(?: trung bình)?|số người thất nghiệp|t[ỉỷ] lệ thất nghiệp)"
STAT_PLACE=(r"(?:của |tại |ở )?(?P<area>(?:tỉnh |thành phố )?"
            r"(?P<name>[^\W\d_]+(?: [^\W\d_]+){1,5}?))")
STAT_NUMBER=(r"(?P<value>[0-9]{1,3}(?:\.[0-9]{3}){2,4}|[0-9]{1,15}(?:,[0-9]{1,6})?)"
             r"(?P<unit>%| %| phần trăm| điểm phần trăm| (?:triệu |nghìn )?(?:người|hộ))\.?")
STAT_PATTERNS=tuple(re.compile(pattern,re.I) for pattern in (
    rf"{PERIOD},? {STAT_METRIC} {STAT_PLACE} (?:là|đạt) {STAT_NUMBER}",
    rf"{STAT_METRIC} {STAT_PLACE}(?: {PERIOD})? (?:là|đạt) {STAT_NUMBER}"))
STAT_UNIT={"dân số":"người","dân số trung bình":"người",
           "số người thất nghiệp":"người","tỷ lệ thất nghiệp":"%"}


def _statistic(clean):
    match=next((m for p in STAT_PATTERNS if (m:=p.fullmatch(clean))),None)
    if not match or not all(w.istitle() for w in match["name"].split()):
        return None
    unit=match["unit"].strip().casefold()
    amount=Decimal(match["value"].replace(".","").replace(",","."))
    if unit=="phần trăm":
        unit="%"
    elif unit.startswith(("nghìn ","triệu ")):
        scale,unit=unit.split()
        amount*=SCALES[scale+" "]
    if (unit=="%" and amount>100) or (unit in ("người","hộ") and amount!=amount.to_integral_value()):
        return None
    quarter=match["quarter"] and match["quarter"].casefold()
    if quarter not in QUARTERS:
        return None
    return Statistic(entity=match["area"].casefold(),year=match["year"],quarter=QUARTERS[quarter],
        metric=match["metric"].casefold().replace("tỉ lệ","tỷ lệ"),unit=unit,amount=amount)


def fact(text):
    clean=unicodedata.normalize("NFC"," ".join(text.split()))
    if LIMITATION.search(clean):
        return None
    match=next((m for p in PATTERNS if (m:=p.fullmatch(clean))),None)
    if not match:
        return _statistic(clean)
    # Tránh nuốt từ phủ định, dự báo hoặc trạng từ vào tên công ty.
    if not all(w[0].isupper() for w in match["entity"].split()):
        return None
    values=match.groupdict()
    quarter=values["quarter"] and values["quarter"].casefold()
    if quarter not in QUARTERS:
        return None
    return FinancialFact(entity=values["entity"].casefold(),year=values["year"],
        quarter=QUARTERS[quarter],
        metric=values["metric"].casefold(),scope=values["scope"] and values["scope"].casefold(),
        amount=Decimal(values["value"].replace(",","."))*SCALES[(values["scale"] or "").casefold()])


def _context(page, e, statistic=False):
    """Chỉ cho phép bỏ tiêu đề thuần mô tả đã đối chiếu, giữ mọi giới hạn khác."""
    before=page.body[:e.passage_span.start].strip()
    after=page.body[e.passage_span.end:].strip()
    title=page.title or ""
    headings=(("niên giám thống kê","báo cáo thống kê","số liệu thống kê") if statistic else
              ("báo cáo tài chính","báo cáo kết quả kinh doanh"))
    heading=before==title and title.casefold() in headings
    # Tiêu đề thống kê có thể giới hạn dân cư, thời kỳ hoặc phương pháp đo.
    title_ok=not statistic or not title or title.casefold() in headings
    if (page.status=="COMPLETE" and (not before or heading) and not after
            and title_ok and not LIMITATION.search(title)):
        return "PASS"
    # Mất một vế trong cùng câu làm sai nghĩa, khác với chưa rõ ngữ cảnh đoạn khác.
    adjacent=re.split(r"[.!?…\r\n]",page.body[:e.passage_span.start])[-1]
    return "FAIL" if LIMITATION.search(adjacent) else "UNKNOWN"


def _stat_checks(a,b,checks):
    # Cùng nhóm đối tượng hay không (HC03) khác với phạm vi địa lý (HC05).
    checks[2]="PASS" if ("thất nghiệp" in a.metric)==("thất nghiệp" in b.metric) else "FAIL"
    if a.entity==b.entity:
        checks[4]="PASS"
    else:
        names=[re.sub(r"^(?:tỉnh|thành phố) ","",x.entity) for x in (a,b)]
        if names[0]!=names[1] or (names[0]!=a.entity and names[1]!=b.entity):
            checks[4]="FAIL"
    if a.unit!=STAT_UNIT[a.metric] or b.unit!=STAT_UNIT[b.metric]:
        checks[5]="FAIL"
    elif a.metric==b.metric:
        checks[5]="PASS"
    elif {a.metric,b.metric}!={"dân số","dân số trung bình"}:
        checks[5]="FAIL"


def _origin_issues(pages):
    """Dẫn ra ngoài kho khác với dẫn vòng hay có nhiều bản cùng đích không phân biệt được."""
    aliases={}
    for page in pages.values():
        for url in (page.original_url,*page.redirects):
            aliases.setdefault(url_key(url),set()).add(page.source_id)
    issues={}
    for source,page in pages.items():
        seen={source}
        while page.origin_url:
            candidates=aliases.get(url_key(page.origin_url))
            if not candidates:
                break
            if len(candidates)>1:
                issues[source]="Địa chỉ nguồn gốc khớp nhiều tài liệu trong kho."
                break
            target,=candidates
            if target in seen:
                issues[source]="Chuỗi dẫn nguồn tạo vòng."
                break
            seen.add(target)
            page=pages[target]
    return issues


def assess(claim,e,page:Page,entry,*,origin_issue=None):
    if (page.source_id!=e.source_id or claim.claim_id!=e.claim_id or page.body is None or
            not page.permission_ref or digest(page.body)!=page.body_sha256 or
            (entry and entry.source_id!=e.source_id)):
        raise ValueError("EVIDENCE_CONTEXT")
    e.passage_span.check(page.body,e.passage_text)
    a,b=fact(claim.normalized_claim),fact(e.passage_text)
    # Đúng lát cắt vẫn có thể thiếu câu nêu điều kiện ở bên ngoài.
    statistic=isinstance(b,Statistic)
    integrity=_context(page,e,statistic)
    checks=["PASS",integrity if b or integrity=="FAIL" else "UNKNOWN"]+["UNKNOWN"]*5
    note=[]
    if integrity=="FAIL":
        note.append("Đoạn trích bỏ mất điều kiện hoặc phủ định trong câu.")
    elif integrity!="PASS":
        note.append("Nguồn đọc một phần hoặc còn ngữ cảnh ngoài đoạn.")
    if a and b and not claim.context_text and integrity=="PASS":
        if a.year and b.year:
            checks[3]="PASS" if (a.year,a.quarter)==(b.year,b.quarter) else "FAIL"
        if type(a)!=type(b):
            checks[5]="FAIL"
        elif statistic:
            _stat_checks(a,b,checks)
        else:
            checks[2]="PASS" if a.entity==b.entity else "FAIL"
            if checks[2]=="PASS" and a.scope==b.scope:
                checks[4]="PASS"
            elif checks[2]=="PASS" and a.scope and b.scope:
                checks[4]="FAIL"
            if a.metric==b.metric:
                checks[5]="PASS"
            elif not (a.metric.startswith(b.metric+" ") or b.metric.startswith(a.metric+" ")):
                checks[5]="FAIL"
        criteria="địa bàn, kỳ, đối tượng, chỉ tiêu và đơn vị" if statistic else "công ty, kỳ, phạm vi và chỉ tiêu"
        if all(v=="PASS" for v in checks[2:6]):
            checks[6]="PASS"
            note.append(f"Khớp {criteria}.")
            if a.amount!=b.amount:
                note.append("Khác giá trị thống kê sau quy đổi, giữ để đối chiếu." if statistic else
                            "Khác số tiền sau quy đổi, giữ để đối chiếu.")
        else:
            note.append(f"Chưa khớp đủ {criteria}.")
    else:
        note.append("Ngoài mẫu câu số liệu đơn, cần kiểm ngữ cảnh.")
    known=bool(entry and b and unicodedata.normalize("NFC",entry.entity).casefold()==b.entity)
    original,cited=(("OFFICIAL_STATISTICS","STATISTICAL_NEWS") if statistic else
                    ("AUDITED_STATEMENT","FINANCIAL_NEWS"))
    primary=bool(known and entry.kind==original and not page.origin_url)
    secondary=bool(known and entry.kind==cited and page.origin_url and not origin_issue and
                   url_key(page.origin_url) not in {url_key(u) for u in (page.original_url,*page.redirects)})
    suitable=primary or secondary
    direct=checks[6]=="PASS"
    complete=all(v=="PASS" for v in checks)
    if origin_issue:
        note.append(origin_issue)
    elif not suitable:
        note.append("Chưa xác minh nguồn phù hợp với số liệu này.")
    elif statistic:
        note.append("Tài liệu thống kê gốc đã đối soát." if primary else "Tin dẫn tài liệu thống kê gốc.")
    else:
        note.append("Báo cáo đã kiểm toán." if primary else "Tin tài chính dẫn tài liệu gốc.")
    quality=(2 if primary else 1 if known else "UNKNOWN",
             2 if primary else 1 if secondary else "UNKNOWN",
             2 if direct else "UNKNOWN",2 if complete else "UNKNOWN",
             2 if known and page.published_at and page.title else 1)
    return grade(e,tuple(checks),quality," ".join(note),direct=direct,complete=complete,
                 suitable=suitable,primary=primary)


def screen(archive:ArchiveSearch,doc,claim,config):
    pool=archive.candidates(doc,claim,config)
    return screen_pool(archive,claim,pool)


def screen_pool(archive,claim,pool):
    """Biên đo thời gian S04 sau khi S03 đã chọn ứng viên."""
    archive.check_time()
    if claim not in archive.selected or pool.claim_id!=claim.claim_id:
        raise ValueError("CLAIM_DRIFT")
    # Đối chiếu với sự kiện đã thu trong RAM, không gọi nhà cung cấp lần hai.
    queries=tuple(archive.search(f"{claim.claim_id}-{kind}",kind,text)
                  for kind,text in query_texts(claim))
    if (pool.archive_sha256!=archive.grant.archive_sha256 or pool.queries!=queries or
            pool.document_id!=archive.claim_set.document_id or pool.summary is None or
            any(s!=archive.metadata.get(s.source_id) for s in pool.source_trace)):
        raise ValueError("POOL_DRIFT")
    pool.verify_trace()
    pages={p.source_id:p for p in archive.data.pages}
    registry=getattr(archive.grant,"registry",())
    entries={x.source_id:x for x in registry}
    if len(entries)!=len(registry) or not entries.keys()<={s.source_id for s in archive.sources}:
        raise ValueError("REGISTRY_CONTEXT")
    origins={k:p.origin_url for k,p in pages.items() if p.origin_url}
    issues=_origin_issues(pages)
    links=relations(pool.candidates,archive.sources,origins=origins,chains=archive.chains)
    # Các cặp chung nguồn gốc hoặc trùng đoạn dùng chung mã truy vết trong claim.
    groups={e.evidence_id:e.evidence_group_id for e in pool.candidates}
    for link in links:
        if link.status=="DEPENDENT":
            new,old=sorted((groups[link.right],groups[link.left]))
            groups={k:new if g==old else g for k,g in groups.items()}
    results=[]
    amounts=set()
    for e in pool.candidates:
        item=e.model_copy(update={"evidence_group_id":groups[e.evidence_id]})
        result=assess(claim,item,pages[e.source_id],entries.get(e.source_id),
                      origin_issue=issues.get(e.source_id))
        results.append(result)
        if result.usable:
            amounts.add(fact(e.passage_text).amount)
    warnings=[]
    if not amounts:
        warnings.append("NO_ELIGIBLE_EVIDENCE")
    if len(amounts)>1:
        warnings.append("DIFFERENT_AMOUNTS")
    if any(q.status!="OK" for q in pool.queries):
        warnings.append("INCOMPLETE_SEARCH")
    # Gắn lại cùng mã nhóm cho ứng viên và kết quả theo hợp đồng Trace.
    grouped=pool.model_copy(update={"candidates":tuple(item.evidence for item in results)})
    return Screening(pool=grouped,assessments=tuple(results),links=links,warnings=tuple(warnings))


def inspect_archive(archive,doc):
    """Hai cấu hình chạy trên cùng bản lưu. Chưa gọi S05 hoặc tính điểm S06."""
    archive.check_time()
    if archive.data.input_sha256!=input_hash(doc) or (
            doc.scope.extraction_completeness=="PARTIAL" and not doc.scope.user_confirmed):
        raise ValueError("ARCHIVE_CONTEXT")
    runs={}
    for method in ("TFIDF","BM25"):
        config=Snapshot(execution_mode=archive.mode,configuration_id="m03-h5-v1",ranker=method,
                        model_id="not-run",checkpoint_id="not-run")
        runs[method]=tuple(screen(archive,doc,c,config) for c in archive.selected)
    return runs
