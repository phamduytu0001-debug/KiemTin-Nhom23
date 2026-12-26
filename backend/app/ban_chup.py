"""S03/S08. Đọc bản chụp có phê duyệt riêng. Không có đường gọi mạng hoặc tra nhãn."""
from datetime import datetime, UTC
from hashlib import sha256
import json
from types import MappingProxyType
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, model_validator

from .hop_dong import Contract, Snapshot, SourceDocument, Text, digest
from .nguon_html import valid_url
from .truy_hoi import Query, SourceTrace, query_texts, retrieve, url_key
from .van_ban import extract

Key=Annotated[str,Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")]
Hash=Annotated[str,Field(pattern=r"^[0-9a-f]{64}$")]
Mode=Literal["MOCK","REPLAY"]


class PageGrant(Contract):
    """Quyền dùng đúng phần văn bản trong REPLAY, cấp bên ngoài bản chụp."""
    source_id: Key
    reference: Key
    final_url: Text
    body_sha256: Hash
    scope: Literal["COMPLETE","PARTIAL"]
    valid_from: AwareDatetime
    valid_until: AwareDatetime

    @model_validator(mode="after")
    def check(self):
        valid_url(self.final_url)
        if self.valid_from>=self.valid_until:
            raise ValueError("EMPTY_PERMISSION_WINDOW")
        return self


class Grant(Contract):
    """Dấu phê duyệt do bên vận hành giữ riêng, không lấy từ đối tượng bản chụp."""
    archive_sha256: Hash
    mode: Mode
    reference: Key
    valid_until: AwareDatetime
    page_grants: tuple[PageGrant,...] = Field(default=(),max_length=25)


class Page(Contract):
    source_id: Key
    original_url: Text
    redirects: tuple[Text,...] = Field(default=(),max_length=3)
    retrieved_at: AwareDatetime
    published_at: AwareDatetime | None = None
    title: Text | None = None
    origin_url: Text | None = None  # tài liệu gốc của chính dữ kiện được dẫn, nếu xác định rõ
    status: Literal["COMPLETE","PARTIAL","METADATA_ONLY","NOT_READ","TIMEOUT","ACCESS_DENIED"]
    permission_ref: Key | None = None
    body: Text | None = Field(default=None,max_length=30_000)
    body_sha256: Hash | None = None

    @property
    def final_url(self):
        return self.redirects[-1] if self.redirects else self.original_url

    @model_validator(mode="after")
    def check(self):
        urls=(self.original_url, *self.redirects)
        for url in urls:
            valid_url(url)
        if len({url_key(url) for url in urls})!=len(urls):
            raise ValueError("REDIRECT_LOOP")
        if self.origin_url:
            valid_url(self.origin_url)
        if self.status in ("COMPLETE","PARTIAL"):
            if not self.permission_ref or not self.body or digest(self.body)!=self.body_sha256:
                raise ValueError("MISSING_PERMISSION_OR_HASH")
        elif self.body is not None or self.body_sha256 is not None:
            raise ValueError("UNREAD_CONTENT")
        return self

    def document(self):
        if self.body is None:
            raise ValueError("NOT_READ")
        return SourceDocument(source_id=self.source_id,url=self.final_url,content=self.body,
              content_hash=self.body_sha256,retrieved_at=self.retrieved_at,published_at=self.published_at)

    def trace(self):
        return SourceTrace(source_id=self.source_id,original_url=self.original_url,
            final_url=self.final_url,source_domain=url_key(self.final_url)[1],
            title=self.title,published_at=self.published_at,retrieved_at=self.retrieved_at,
            content_status=self.status,body_sha256=self.body_sha256)


class SearchEvent(Contract):
    query_id: Key
    query_sha256: Hash
    collected_at: AwareDatetime
    status: Literal["OK","TIMEOUT","LIMIT","ERROR"]
    sources: tuple[Key,...] = Field(max_length=5)
    attempt: int = Field(ge=0,le=2)


class Capture(Contract):
    version: Literal["retrieval-1"]
    mode: Mode
    provider: Key
    capture_id: Key
    permission_ref: Key
    input_sha256: Hash
    captured_at: AwareDatetime
    searches: tuple[SearchEvent,...] = Field(max_length=10)
    pages: tuple[Page,...] = Field(max_length=50)

    @model_validator(mode="after")
    def check(self):
        pages={p.source_id:p for p in self.pages}
        if len(pages)!=len(self.pages):
            raise ValueError("DUPLICATE_SOURCE_ID")
        if any(p.retrieved_at>self.captured_at or (p.published_at and p.published_at>p.retrieved_at)
               for p in self.pages):
            raise ValueError("FUTURE_PAGE")
        if sum(p.status!="METADATA_ONLY" for p in self.pages)>25:
            raise ValueError("FETCH_LIMIT")
        if self.mode in ("REPLAY","LIVE") and any(
                ("."+valid_url(url)).endswith((".example",".invalid",".test",".example.com",
                                               ".example.org",".example.net"))
                for p in self.pages for url in (p.original_url,*p.redirects,p.origin_url) if url):
            raise ValueError("FIXTURE_IN_REPLAY")
        attempts={}
        calls={}
        used=set()
        per_claim={}
        for event in self.searches:
            claim,sep,kind=event.query_id.rpartition("-")
            if not claim or not sep or kind not in ("DIRECT","NEUTRAL"):
                raise ValueError("QUERY_ID")
            calls[claim]=calls.get(claim,0)+int(event.attempt>0)
            if calls[claim]>2:
                raise ValueError("CLAIM_SEARCH_LIMIT")
            prior=attempts.get(event.query_id)
            if event.attempt==0:
                if self.mode!="LIVE" or event.status!="LIMIT" or event.sources or prior:
                    raise ValueError("INVALID_UNSENT_QUERY")
            elif event.attempt==1:
                if prior:raise ValueError("REPEATED_QUERY")
            elif (not prior or prior.attempt!=1 or prior.status!="TIMEOUT" or
                  prior.query_sha256!=event.query_sha256 or event.collected_at<prior.collected_at):
                raise ValueError("INVALID_RETRY")
            if event.collected_at>self.captured_at or (event.status!="OK" and event.sources):
                raise ValueError("INVALID_EVENT")
            if len(set(event.sources))!=len(event.sources):
                raise ValueError("DUPLICATE_EVENT_SOURCE")
            if not set(event.sources)<=pages.keys():
                raise ValueError("UNLINKED_SOURCE")
            used.update(event.sources)
            fetched=per_claim.setdefault(claim,set())
            fetched.update(k for k in event.sources if pages[k].status!="METADATA_ONLY")
            if len(fetched)>5 or len(per_claim)>5:
                raise ValueError("CLAIM_LIMIT")
            attempts[event.query_id]=event
        if used!=pages.keys():
            raise ValueError("UNUSED_SOURCE")
        return self


    def check_permissions(self, grant, now):
        if self.permission_ref != grant.reference or self.mode != grant.mode:
            raise ValueError("UNAPPROVED_ARCHIVE")
        if self.mode in ("REPLAY","LIVE") or grant.page_grants:
            rights={r.source_id:r for r in grant.page_grants}
            bodies={p.source_id:p for p in self.pages if p.body is not None}
            if len(rights)!=len(grant.page_grants) or rights.keys()!=bodies.keys():
                raise ValueError("PAGE_PERMISSION_SET")
            for key,page in bodies.items():
                r=rights[key]
                if ((r.reference,r.final_url,r.body_sha256,r.scope)!=
                    (page.permission_ref,page.final_url,page.body_sha256,page.status)):
                    raise ValueError("PAGE_PERMISSION_MISMATCH")
                if not r.valid_from<=page.retrieved_at<r.valid_until:
                    raise ValueError("PAGE_COLLECTION_WINDOW")
        self.check_time(grant, now)

    def check_time(self, grant, now):
        if not self.captured_at<=now<grant.valid_until:
            raise ValueError("OUTSIDE_PERMISSION_WINDOW")
        if any(not r.valid_from<=now<r.valid_until for r in grant.page_grants):
            raise ValueError("PAGE_PERMISSION_EXPIRED")


class FreshCapture(Capture):
    """Đầu vào trong RAM từ adapter máy chủ, không khôi phục LIVE qua kho bản chụp."""
    mode: Literal["LIVE"]


class FreshGrant(Grant):
    mode: Literal["LIVE"]


def _unique(pairs):
    data={}
    for key,value in pairs:
        if key in data:
            raise ValueError("DUPLICATE_JSON_KEY")
        data[key]=value
    return data


def read_json(schema,raw):
    json.loads(raw,object_pairs_hook=_unique)
    return schema.model_validate_json(raw)


def input_hash(doc):
    # Không cho dùng chung bản chụp khi đổi nguồn, phần trích hoặc nội dung.
    return digest(json.dumps([doc.input_type,doc.original_url,doc.source_url,doc.raw_sha256,
        doc.scope.assessment_scope,doc.scope.extraction_completeness],ensure_ascii=False))


def source_chains(pages):
    """Chỉ nối liên kết có khai báo rõ tài liệu gốc của cùng dữ kiện, dừng khi mơ hồ."""
    aliases={}
    for p in pages:
        for url in (p.original_url,*p.redirects):
            aliases.setdefault(url_key(url),[]).append(p)
    result={}
    for page in pages:
        current=page
        chain=[]
        seen=set()
        while current.source_id not in seen:
            seen.add(current.source_id)
            chain.extend((current.original_url,*current.redirects))
            if not current.origin_url:
                break
            chain.append(current.origin_url)
            matches=aliases.get(url_key(current.origin_url),())
            if len(matches)!=1:
                break
            current=matches[0]
        result[page.source_id]=tuple(dict.fromkeys(chain))
    return result


class ArchiveSearch:
    """Nạp một lần cho một lượt. Chỉ ghi nhận kết quả tìm kiếm thực sự có trong bản lưu."""
    def __init__(self,raw:bytes,grant:Grant,doc,*,clock=lambda:datetime.now(UTC)):
        if len(raw)>8_000_000 or sha256(raw).hexdigest()!=grant.archive_sha256:
            raise ValueError("ARCHIVE_HASH_OR_SIZE")
        data=read_json(Capture,raw)
        self._bind(data,grant,doc,clock)

    @classmethod
    def fresh(cls,data:FreshCapture,grant:FreshGrant,doc,*,clock=lambda:datetime.now(UTC)):
        """Chỉ adapter LIVE nội bộ gọi sau thu thập, tách khỏi đường đọc JSON lưu trước."""
        if type(data) is not FreshCapture or not isinstance(grant,FreshGrant):
            raise ValueError("LIVE_CONTEXT")
        raw=data.model_dump_json().encode()
        if len(raw)>8_000_000 or sha256(raw).hexdigest()!=grant.archive_sha256:
            raise ValueError("ARCHIVE_HASH_OR_SIZE")
        # Kiểm cả các trường lồng nhau dù adapter tạo bản sao qua model_copy.
        data=read_json(FreshCapture,raw)
        grant=read_json(type(grant),grant.model_dump_json())
        result=cls.__new__(cls)
        result._bind(data,grant,doc,clock)
        return result

    def _bind(self,data,grant,doc,clock):
        data.check_permissions(grant, clock())
        if input_hash(doc)!=data.input_sha256:
            raise ValueError("INPUT_DRIFT")
        if doc.scope.extraction_completeness=="PARTIAL" and not doc.scope.user_confirmed:
            raise ValueError("SCOPE_NOT_CONFIRMED")
        self.data,self.grant,self.clock=data,grant,clock
        self.claim_set=extract(doc,Snapshot(execution_mode=data.mode))
        self.selected=tuple(c for c in self.claim_set.claims if c.selected)
        expected={f"{c.claim_id}-{kind}":digest(text)
                  for c in self.selected for kind,text in query_texts(c)}
        if any(expected.get(e.query_id)!=e.query_sha256 for e in data.searches):
            raise ValueError("QUERY_DRIFT")
        self.events=MappingProxyType({q.query_id:q for q in data.searches})
        self.sources=tuple(p.document() for p in data.pages if p.body is not None)
        self.metadata=MappingProxyType({p.source_id:p.trace() for p in data.pages})
        self.unread=MappingProxyType({p.source_id:p.status for p in data.pages if p.body is None})
        self.chains=MappingProxyType(source_chains(data.pages))

    @property
    def mode(self):
        return self.data.mode

    def check_time(self):
        self.data.check_time(self.grant,self.clock())

    def search(self,query_id,kind,text):
        self.check_time()
        event=self.events.get(query_id)
        if event is None:
            return Query(query_id=query_id,kind=kind,text=text,source_ids=(),provider=self.data.provider,
                         status="NO_CAPTURE",attempt=0)
        if event.query_sha256!=digest(text) or not query_id.endswith("-"+kind):
            raise ValueError("QUERY_DRIFT")
        return Query(query_id=query_id,kind=kind,text=text,source_ids=event.sources,
                     provider=self.data.provider,status=event.status,collected_at=event.collected_at,
                     attempt=event.attempt)

    def candidates(self,doc,claim,config):
        self.check_time()
        if (config.execution_mode!=self.data.mode or input_hash(doc)!=self.data.input_sha256
                or doc.document_id!=self.claim_set.document_id
                or (doc.scope.extraction_completeness=="PARTIAL" and not doc.scope.user_confirmed)):
            raise ValueError("ARCHIVE_CONTEXT")
        if claim not in self.selected:
            raise ValueError("CLAIM_DRIFT")
        return retrieve(doc,claim,self.sources,config,provider=self,unread=self.unread,
                        url_chains=self.chains,metadata=self.metadata,
                        archive_sha256=self.grant.archive_sha256)
