"""S08 DATA-01..10. Hợp đồng nội bộ v1, không có nhãn chuẩn hoặc đường dẫn do client chọn."""
from datetime import datetime
from hashlib import sha256
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Text = Annotated[str, Field(min_length=1, pattern=r"\S")]
Unit = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Score = Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]
Level = Literal["HIGH", "MEDIUM", "LOW"]
Mode = Literal["MOCK", "REPLAY", "LIVE"]
LABELS = ("SUPPORTED", "REFUTED", "NEI")


def digest(text: str) -> str:
    return sha256(text.encode("utf-8")).hexdigest()


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False, strict=True)


class AnalysisRequest(Contract):
    input_type: Literal["text", "url"]
    content: Text = Field(max_length=30_000)
    mode: Literal["standard"] = "standard"
    execution_mode: Mode = "MOCK"
    model_id: Text | None = None
    request_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")
    excerpt: bool = False

    @model_validator(mode="after")
    def validate_content(self):
        if self.input_type == "url" and (len(self.content) > 4096 or self.excerpt):
            raise ValueError("URL không hợp lệ")
        if (self.input_type == "text" and len(self.content.split()) == 1
                and self.content.strip().lower().startswith(("http://", "https://"))):
            raise ValueError("Chọn đúng loại đầu vào")
        if any(0xD800 <= ord(c) <= 0xDFFF for c in self.content):
            raise ValueError("Unicode không hợp lệ")
        return self


class Snapshot(Contract):
    schema_version: Literal["1.0"] = "1.0"
    execution_mode: Mode = "MOCK"
    model_id: Text = "mock-pair-v1"
    checkpoint_id: Text = "synthetic-v1"
    configuration_id: Text = "m03-g7-v1"
    top_k: Literal[5] = 5
    confidence: Unit = .70
    tier_b: Unit = .60
    minimum_coverage: Unit = .70
    weights: tuple[int, int, int] = (3, 2, 1)
    ranker: Literal["TFIDF", "BM25"] = "TFIDF"

    @model_validator(mode="after")
    def thresholds(self):
        if min(self.weights) <= 0 or self.confidence <= .5:
            raise ValueError("Trọng số hoặc cấu hình không hợp lệ")
        return self


class Scope(Contract):
    extraction_completeness: Literal["FULL", "PARTIAL"]
    assessment_scope: Literal["FULL_INPUT", "EXTRACTED_CONTENT_ONLY", "USER_EXCERPT"]
    scope_reason: Text
    user_confirmed: bool = False
    confirmation_ref: Text | None = None
    confirmed_at: datetime | None = None

    @model_validator(mode="after")
    def consistent(self):
        if (self.extraction_completeness == "FULL") != (self.assessment_scope == "FULL_INPUT"):
            raise ValueError("Phạm vi không nhất quán")
        if self.user_confirmed != bool(self.confirmation_ref) or self.user_confirmed != bool(self.confirmed_at):
            raise ValueError("Thiếu biên nhận xác nhận")
        if self.confirmed_at and self.confirmed_at.tzinfo is None:
            raise ValueError("Thiếu múi giờ")
        return self


class Span(Contract):
    start: int = Field(ge=0)
    end: int = Field(gt=0)

    def check(self, text, quote):
        if not (self.start < self.end <= len(text) and text[self.start:self.end] == quote):
            raise ValueError("Đoạn trích không khớp nguồn")


class Block(Span):
    block_id: Text
    text: Text
    role: Literal["title", "paragraph", "table", "heading"]
    raw_span: Span


class NewsDocument(Contract):
    document_id: Text
    input_type: Literal["text", "url"]
    normalized_text: Text
    raw_sha256: Text
    original_text: Text | None = None
    original_url: Text | None = None
    retrieved_at: datetime | None = None
    title: Text | None = None
    blocks: tuple[Block, ...]
    scope: Scope
    language: str | None
    source_url: Text | None = None
    warnings: tuple[str, ...] = ()

    @model_validator(mode="after")
    def spans(self):
        if self.original_text is not None and digest(self.original_text)!=self.raw_sha256:
            raise ValueError("Sai băm bản trích")
        if self.input_type=="text" and (self.source_url or self.original_url or self.retrieved_at):
            raise ValueError("Sai nguồn TEXT")
        if self.input_type=="url" and self.original_text is not None and not (
                self.original_url and self.source_url and self.retrieved_at and self.retrieved_at.tzinfo):
            raise ValueError("Thiếu nguồn URL")
        cursor = 0
        if not self.blocks or len({x.block_id for x in self.blocks}) != len(self.blocks):
            raise ValueError("Thiếu hoặc trùng khối")
        for b in self.blocks:
            b.check(self.normalized_text, b.text)
            if self.original_text is not None and not (0<=b.raw_span.start<b.raw_span.end<=len(self.original_text)):
                raise ValueError("Sai vị trí gốc")
            if b.start < cursor:
                raise ValueError("Khối chồng nhau")
            cursor = b.end
        return self


class ClaimSpan(Span):
    block_id: Text
    quote: Text | None = None


class Claim(Contract):
    claim_id: Text
    original_spans: tuple[ClaimSpan, ...] = Field(min_length=1)
    original_text: Text
    normalized_claim: Text
    checkability_status: Literal["CHECKABLE", "CONTEXT_REQUIRED", "NON_CHECKABLE", "UNSUPPORTED"]
    integrity_status: Literal["PASSED", "UNRESOLVED", "FAILED"]
    importance_level: Level | None
    is_critical_claim: bool | None
    criticality_reason: Text
    priority_score: Unit | None
    selected: bool
    selection_reason: Text
    quantities: tuple[str, ...] = ()
    entities: tuple[str, ...] = ()
    temporal_context: tuple[str, ...] = ()
    context_text: str | None = None
    warnings: tuple[str, ...] = ()

    @model_validator(mode="after")
    def gate(self):
        if self.selected and (self.checkability_status != "CHECKABLE" or self.integrity_status != "PASSED"):
            raise ValueError("Không được chọn claim chưa toàn vẹn")
        return self


class ClaimSet(Contract):
    document_id: Text
    claims: tuple[Claim, ...]

    def check(self, doc, config):
        if self.document_id != doc.document_id or len({c.claim_id for c in self.claims}) != len(self.claims):
            raise ValueError("Sai liên kết claim")
        if sum(c.selected for c in self.claims) > config.top_k:
            raise ValueError("Vượt giới hạn K")
        blocks = {b.block_id:b for b in doc.blocks}
        for c in self.claims:
            for span in c.original_spans:
                block = blocks.get(span.block_id)
                if not block or not block.start <= span.start < span.end <= block.end:
                    raise ValueError("Sai khối")
                quote = doc.normalized_text[span.start:span.end]
                if quote.casefold() != (span.quote or c.original_text).casefold():
                    raise ValueError("Sai vị trí claim")
                if span==c.original_spans[0] and quote!=c.original_text:
                    raise ValueError("Sai bản trích gốc")


class SourceDocument(Contract):
    source_id: Text
    url: Text
    retrieved_at: datetime
    content: Text
    content_hash: Text
    published_at: datetime | None = None

    @model_validator(mode="after")
    def verify_hash(self):
        if digest(self.content) != self.content_hash or not self.retrieved_at.tzinfo:
            raise ValueError("Sai dấu vết nguồn")
        return self


class Evidence(Contract):
    claim_id: Text
    evidence_id: Text
    source_id: Text
    passage_text: Text
    passage_span: Span
    tfidf: float = Field(ge=0)
    bm25: float = Field(ge=0)
    evidence_group_id: Text


class Assessment(Contract):
    evidence: Evidence
    tier: Literal["A","B","C","D"]
    eligibility: Literal["ELIGIBLE","CONDITIONAL","REJECTED"]
    hard_checks: tuple[Literal["PASS","FAIL","UNKNOWN","N/A"], ...] = Field(min_length=7, max_length=7)
    quality: tuple[Literal[0,1,2,"UNKNOWN","N/A"], ...] = Field(min_length=5, max_length=5)
    direct: bool
    complete: bool
    suitable: bool
    reason: Text
    superseded_by: Text | None = None

    @property
    def usable(self):
        return (self.eligibility == "ELIGIBLE" and self.tier in ("A","B")
                and self.hard_checks[:2] == ("PASS","PASS")
                and all(x in ("PASS","N/A") for x in self.hard_checks)
                and all(x in (1,2) for x in self.quality[:4])
                and self.suitable
                and self.superseded_by is None)


class Verification(Contract):
    evidence_id: Text
    model_id: Text
    checkpoint_id: Text
    pair_hash: Text
    status: Literal["SUCCESS","FAILED","SKIPPED"]
    probabilities: tuple[Unit, Unit, Unit] | None
    reason: Text
    integrity_preserved: bool
    # Hồ sơ cũ và MOCK không ghi thiết bị. Không thêm giá trị suy đoán khi đọc lại.
    device: str | None = Field(default=None, pattern=r"^(cpu|cuda(:[0-9]+)?)$",
                               exclude_if=lambda v: v is None)
    fallback_from: str | None = Field(default=None, pattern=r"^cuda(:[0-9]+)?$",
                                      exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def probability_check(self):
        if (self.status == "SKIPPED" and self.device is not None
                or self.fallback_from is not None and self.device != "cpu"):
            raise ValueError("Thiết bị không khớp trạng thái xác minh")
        if (self.status == "SUCCESS") != (self.probabilities is not None):
            raise ValueError("Trạng thái không khớp dự đoán")
        if self.probabilities is not None and (abs(sum(self.probabilities)-1) > 1e-6 or not self.integrity_preserved):
            raise ValueError("Phân bố hoặc đầu vào không hợp lệ")
        return self


class Link(Contract):
    left: Text
    right: Text
    status: Literal["INDEPENDENCE_SUPPORTED","DEPENDENT","LIKELY_DEPENDENT","UNKNOWN"]
    reason: Text


class ClaimAssessment(Contract):
    claim_id: Text
    attempted: bool
    verdict: Text
    sufficiency: Literal["SUFFICIENT","LIMITED","INSUFFICIENT","CONFLICTED"]
    score: Score | None
    support: Unit
    refutation: Unit
    used_evidence_ids: tuple[str, ...]
    reason: Text
    warnings: tuple[str, ...]


class Coverage(Contract):
    detected: int
    selected: int
    attempted: int
    verified: int
    selection_ratio: Unit | None
    attempt_ratio: Unit | None
    verified_ratio: Unit | None
    weighted: Unit | None


class VerificationReport(Contract):
    report_id: Text
    analysis_id: Text
    execution_mode: Mode
    config: Snapshot
    scope: Scope
    claim_assessments: tuple[ClaimAssessment, ...]
    coverage: Coverage
    assessed_content_score: Score | None
    document_score: Score | None
    verdict: Text | None
    warnings: tuple[str, ...]
    unavailable_reasons: tuple[str, ...]
    explanation: Text
