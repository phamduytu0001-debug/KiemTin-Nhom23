"""S03. Xếp hạng hai cách trên cùng kho ứng viên có quyền đọc. Không gọi Search."""
import math
import re
import unicodedata
from datetime import datetime
from collections import Counter
from itertools import zip_longest
from typing import Literal, Protocol
from urllib.parse import urlsplit

from pydantic import AwareDatetime, Field, model_validator

from .hop_dong import (Claim, Contract, Evidence, NewsDocument, Snapshot, SourceDocument,
                       Span, Text, Unit, digest)
from .van_ban import TIME, split_sentences


class Query(Contract):
    query_id: Text
    kind: Literal["DIRECT","NEUTRAL"]
    text: Text
    source_ids: tuple[str,...]
    provider: Text = "local-mock"
    collected_at: datetime | None = None
    status: Literal["OK","TIMEOUT","NO_CAPTURE","LIMIT","ERROR"] = "OK"
    attempt: int = Field(default=1,ge=0,le=2)


class SearchProvider(Protocol):
    mode: str

    def search(self, query_id: str, kind: str, text: str) -> Query: ...


class LocalSearch:
    mode="MOCK"

    def __init__(self,sources):
        self.sources=sources

    def search(self,query_id,kind,text):
        scores=rankings(text,[s.content for s in self.sources])
        hits=sorted(((s,sc[0]) for s,sc in zip(self.sources,scores,strict=True) if sc[0]>0),
                    key=lambda v:(-v[1],v[0].source_id))[:5]
        return Query(query_id=query_id,kind=kind,text=text,source_ids=tuple(s.source_id for s,_ in hits))


class CopySignal(Contract):
    """D53. left=None là bài đầu vào. Cosine không quyết định loại hay tính độc lập."""
    left: Text | None
    right: Text
    same_url: bool
    same_text: bool
    cosine: Unit
    different_numbers: bool
    different_negation_terms: bool


class SourceTrace(Contract):
    """Metadata mỗi nguồn. Thứ tự trả về từng lần tìm nằm trong Query.source_ids."""
    source_id: Text
    original_url: Text
    final_url: Text
    source_domain: Text
    title: Text | None
    published_at: AwareDatetime | None
    retrieved_at: AwareDatetime
    content_status: Literal["COMPLETE","PARTIAL","METADATA_ONLY","NOT_READ","TIMEOUT","ACCESS_DENIED"]
    body_sha256: Text | None = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def check_source(self):
        if (self.source_domain!=url_key(self.final_url)[1] or
                (self.content_status in ("COMPLETE","PARTIAL"))!=(self.body_sha256 is not None)):
            raise ValueError("SOURCE_METADATA_DRIFT")
        return self


class SearchSummary(Contract):
    queries_executed: int
    search_results: int
    documents_retrieved: int
    candidate_count: int
    processing_status: Literal["COMPLETED","PARTIAL","FAILED"]


def summarize_search(queries, sources, candidates):
    read=sum(s.body_sha256 is not None for s in sources)
    failed=any(q.status!="OK" for q in queries)
    unavailable=any(s.content_status in ("TIMEOUT","NOT_READ","ACCESS_DENIED") for s in sources)
    if not read and (unavailable or failed):
        status="FAILED"
    elif failed or unavailable or any(s.content_status=="PARTIAL" for s in sources):
        status="PARTIAL"
    else:
        status="COMPLETED"
    return SearchSummary(queries_executed=sum(q.attempt for q in queries),
        search_results=sum(len(q.source_ids) for q in queries),
        documents_retrieved=read,candidate_count=len(candidates),processing_status=status)


class CandidateEvidenceSet(Contract):
    claim_id: Text
    queries: tuple[Query,...]
    candidates: tuple[Evidence,...]
    excluded: tuple[str,...]
    copy_signals: tuple[CopySignal,...] = ()
    # Chấp nhận biên bản cũ trong SQLite và lỗi trước truy hồi, không tự dựng metadata.
    document_id: Text | None = None
    retrieval_method: Literal["TFIDF","BM25"] | None = None
    source_trace: tuple[SourceTrace,...] = ()
    summary: SearchSummary | None = None
    archive_sha256: Text | None = None

    @model_validator(mode="after")
    def verify_trace(self):
        if self.summary is None:
            if self.document_id or self.retrieval_method or self.source_trace or self.archive_sha256:
                raise ValueError("MISSING_SEARCH_SUMMARY")
            return self
        sources={s.source_id:s for s in self.source_trace}
        if (not self.document_id or not self.retrieval_method or len(sources)!=len(self.source_trace)
                or sources.keys()!={k for q in self.queries for k in q.source_ids}
                or any(e.claim_id!=self.claim_id or e.source_id not in sources
                       or not sources[e.source_id].body_sha256 for e in self.candidates)):
            raise ValueError("SOURCE_TRACE_DRIFT")
        if (len(self.queries)!=2 or self.summary.queries_executed>2 or len(self.candidates)>5
                or len({e.evidence_id for e in self.candidates})!=len(self.candidates)
                or tuple(q.kind for q in self.queries)!=("DIRECT","NEUTRAL")
                or any(q.query_id!=f"{self.claim_id}-{q.kind}" or len(q.source_ids)>5
                       or len(set(q.source_ids))!=len(q.source_ids)
                       or (q.status!="OK" and q.source_ids)
                       or (q.attempt==0 and q.status not in ("NO_CAPTURE","LIMIT"))
                       for q in self.queries)
                or self.summary!=summarize_search(self.queries,self.source_trace,self.candidates)):
            raise ValueError("SEARCH_SUMMARY_DRIFT")
        return self


def words(text):
    return re.findall(r"\d+(?:[.,/]\d+)*|[^\W\d_]+|[%‰]",unicodedata.normalize("NFC",text).casefold())


def query_texts(claim):
    direct=claim.normalized_claim
    # Giữ mốc thời gian, loại giá trị đang cần kiểm khỏi truy vấn trung lập khi phân biệt được.
    dates=[m.span() for m in TIME.finditer(direct)]
    def neutral_value(m):
        return m[0] if any(i<=m.start()<j for i,j in dates) else ""
    neutral=re.sub(r"(?<![\w/.,])[+−-]?\d+(?:[.,]\d+)*(?=\s*(?:%|‰|tỷ\b|triệu\b|km\b|kg\b|nghìn\b|USD\b|đồng\b|người\b|trạm\b|thư viện\b|điểm phần trăm\b))",
                   neutral_value,direct,flags=re.I)
    neutral=" ".join(neutral.split())
    return (("DIRECT",direct),("NEUTRAL",neutral or direct))


def rankings(query, texts):
    """Cosine TF-IDF log mượt và BM25 k1=1.5, b=.75. IDF chỉ từ corpus cục bộ."""
    docs = [Counter(words(t)) for t in texts]
    if not docs:
        return []
    df = Counter(key for row in docs for key in row)
    n = len(docs)
    avg = sum(row.total() for row in docs)/n or 1.
    q=Counter(words(query))
    idf={key:math.log((n+1)/(freq+1))+1 for key,freq in df.items()}

    def length(row):
        return math.sqrt(sum((idf[w]*count)**2 for w,count in row.items() if w in idf))
    qlen = length(q)
    result=[]
    for row in docs:
        dot=bm25=0.
        scale=1.5*(.25+.75*row.total()/avg)
        for w,count in q.items():
            f=row[w]
            if not f:continue
            dot+=count*f*idf[w]**2
            bm25+=math.log(1+(n-df[w]+.5)/(df[w]+.5))*f*2.5/(f+scale)
        norm=qlen*length(row)
        result.append((min(1.,dot/norm) if norm else 0.,bm25))
    return result


def url_key(url):
    """Khóa so trùng kho đã đọc, không dùng để cho phép kết nối."""
    u=urlsplit(url)
    if u.scheme not in ("http","https") or not u.hostname or u.username is not None:
        raise ValueError("INVALID_SOURCE_URL")
    port=u.port or (443 if u.scheme=="https" else 80)
    return u.scheme,u.hostname.rstrip("."),port,u.path or "/",u.query


def canonical_text(text):
    # Không xóa dấu câu, xuống dòng, dấu âm, số, cột bảng hay phân biệt hoa thường.
    return unicodedata.normalize("NFC",text)


def copy_signals(doc,sources,original_hashes):
    """Cùng IDF cho toàn bộ bài đầu vào và các nguồn đọc được của một claim."""
    if not sources:
        return ()
    ordered=sorted(sources,key=lambda s:s.source_id)
    ids=[None]+[s.source_id for s in ordered]
    urls=[{url_key(v) for v in (doc.original_url,doc.source_url) if v}]
    urls.extend({url_key(s.url)} for s in ordered)
    texts=[canonical_text(v) for v in [doc.normalized_text]+[s.content for s in ordered]]
    tokens=[Counter(words(v)) for v in texts]
    df=Counter(term for row in tokens for term in row)
    weights={term:1+math.log((1+len(texts))/(1+count)) for term,count in df.items()}
    vectors=[{t:n*weights[t] for t,n in row.items()} for row in tokens]
    norms=[math.sqrt(math.fsum(x*x for x in row.values())) for row in vectors]
    numbers=[Counter({t:n for t,n in row.items() if t[0].isdigit()}) for row in tokens]
    polarity=[tuple(row[w] for w in ("không","chưa","chẳng","đừng")) for row in tokens]
    signals=[]
    for i,a in enumerate(vectors):
        for j in range(i+1,len(vectors)):
            den=norms[i]*norms[j]
            dot=math.fsum(v*vectors[j].get(k,0.) for k,v in a.items())
            signals.append(CopySignal(left=ids[i],right=ids[j],same_url=bool(urls[i]&urls[j]),
                same_text=digest(texts[j]) in original_hashes if i==0 else texts[i]==texts[j],
                cosine=min(1.,dot/den) if den else 0.,
                different_numbers=numbers[i]!=numbers[j],
                different_negation_terms=polarity[i]!=polarity[j]))
    return tuple(signals)


def windows(content):
    """Hai câu kề nhau trong cùng đoạn, chỉ trả lát cắt nguyên văn, không ghép rời."""
    for m in re.finditer(r"[^\r\n]+",content):
        spans=list(split_sentences(m[0]))
        if not spans:
            continue
        for k in range(max(1,len(spans)-1)):
            i=m.start()+spans[k][0]
            j=m.start()+spans[min(k+1,len(spans)-1)][1]
            if content[i:j].strip():
                yield Span(start=i,end=j)


def rank_windows(query, sources, method):
    """Hai baseline dùng cùng bộ chia và cùng các đoạn từ tài liệu đã có."""
    index={"TFIDF":0,"BM25":1}[method]
    passages=[(s,span,s.content[span.start:span.end]) for s in sources for span in windows(s.content)]
    scores=rankings(query,[text for _,_,text in passages])
    return sorted((pair for pair in zip(passages,scores,strict=True) if pair[1][index]>0),
                  key=lambda pair:(-pair[1][index],pair[0][0].source_id,pair[0][1].start))


def retrieve(doc: NewsDocument, claim: Claim, sources: tuple[SourceDocument,...], config: Snapshot, *,
             provider: SearchProvider | None=None, unread=None, url_chains=None,
             metadata=None, archive_sha256=None):
    if not claim.selected:
        raise ValueError("UNSELECTED_CLAIM")
    if len({s.source_id for s in sources}) != len(sources):
        raise ValueError("DUPLICATE_SOURCE_ID")
    queries, excluded, candidates = [], [], []
    if provider is None:
        if config.execution_mode!="MOCK":
            raise ValueError("PROVIDER_REQUIRED")
        provider=LocalSearch(sources)
    if provider.mode!=config.execution_mode:
        raise ValueError("PROVIDER_MODE")
    by_id={s.source_id:s for s in sources}
    unread=unread or {}
    url_chains=url_chains or {}
    picked={}
    pools=[]
    # Cả hai phương pháp xếp đoạn dùng cùng danh sách nguồn, không tự tìm bù.
    for kind,text in query_texts(claim):
        qid=f"{claim.claim_id}-{kind}"
        query=provider.search(qid,kind,text)
        if (query.query_id,query.kind,query.text)!=(qid,kind,text) or len(query.source_ids)>5:
            raise ValueError("INVALID_QUERY_LINK")
        queries.append(query)
        if query.status!="OK":
            if query.source_ids:raise ValueError("ERROR_WITH_RESULTS")
            excluded.append(f"{qid}:{query.status}")
        pool=[]
        for key in query.source_ids:
            if key in unread:
                excluded.append(f"{key}:{unread[key]}")
            elif key in by_id:
                pool.append(by_id[key])
            else:
                raise ValueError("MISSING_SOURCE")
        pools.append(pool)
    original={url_key(u) for u in (doc.source_url,doc.original_url) if u}
    original_hashes={doc.raw_sha256,digest(canonical_text(doc.normalized_text))}
    if doc.original_text is not None:
        original_hashes.add(digest(canonical_text(doc.original_text)))
    examined={s.source_id:s for pool in pools for s in pool}
    seen_urls,seen_text=set(),set()
    for row in zip_longest(*pools):
        for s in row:
            if s is None or s.source_id in picked:continue
            url=url_key(s.url)
            body_key=digest(canonical_text(s.content))
            if (url in original or any(url_key(u) in original for u in url_chains.get(s.source_id,()))
                    or body_key in original_hashes):
                excluded.append(s.source_id+":SELF")
            elif url in seen_urls or body_key in seen_text:
                excluded.append(s.source_id+":DUPLICATE")
            elif len(picked)<5:
                picked[s.source_id]=s
                seen_urls.add(url)
                seen_text.add(body_key)
            else:
                excluded.append(s.source_id+":DOCUMENT_LIMIT")
    for (s,span,quote),(tf,bm) in rank_windows(claim.normalized_claim,picked.values(),config.ranker):
        if len(candidates)>=5:
            excluded.append(f"{s.source_id}@{span.start}:OUTSIDE_TOP_5")
            continue
        candidates.append(Evidence(claim_id=claim.claim_id,evidence_id=f"{claim.claim_id}-E{len(candidates)+1}",
            source_id=s.source_id,passage_text=quote,passage_span=span,tfidf=tf,bm25=bm,
            evidence_group_id="G"+digest(" ".join(quote.casefold().split()))[:20]))
    ids=dict.fromkeys(key for q in queries for key in q.source_ids)
    if metadata is None:
        if provider.mode!="MOCK" or not ids.keys()<=by_id.keys():
            raise ValueError("SOURCE_TRACE_REQUIRED")
        trace=tuple(SourceTrace(source_id=key,original_url=s.url,final_url=s.url,
            source_domain=url_key(s.url)[1],title=None,published_at=s.published_at,
            retrieved_at=s.retrieved_at,content_status="COMPLETE",body_sha256=s.content_hash)
            for key in ids for s in (by_id[key],))
    else:
        trace=tuple(metadata[key] for key in ids)
    return CandidateEvidenceSet(document_id=doc.document_id,retrieval_method=config.ranker,
                                source_trace=trace,archive_sha256=archive_sha256,
                                summary=summarize_search(queries,trace,candidates),
                                claim_id=claim.claim_id,queries=tuple(queries),
                                candidates=tuple(candidates),excluded=tuple(dict.fromkeys(excluded)),
                                copy_signals=copy_signals(doc,examined.values(),original_hashes))
