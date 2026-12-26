"""S03. Adapter máy chủ, chỉ cấp quyền cho truy vấn và dự phòng miễn phí đã duyệt."""
import asyncio
from collections import Counter
from datetime import UTC, datetime
import json
from urllib.parse import urldefrag
from uuid import uuid4

import httpx
from pydantic import AwareDatetime, Field, model_validator

from .ban_chup import (ArchiveSearch, FreshCapture, Hash, Key, Page, PageGrant,
                       SearchEvent, input_hash)
from .doi_soat_nguon import FreshReceipt, RegistryEntry
from .hop_dong import Contract, NewsDocument, Snapshot, digest
from .nguon_html import fetch_public, valid_url
from .truy_hoi import query_texts, url_key
from .van_ban import extract


class FreePermit(Contract):
    """Biên nhận từ vận hành. Không nhận qua request, không tự xác nhận tài khoản."""
    reference: Key
    account_review: Key
    key_sha256: Hash
    reconciliation_ref: Key
    input_sha256: Hash
    confirmation_sha256: Hash | None = None
    approved_queries: tuple[Hash, ...] = Field(min_length=1, max_length=10)
    valid_from: AwareDatetime
    valid_until: AwareDatetime
    payg: bool
    credits: int = Field(ge=1, le=10)
    free_remaining: int = Field(ge=1)
    unreconciled: int = Field(ge=0)

    @model_validator(mode="after")
    def only_free(self):
        if (self.payg or self.unreconciled or self.credits > self.free_remaining or
                self.valid_until <= self.valid_from):
            raise ValueError("ACCOUNT_NOT_CLEARED")
        return self


class Review(Contract):
    grant: PageGrant
    verified_full_sha256: Hash | None = None
    origin_url: str | None = None
    published_at: AwareDatetime | None = None
    entry: RegistryEntry | None = None


def now():
    return datetime.now(UTC)


def confirmation_hash(analysis_id, doc):
    """Lập khi vận hành đã đối chiếu sự kiện xác nhận của lượt, không lấy từ client."""
    doc = NewsDocument.model_validate_json(doc.model_dump_json())
    scope = doc.scope
    if (scope.extraction_completeness != "PARTIAL" or not scope.user_confirmed
            or scope.confirmed_at > now() or "PARTIAL_EXTRACTION" not in doc.warnings
            or (doc.retrieved_at and scope.confirmed_at < doc.retrieved_at)):
        raise ValueError("INVALID_CONFIRMATION")
    return digest(json.dumps([analysis_id, doc.model_dump(mode="json")], sort_keys=True))


def _check(permit, doc, analysis_id):
    if (not permit.valid_from <= now() < permit.valid_until or
            input_hash(doc) != permit.input_sha256):
        raise ValueError("SEARCH_PERMISSION")
    if doc.scope.extraction_completeness == "PARTIAL" and not doc.scope.user_confirmed:
        raise ValueError("NEED_USER_ACTION")
    if doc.scope.user_confirmed or permit.confirmation_sha256 is not None:
        if permit.confirmation_sha256 != confirmation_hash(analysis_id, doc):
            raise ValueError("CONFIRMATION_DRIFT")


def _reserve(store, permit, doc, aid, qid, text):
    """Giữ một tín chỉ trước khi gửi. Không phát lại sau gián đoạn."""
    with store.connect() as db:
        _check(permit, doc, aid)
        if digest(text) not in permit.approved_queries:
            raise ValueError("QUERY_NOT_APPROVED")
        db.execute("""CREATE TABLE IF NOT EXISTS free_search(
            approval TEXT NOT NULL, account_review TEXT NOT NULL, permit_hash TEXT NOT NULL,
            analysis_id TEXT NOT NULL, query_id TEXT NOT NULL, query_sha256 TEXT NOT NULL,
            reserved_at TEXT NOT NULL, state TEXT NOT NULL, receipt TEXT,
            account_hash TEXT NOT NULL, rejected_hits INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(approval,query_id), UNIQUE(analysis_id,query_id))""")
        if db.execute("SELECT 1 FROM free_search WHERE state='PENDING'").fetchone():
            raise ValueError("UNRECONCILED_SEARCH")
        fingerprint = digest(permit.model_dump_json())
        account = digest(json.dumps([permit.key_sha256, permit.free_remaining, permit.reconciliation_ref]))
        if db.execute("SELECT 1 FROM free_search WHERE account_review=? AND account_hash!=?",
                      (permit.account_review, account)).fetchone():
            raise ValueError("ACCOUNT_REVIEW_DRIFT")
        if db.execute("""SELECT 1 FROM free_search WHERE (approval=? AND
                       (permit_hash!=? OR analysis_id!=?)) OR
                       (analysis_id=? AND (approval!=? OR query_id=?))""",
                      (permit.reference, fingerprint, aid, aid, permit.reference, qid)).fetchone():
            raise ValueError("SEARCH_REUSE")
        total, batch = db.execute("""SELECT sum(state!='RELEASED'),coalesce(sum(approval=?),0)
            FROM free_search WHERE account_review=?""",
            (permit.reference, permit.account_review)).fetchone()
        if (total or 0) >= permit.free_remaining or batch >= permit.credits:
            return False
        db.execute("INSERT INTO free_search VALUES(?,?,?,?,?,?,?,'PENDING',NULL,?,0)",
                   (permit.reference, permit.account_review, fingerprint, aid, qid,
                    digest(text), now().isoformat(), account))
    return True


def reconcile(store, approval, query_id, *, used, proof_ref):
    """Chỉ xử lý lượt treo khi đã có đối soát từ nhà cung cấp. Giữ lịch sử."""
    if type(used) is not bool or not isinstance(proof_ref, str) or not proof_ref.strip():
        raise ValueError("EVIDENCE_REQUIRED")
    with store.connect() as db:
        changed = db.execute("""UPDATE free_search SET state=?, receipt=?
            WHERE approval=? AND query_id=? AND state='PENDING'""",
            ("CONSUMED" if used else "RELEASED", digest(proof_ref), approval, query_id))
        if changed.rowcount != 1:
            raise ValueError("INVALID_RESERVATION")


def _target(url):
    if ("."+valid_url(url)).endswith((".example", ".invalid", ".test", ".example.com",
                                     ".example.net", ".example.org")):
        raise ValueError("FIXTURE_TARGET")
    return urldefrag(url).url


async def _search(text, key):
    """Chỉ URL. Không đưa snippet, câu trả lời hoặc văn bản từ Search vào S04."""
    data = dict(query=text, topic="general", search_depth="basic", auto_parameters=False,
                max_results=5, include_usage=True, include_raw_content=False, include_answer=False)
    async with asyncio.timeout(15), httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
        async with client.stream("POST", "https://api.tavily.com/search", json=data,
                                 headers={"Authorization": "Bearer "+key, "Accept-Encoding": "identity"}) as r:
            if r.status_code != 200 or r.headers.get("Content-Encoding", "identity") != "identity":
                raise ValueError("PROVIDER_RESPONSE")
            raw = bytearray()
            async for chunk in r.aiter_raw():
                if len(raw) + len(chunk) > 1_000_000:
                    raise ValueError("PROVIDER_LIMIT")
                raw.extend(chunk)
    result = json.loads(raw)
    if not isinstance(result, dict) or result.get("query") != text:
        raise ValueError("PROVIDER_QUERY")
    usage, receipt, hits = result.get("usage"), result.get("request_id"), result.get("results")
    if (not isinstance(usage, dict) or type(usage.get("credits")) is not int or usage["credits"] != 1
            or not isinstance(receipt, str) or not receipt.strip()
            or not isinstance(hits, list) or len(hits) > 5):
        raise ValueError("PROVIDER_USAGE")
    urls = []
    for hit in hits:
        url = hit.get("url") if isinstance(hit, dict) else None
        try:
            urls.append(_target(url))
        except ValueError:
            continue
    return urls, digest(receipt), len(hits)-len(urls)


async def _page(url, sid, permit, authorize, review):
    def allowed(target):
        return (permit.valid_from <= now() < permit.valid_until and
                _target(target) == target and authorize(target) is True)

    def missing(status):
        return Page(source_id=sid, original_url=url, retrieved_at=now(), status=status), None

    try:
        if not allowed(url):
            return missing("ACCESS_DENIED")
        article = await fetch_public(url, authorize=allowed)
        rights = review(sid, article)
        if not isinstance(rights, Review):
            return missing("ACCESS_DENIED")
        rights = Review.model_validate_json(rights.model_dump_json())
        g = rights.grant
        if (g.source_id != sid or g.final_url != article.final_url or
                g.body_sha256 != digest(article.text) or article.original_url != url or
                (g.scope == "COMPLETE" and g.body_sha256 != rights.verified_full_sha256) or
                (rights.published_at and rights.published_at > article.retrieved_at) or
                not g.valid_from <= article.retrieved_at <= now() < g.valid_until or
                (rights.entry and rights.entry.source_id != sid)):
            return missing("ACCESS_DENIED")
        if rights.origin_url:
            _target(rights.origin_url)
        page = Page(source_id=sid, original_url=url, redirects=article.redirect_chain,
                    retrieved_at=article.retrieved_at, title=article.title, body=article.text,
                    published_at=rights.published_at, origin_url=rights.origin_url,
                    status=g.scope, body_sha256=g.body_sha256, permission_ref=g.reference)
        if page.final_url != article.final_url:
            return missing("ACCESS_DENIED")
        return page, rights
    except TimeoutError:
        return missing("TIMEOUT")
    except (ValueError, OSError) as exc:
        if str(exc) in ("ACCESS_RESTRICTED", "FETCH_NOT_AUTHORIZED"):
            return missing("ACCESS_DENIED")
        return missing("NOT_READ")


async def collect(doc, *, store, analysis_id, permit, key, authorize, review):
    """Chỉ gọi từ backend với biên nhận độc lập. Không tự retry, không ghi bài xuống đĩa."""
    if not isinstance(permit, FreePermit) or not isinstance(key, str) or not key.strip():
        raise ValueError("LIVE_DISABLED")
    permit = FreePermit.model_validate_json(permit.model_dump_json())
    if digest(key) != permit.key_sha256:
        raise ValueError("ACCOUNT_NOT_CLEARED")
    _check(permit, doc, analysis_id)
    claims = extract(doc, Snapshot(execution_mode="LIVE")).claims
    selected = sorted((c for c in claims if c.selected), key=lambda c: c.is_critical_claim is not True)
    plan = [(c.claim_id, kind, text) for c in selected for kind, text in query_texts(c)]
    if not plan or Counter(digest(text) for _, _, text in plan) != Counter(permit.approved_queries):
        raise ValueError("QUERY_NOT_APPROVED")
    events, pages, grants, registry = [], {}, [], []
    blocked = False
    original = {url_key(u) for u in (doc.original_url, doc.source_url) if u}
    for claim in selected:
        # Xen kẽ hai truy vấn để giữ cơ hội gặp nguồn khác với chính phát biểu.
        records = []
        for cid, kind, text in plan:
            if cid != claim.claim_id:
                continue
            qid = cid+"-"+kind
            status, urls = "LIMIT", []
            if not blocked and _reserve(store, permit, doc, analysis_id, qid, text):
                try:
                    urls, receipt, rejected = await _search(text, key)
                except (TimeoutError, httpx.TimeoutException):
                    status, blocked = "TIMEOUT", True
                except (httpx.HTTPError, OSError, ValueError, RecursionError):
                    status, blocked = "ERROR", True
                else:
                    with store.connect() as db:
                        if db.execute("SELECT 1 FROM free_search WHERE receipt=?", (receipt,)).fetchone():
                            status, blocked, urls = "ERROR", True, []
                        elif db.execute("""UPDATE free_search SET state='CONSUMED',receipt=?,rejected_hits=?
                                WHERE approval=? AND query_id=? AND state='PENDING'""",
                                (receipt, rejected, permit.reference, qid)).rowcount != 1:
                            raise ValueError("RESERVATION_DRIFT")
                        else:
                            status = "OK"
            records.append((qid, digest(text), status, now(), urls))
        queue = {}
        for pos in range(5):
            for *_, urls in records:
                if pos < len(urls):
                    queue.setdefault(url_key(urls[pos]), urls[pos])
        ids = {}
        slots = 5
        for canonical, url in queue.items():
            # Ngoài hạn mức chỉ lưu metadata, kể cả khi claim khác đã tải URL này.
            address = digest(json.dumps(canonical))
            sid = "P"+address
            if not slots or canonical in original:
                sid = "M"+address
                pages.setdefault(sid, Page(source_id=sid, original_url=url, retrieved_at=now(),
                                           status="METADATA_ONLY"))
            else:
                slots -= 1
            if sid not in pages:
                _check(permit, doc, analysis_id)
                pages[sid], rights = await _page(url, sid, permit,
                    lambda u: url_key(u) not in original and authorize(u), review)
                if rights:
                    grants.append(rights.grant)
                    if rights.entry:
                        registry.append(rights.entry)
            ids[canonical] = sid
        for qid, hashed, status, at, urls in records:
            keys = tuple(dict.fromkeys(ids[url_key(url)] for url in urls))
            events.append(SearchEvent(query_id=qid, query_sha256=hashed, collected_at=at,
                                      status=status, sources=keys, attempt=0 if status == "LIMIT" else 1))
    _check(permit, doc, analysis_id)
    data = FreshCapture(version="retrieval-1", mode="LIVE", provider="TAVILY_BASIC",
                        capture_id=uuid4().hex, input_sha256=input_hash(doc), captured_at=now(),
                        permission_ref=permit.reference, searches=tuple(events), pages=tuple(pages.values()))
    grant = FreshReceipt(mode="LIVE", archive_sha256=digest(data.model_dump_json()),
                         valid_until=permit.valid_until, reference=permit.reference,
                         page_grants=tuple(grants), registry=tuple(registry))
    return ArchiveSearch.fresh(data, grant, doc)
