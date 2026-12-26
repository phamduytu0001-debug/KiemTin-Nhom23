"""Bộ mô phỏng tách biệt với benchmark. Chỉ có địa chỉ .example, không có HTTP client."""
import re
from datetime import UTC, datetime

from .hop_dong import AnalysisRequest, Scope, Snapshot, SourceDocument, digest
from .tong_hop import pair_hash
from .tham_dinh import grade, relations
from .nguon_html import Response, read_archive
from .van_ban import normalize, read_text


def offline_example():
    """Dữ liệu giả cho lệnh nguon. Không dùng lại làm mẫu đo hiệu năng."""
    from datetime import timedelta
    from .ban_chup import ArchiveSearch, Capture, Page, SearchEvent, input_hash
    from .doi_soat_nguon import Receipt, RegistryEntry
    from .truy_hoi import query_texts
    from .van_ban import extract

    text="Năm 2025, Công ty An Bình đạt doanh thu 500 tỷ đồng."
    doc=read_text(AnalysisRequest(request_id="demo",input_type="text",content=text))
    claim=extract(doc,Snapshot()).claims[0]
    pages=[]
    for key,body in (("P1",text.replace("500","350")),
                     ("P2",text.replace("500 tỷ","350000 triệu")),
                     ("P3",text.replace("2025","2024")),
                     ("P4",text.split(", ")[1]),
                     ("P5",None)):
        pages.append(Page(source_id=key,original_url=BASE+key,retrieved_at=WHEN,
            title="Mẫu thử "+key,published_at=WHEN,origin_url=BASE+"P1" if key=="P2" else None,
            status="COMPLETE" if body else "METADATA_ONLY",body=body,
            body_sha256=digest(body) if body else None,permission_ref="demo" if body else None))
    searches=tuple(SearchEvent(query_id=claim.claim_id+"-"+kind,query_sha256=digest(query),
              collected_at=WHEN,status="OK",sources=ids,attempt=1)
        for (kind,query),ids in zip(query_texts(claim),[("P1","P3","P5"),("P2","P4")],strict=True))
    data=Capture(version="retrieval-1",mode="MOCK",provider="local",capture_id="example",
        permission_ref="demo",input_sha256=input_hash(doc),captured_at=WHEN,
        pages=tuple(pages),searches=searches).model_dump_json()
    registry=tuple(RegistryEntry(source_id=k,entity="An Bình",publisher="Nguồn mẫu "+k,
        kind="AUDITED_STATEMENT" if k=="P1" else "FINANCIAL_NEWS",review_ref="example")
        for k in ("P1","P2"))
    receipt=Receipt(archive_sha256=digest(data),mode="MOCK",reference="demo",
                    valid_until=WHEN+timedelta(days=1),registry=registry)
    return ArchiveSearch(data.encode(),receipt,doc,clock=lambda:WHEN),doc

BASE = "https://mau.example/"
FULL = BASE + "toan-van"
PARTIAL = BASE + "trich-doan"
ARTICLE = "Năm 2025, đảo Giả Lập có 12 trạm đo.\nChi tiết phụ, năm 2025, đảo Giả Lập có 8 thư viện."
# Các tài liệu thử do nhóm phát triển tự tạo. Thời điểm giả định cố định để tái lập.
WHEN = datetime(2026, 1, 1, tzinfo=UTC)
ARCHIVE = tuple(SourceDocument(source_id=k,url=BASE+k,retrieved_at=WHEN,
    content=t,content_hash=digest(t)) for k,t in [
        ("S1","Sổ địa phương năm 2025 ghi nhận đảo Giả Lập có 12 trạm đo."),
        ("S2","Sổ địa phương năm 2025 ghi nhận đảo Giả Lập có 6 thư viện."),
        ("S3","Năm 2024, đảo Giả Lập có 8 thư viện."),
    ])
PATTERN = re.compile(r"(?:Chi tiết phụ, )?[Nn]ăm (\d{4}), đảo Giả Lập có (\d+) (trạm đo|thư viện)\.")
REFERENCE = re.compile(r"Sổ địa phương năm (\d{4}) ghi nhận đảo Giả Lập có (\d+) (trạm đo|thư viện)\.")


def validate_request(req: AnalysisRequest, config: Snapshot):
    if config != Snapshot() or req.execution_mode != "MOCK":
        raise ValueError("MODE_UNAVAILABLE")
    if req.model_id not in (None,config.model_id):
        raise ValueError("MODEL_UNAVAILABLE")
    if req.input_type=="url" and req.content not in (FULL,PARTIAL):
        raise ValueError("URL_NOT_IN_MOCK_ALLOWLIST")


def intake(req, config):
    validate_request(req,config)
    if req.input_type=="text":
        return read_text(req)
    partial=req.content==PARTIAL
    scope=(Scope(extraction_completeness="PARTIAL",assessment_scope="EXTRACTED_CONTENT_ONLY",
                 scope_reason="Mẫu thử chỉ đọc được đoạn đầu.") if partial else
           Scope(extraction_completeness="FULL",assessment_scope="FULL_INPUT",scope_reason="Đủ bản tin mô phỏng."))
    lines=ARTICLE.splitlines()[:1] if partial else ARTICLE.splitlines()
    html="<article>"+"".join("<p>"+s+"</p>" for s in lines)+"</article>"
    ip="93.184.216.34"  # giá trị thử trong bộ nhớ, không truy cập mạng
    source=read_archive(req.content,{"mau.example":[ip]},
                        {(req.content,ip):Response(200,ip,WHEN,(html.encode(),))})
    return normalize(source.text,kind="url",url=source.final_url,scope=scope,
                     original_url=source.original_url,retrieved_at=source.retrieved_at,title=source.title)


def review(claim, pool, sources):
    """S04 thử hẹp. Không đoán điều kiện hoặc nâng tầng cho văn bản ngoài miền fixture."""
    known={s.source_id:s for s in ARCHIVE}
    actual={s.source_id:s for s in sources}
    a=PATTERN.fullmatch(claim.normalized_claim)
    items=[]
    for e in pool.candidates:
        doc=actual[e.source_id]
        e.passage_span.check(doc.content,e.passage_text)
        if e.claim_id!=claim.claim_id or pool.claim_id!=claim.claim_id:
            raise ValueError("CLAIM_MISMATCH")
        b=REFERENCE.fullmatch(e.passage_text)
        ok=bool(a and b and known.get(doc.source_id)==doc)
        subject="PASS" if ok else "UNKNOWN"
        time=("PASS" if a[1]==b[1] else "FAIL") if ok else "UNKNOWN"
        attribute=("PASS" if a[3]==b[3] else "FAIL") if ok else "UNKNOWN"
        checks=("PASS","PASS",subject,time,subject,attribute,attribute)
        rejected="FAIL" in checks
        eligible=ok and not rejected
        reason=("Sổ gốc giả lập, cùng địa bàn, năm và chỉ tiêu." if eligible else
                "Khác năm hoặc chỉ tiêu." if rejected else "Chưa đủ căn cứ đối chiếu ngoài mẫu thử.")
        items.append(grade(e,checks,(2,2,2,2,2) if eligible else ("UNKNOWN",)*5,reason,
            direct=eligible,complete=eligible,suitable=eligible,primary=eligible))
    return tuple(items),relations(pool.candidates,sources)


def simulate_pair(claim: str, evidence: str):
    """S05 giả lập. Chỉ nhận hai chuỗi, không tra nhãn theo ID/metadata."""
    x=PATTERN.fullmatch(claim)
    y=REFERENCE.fullmatch(evidence)
    if not x or not y or x[1]!=y[1] or x[3]!=y[3]:
        raise ValueError("UNSUPPORTED_MOCK_PAIR")
    return (.9,.05,.05) if x[2]==y[2] else (.05,.9,.05)


def verify(claim, assessments, config):
    from .hop_dong import LABELS
    from .xac_minh import Prediction, verify_pairs

    def predict(one, two):
        return Prediction(config.model_id, config.checkpoint_id, pair_hash(one, two),
                          LABELS, simulate_pair(one, two), True)

    return verify_pairs(claim, assessments, config, predict=predict,
                        success_reason="Mô phỏng theo số trong hai chuỗi, không sử dụng mô hình thật.")
