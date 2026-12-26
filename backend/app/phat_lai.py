"""S08 REPLAY nội bộ. Kho do bên vận hành cấp, không nhận đường dẫn hay bằng chứng từ API."""
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
import re
from pathlib import Path
from typing import Callable, Literal

from pydantic import AwareDatetime, Field, field_validator
from pydantic_core import to_json

from .ban_chup import ArchiveSearch, Capture, Hash, Page, PageGrant, input_hash, read_json
from .dieu_phoi import archive_config, expose_predictions, process_archive
from .doi_soat_nguon import Receipt
from .hop_dong import AnalysisRequest, Contract, NewsDocument, Verification, VerificationReport
from .kho import Fault
from .nguon_html import Article, adapt_article
from .van_ban import read_text
from .xac_minh import ModelRegistry, verify_pairs


class Permit(Contract):
    """Biên nhận nội bộ cho một đầu vào. Tách khỏi dữ liệu lấy từ Search."""
    receipt: Receipt
    allow_internal_report: Literal[True]
    text: str | None = Field(default=None, max_length=30000)
    excerpt: bool = False
    article: Page | None = None
    input_grant: PageGrant | None = None
    verified_full_sha256: Hash | None = None

    @field_validator("allow_internal_report", mode="before")
    @classmethod
    def require_explicit_consent(cls, value):
        # Literal[True] cũng nhận số 1 theo so sánh bằng của Python.
        if value is not True:
            raise ValueError("REPORT_PERMISSION_REQUIRED")
        return value


class Record(Contract):
    """Giữ dự đoán và dấu đối chiếu. Không lưu thêm bản tin, đoạn hay truy vấn trong DB."""
    report: VerificationReport
    capture_id: str
    captured_at: AwareDatetime
    archive_sha256: Hash
    stages: dict[str, Hash]
    predictions: dict[str, tuple[Verification, ...]]


def fingerprint(value):
    return sha256(to_json(value)).hexdigest()


@dataclass(frozen=True)
class View:
    source: "Replay"
    archive: ArchiveSearch
    document: NewsDocument
    traces: tuple
    report: VerificationReport
    stages: dict

    def record(self):
        return Record(report=self.report, capture_id=self.archive.data.capture_id,
                      captured_at=self.archive.data.captured_at, archive_sha256=self.archive.grant.archive_sha256,
                      stages=self.stages,
                      predictions={t.candidates.claim_id: t.verifications for t in self.traces})

    def public(self):
        # Quyền đọc bài URL và quyền đọc các trang bằng chứng có thể hết hạn riêng.
        self.source.open(self.report.config)
        return expose_predictions(dict(
            execution_mode="REPLAY", disclaimer="Phát lại bản đã lưu, không tìm kiếm trực tuyến.",
            capture_id=self.archive.data.capture_id, captured_at=self.archive.data.captured_at.isoformat(),
            archive_sha256=self.archive.grant.archive_sha256, network_calls=0,
            document=self.document.model_dump(mode="json"), claims=self.archive.claim_set.model_dump(mode="json"),
            traces=[t.model_dump(mode="json") for t in self.traces],
            report=self.report.model_dump(mode="json")))


@dataclass(frozen=True)
class Replay:
    """Chỉ cấu hình từ máy chủ. Mỗi kho dùng một SQLite riêng cho hàng đợi."""
    root: Path
    key: str
    registry: ModelRegistry | None = None
    ranker: str = "TFIDF"
    clock: Callable = lambda: datetime.now(UTC)

    def _read(self, folder, limit):
        if not re.fullmatch(r"[a-f0-9]{64}", self.key):
            raise ValueError("REPLAY_KEY")
        path = self.root / folder / (self.key+".json")
        if path.resolve(strict=True) != path or not path.is_file():
            raise ValueError("REPLAY_PATH")
        with path.open("rb") as f:
            raw = f.read(limit+1)
        if len(raw) > limit:
            raise ValueError("REPLAY_SIZE")
        return raw

    def open(self, config=None):
        """Kiểm lại cả hai tệp và quyền ở lần dùng hiện tại, kể cả sau reload."""
        try:
            raw = self._read("ban_chup", 8_000_000)
            grant_bytes = self._read("phep_phat_lai", 512_000)
            permit = read_json(Permit, grant_bytes)
            if sha256(raw).hexdigest() != self.key or permit.receipt.archive_sha256 != self.key:
                raise ValueError("REPLAY_HASH")
            capture = read_json(Capture, raw)
            if capture.mode != "REPLAY" or permit.receipt.mode != "REPLAY":
                raise ValueError("REPLAY_MODE")
            session = Session(self, permit, raw, sha256(grant_bytes).hexdigest())
            session.validate(capture)
            if config is not None and session.config(config.model_id, config.ranker)[0] != config:
                raise ValueError("REPLAY_DRIFT")
            return session
        except (OSError, ValueError, TypeError, RecursionError, OverflowError, KeyError):
            raise Fault("REPLAY_UNAVAILABLE", 403) from None


@dataclass(frozen=True)
class Session:
    source: Replay
    permit: Permit
    raw: bytes
    pin: str

    def request(self, request_id, model_id=None):
        p = self.permit
        return AnalysisRequest(request_id=request_id, model_id=model_id, execution_mode="REPLAY",
            input_type="url" if p.article else "text", excerpt=p.excerpt,
            content=p.article.original_url if p.article else p.text)

    def config(self, model_id=None, ranker=None):
        if model_id == "unavailable" and self.source.registry is None:
            model_id = None
        device = self.source.registry.device if self.source.registry else "none"
        return archive_config("REPLAY", self.source.registry, model_id,
                              ranker or self.source.ranker, "m03-replay-v1-"+self.pin+"-"+device)

    def document(self, scope=None):
        p = self.permit
        req = self.request("replay")
        if p.article is not None:
            page, g = p.article, p.input_grant
            if (p.text is not None or not page.body or not g or g.source_id != page.source_id
                    or g.scope != page.status or g.reference != page.permission_ref):
                raise ValueError("INPUT_RIGHTS")
            article = Article(page.original_url, page.final_url, page.retrieved_at, page.body,
                              page.title, len(page.redirects), page.redirects)
            doc = adapt_article(req, article, verify=lambda _: g, clock=self.source.clock,
                                verified_full_sha256=p.verified_full_sha256).document
        else:
            if p.input_grant or p.verified_full_sha256:
                raise ValueError("MIXED_INPUT")
            doc = read_text(req)
        if scope is None or scope == doc.scope:
            return doc
        original = scope.model_copy(update=dict(user_confirmed=False, confirmed_at=None, confirmation_ref=None))
        if (original != doc.scope or original.extraction_completeness != "PARTIAL"
                or not scope.user_confirmed or scope.confirmed_at > self.source.clock()
                or (doc.retrieved_at and scope.confirmed_at < doc.retrieved_at)):
            raise ValueError("REPLAY_SCOPE")
        return doc.model_copy(update={"scope":scope})

    def validate(self, capture):
        doc = self.document()
        if (input_hash(doc) != capture.input_sha256 or
                (doc.retrieved_at and doc.retrieved_at > capture.captured_at)):
            raise ValueError("INPUT_DRIFT")
        # Chỉ kiểm quyền. Chưa chạy S02 khi phần trích chưa được xác nhận.
        capture.check_permissions(self.permit.receipt, self.source.clock())

    def process(self, aid, config, scope=None, *, saved=None,
                progress=lambda *a: None, checkpoint=lambda *a: None):
        stages = {}

        def mark(stage, data):
            stages[stage] = fingerprint(data)
            if not (stage == "S01" and scope is not None):
                checkpoint(stage, {"sha256": stages[stage]})

        progress("S01", 0, 1)
        doc = self.document(scope)
        mark("S01", self.document())
        progress("S01", 1, 1)
        if doc.scope.extraction_completeness == "PARTIAL" and not doc.scope.user_confirmed:
            return doc
        progress("S02", 0, 1)
        archive = ArchiveSearch(self.raw, self.permit.receipt, doc, clock=self.source.clock)
        mark("S02", archive.claim_set)
        progress("S02", 1, 1)
        expected, model = self.config(config.model_id, config.ranker)
        if expected != config:
            raise ValueError("REPLAY_DRIFT")
        if saved is None:
            predict = self.source.registry.predictor(model) if model else None
            def verify(claim, items):
                return verify_pairs(claim, items, config, predict=predict)
        else:
            # Chỉ tái lập báo cáo. Không chạy lại mô hình.
            def verify(claim, items):
                return saved.predictions[claim.claim_id]
        report, traces = process_archive(aid, archive, doc, config, verify,
                                         progress=progress, checkpoint=mark)
        result = View(self.source, archive, doc, traces, report, stages)
        if saved is not None and result.record() != saved:
            raise ValueError("REPLAY_RESULT_DRIFT")
        return result
