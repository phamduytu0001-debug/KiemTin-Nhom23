"""Kiểm giao thức bằng mạng giả trong RAM. Không phải lần chạy Live."""
import asyncio
from datetime import timedelta
import json

import httpx
import pytest

from backend.app import tim_truc_tuyen as live
from backend.app.ban_chup import PageGrant, input_hash
from backend.app.dieu_phoi import run_archive
from backend.app.doi_soat_nguon import RegistryEntry
from backend.app.hop_dong import AnalysisRequest, Snapshot, digest
from backend.app.kho import Database
from backend.app.nguon_html import Article
from backend.app.truy_hoi import query_texts
from backend.app.van_ban import read_text, extract

HTTP_CLIENT = httpx.AsyncClient


@pytest.fixture
def scenario(tmp_path, monkeypatch):
    doc = read_text(AnalysisRequest(input_type="text", request_id="a", execution_mode="LIVE",
        content="Năm 2025, Công ty An Bình đạt doanh thu 500 tỷ đồng."))
    claim, = extract(doc, Snapshot()).claims
    permit = live.FreePermit(reference="free", account_review="quota", reconciliation_ref="audit",
        key_sha256=digest("fixture"),
        input_sha256=input_hash(doc), valid_from=live.now()-timedelta(minutes=1),
        valid_until=live.now()+timedelta(minutes=1), payg=False, credits=2,
        approved_queries=tuple(digest(q) for _, q in query_texts(claim)), free_remaining=2, unreconciled=0)
    calls, reads = [], []
    store = Database(tmp_path/"usage.sqlite")

    def handler(request):
        assert request.method == "POST" and str(request.url) == "https://api.tavily.com/search"
        data = json.loads(request.content)
        assert data["search_depth"] == "basic" and data["max_results"] == 5
        assert not any(data[f] for f in ("auto_parameters", "include_answer", "include_raw_content"))
        assert store_count(store, "PENDING") == 1
        calls.append(data)
        results = [dict(url=f"https://news.invalid.vn/{len(calls)}/{n}", content="snippet")
                   for n in range(5)]
        body = json.dumps(dict(usage=dict(credits=1), request_id=str(len(calls)),
                               query=data["query"], results=results)).encode()
        return httpx.Response(200, stream=httpx.ByteStream(body))

    async def fetch(url, *, authorize):
        assert authorize(url)
        reads.append(url)
        return Article(url, url, live.now(), doc.normalized_text.replace("500", "350"), None, 0)

    def review(sid, article):
        return live.Review(verified_full_sha256=digest(article.text),
            grant=PageGrant(source_id=sid, reference="review", final_url=article.final_url,
            body_sha256=digest(article.text), scope="COMPLETE",
            valid_from=permit.valid_from, valid_until=permit.valid_until),
            entry=RegistryEntry(source_id=sid, entity="An Bình", publisher="Nhà xuất bản giả lập",
                                review_ref="fixture", kind="AUDITED_STATEMENT"))

    client = httpx.AsyncClient
    monkeypatch.setattr(live.httpx, "AsyncClient",
                        lambda **kw: client(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(live, "fetch_public", fetch)
    return dict(doc=doc, store=store, analysis_id="A", permit=permit, key="fixture",
                authorize=lambda url: True, review=review), calls, reads


def store_count(store, state):
    with store.connect(False) as db:
        return db.execute("SELECT count(*) FROM free_search WHERE state=?", (state,)).fetchone()[0]


def test_mock_http_collect_and_integrate(scenario):
    inputs, calls, reads = scenario
    archive = asyncio.run(live.collect(**inputs))
    assert len(calls) == 2 and len(reads) == 5 and len(archive.sources) == 5
    assert len(archive.data.pages) == 10 and "snippet" not in archive.data.model_dump_json()
    assert store_count(inputs["store"], "CONSUMED") == 2
    report, (trace,) = run_archive("A", archive, inputs["doc"])
    assert report.document_score is None and report.coverage.verified == 0
    assert trace.candidates.summary.queries_executed == 2
    assert trace.candidates.summary.documents_retrieved == 5
    assert trace.verifications and trace.verifications[0].status == "FAILED"
    with pytest.raises(ValueError, match="SEARCH_REUSE"):
        asyncio.run(live.collect(**inputs))
    assert len(calls) == 2


@pytest.mark.parametrize("changes", [
    dict(payg=True), dict(unreconciled=1), dict(free_remaining=1), dict(key_sha256="1"*64),
    dict(approved_queries=(digest("other"),)), dict(input_sha256=digest("other")),
    dict(valid_until=live.now()-timedelta(seconds=1)),
])
def test_stop_before_any_transmission(scenario, changes):
    inputs, calls, reads = scenario
    inputs["permit"] = inputs["permit"].model_copy(update=changes)
    with pytest.raises(ValueError):
        asyncio.run(live.collect(**inputs))
    assert not calls and not reads


def test_timeout_persists_after_restart(scenario, monkeypatch):
    inputs, _, reads = scenario

    async def timeout(*args):
        raise TimeoutError

    monkeypatch.setattr(live, "_search", timeout)
    archive = asyncio.run(live.collect(**inputs))
    assert not reads
    assert [(q.status, q.attempt) for q in archive.data.searches] == [("TIMEOUT", 1), ("LIMIT", 0)]
    result, (trace,) = run_archive("A", archive, inputs["doc"])
    assert trace.candidates.summary.queries_executed == 1
    assert trace.error_code == "S03_TIMEOUT" and result.document_score is None
    inputs["store"] = Database(inputs["store"].path)
    assert store_count(inputs["store"], "PENDING") == 1
    with pytest.raises(ValueError, match="UNRECONCILED"):
        asyncio.run(live.collect(**inputs))
    args = (inputs["store"], "free", "C0001-DIRECT")
    with pytest.raises(ValueError, match="EVIDENCE"):
        live.reconcile(*args, used=False, proof_ref=" ")
    live.reconcile(*args, used=False, proof_ref="receipt")
    assert store_count(inputs["store"], "RELEASED") == 1
    with pytest.raises(ValueError, match="RESERVATION"):
        live.reconcile(*args, used=True, proof_ref="repeat")


@pytest.mark.parametrize("when", ["before", "after", "wrong_hash"])
def test_denied_and_limited(scenario, when):
    inputs, calls, reads = scenario
    inputs["permit"] = inputs["permit"].model_copy(update=dict(credits=1))
    if when == "before":
        inputs["authorize"] = lambda url: False
    elif when == "after":
        inputs["review"] = lambda sid, article: None
    else:
        review = inputs["review"]
        def wrong(sid, article):
            r = review(sid, article)
            return live.Review(grant=r.grant.model_copy(update=dict(body_sha256="f"*64)))
        inputs["review"] = wrong
    source = asyncio.run(live.collect(**inputs))
    assert len(calls) == 1 and len(reads) == (0 if when == "before" else 5)
    assert not source.sources and source.data.searches[-1].attempt == 0
    assert all(p.status == "ACCESS_DENIED" and p.body is None for p in source.data.pages)
    result, (trace,) = run_archive("A", source, inputs["doc"])
    assert trace.error_code and not trace.verifications and result.document_score is None


def test_bad_hit_and_reused_request_id(scenario, monkeypatch):
    inputs, calls, _ = scenario
    client = HTTP_CLIENT
    def handler(request):
        calls.append(1)
        query = json.loads(request.content)["query"]
        raw = json.dumps(dict(query=query, results=[dict(url="https://news.invalid.vn/a"),
                         dict(url="https://example.org/"), dict(url="garbage")],
                         usage=dict(credits=1), request_id="repeated")).encode()
        return httpx.Response(200, stream=httpx.ByteStream(raw))
    monkeypatch.setattr(live.httpx, "AsyncClient",
                        lambda **kw: client(transport=httpx.MockTransport(handler), **kw))
    source = asyncio.run(live.collect(**inputs))
    assert len(source.sources) == 1 and [s.status for s in source.data.searches] == ["OK","ERROR"]
    assert store_count(inputs["store"], "PENDING") == 1
    with inputs["store"].connect(False) as db:
        assert db.execute("SELECT sum(rejected_hits) FROM free_search").fetchone()[0] == 2


def test_hard_denial_or_missing_full_review(scenario, monkeypatch):
    inputs, _, _ = scenario
    original = live.fetch_public
    async def fetch(url, *, authorize):
        if url.endswith("/0"):
            raise ValueError("ACCESS_RESTRICTED")
        return await original(url, authorize=authorize)
    monkeypatch.setattr(live, "fetch_public", fetch)
    check = inputs["review"]
    inputs["review"] = lambda sid, article: live.Review(grant=check(sid, article).grant)
    archive = asyncio.run(live.collect(**inputs))
    assert not archive.sources and list(archive.unread.values()).count("ACCESS_DENIED") == 5


def test_online_backend_keeps_absent_model_explicit(scenario):
    from backend.app.dieu_phoi import run_online
    inputs, calls, _ = scenario
    doc = inputs.pop("doc")
    request = AnalysisRequest(input_type="text", request_id="a", execution_mode="LIVE",
                              content=doc.normalized_text)
    with pytest.raises(ValueError, match="MODEL_UNAVAILABLE"):
        asyncio.run(run_online(request=request.model_copy(update=dict(model_id="M01")), **inputs))
    assert not calls
    source, result, traces = asyncio.run(run_online(request=request, **inputs))
    assert result.config.model_id == "unavailable" and result.document_score is None
    assert traces[0].candidates.archive_sha256 == digest(source.data.model_dump_json())
    assert len(calls) == 2


def test_collect_stops_before_sending_unconfirmed_excerpt(scenario):
    inputs, calls, reads = scenario
    doc = read_text(AnalysisRequest(input_type="text", request_id="p", execution_mode="LIVE",
                    content=inputs["doc"].normalized_text, excerpt=True))
    inputs.update(doc=doc, permit=inputs["permit"].model_copy(update={"input_sha256":input_hash(doc)}))
    with pytest.raises(ValueError, match="NEED_USER_ACTION"):
        asyncio.run(live.collect(**inputs))
    assert not calls and not reads


def _confirmed(doc):
    scope = doc.scope.model_copy(update=dict(user_confirmed=True, confirmed_at=live.now(),
                                              confirmation_ref="event-1"))
    return doc.model_copy(update=dict(scope=scope))


@pytest.mark.parametrize("case", ["ok","no_receipt","other_job","other_ref","future","text","scope","full"])
def test_resume_text_bound_to_event_and_job(scenario, case):
    from backend.app.dieu_phoi import run_online
    inputs, calls, reads = scenario
    req = AnalysisRequest(input_type="text", request_id="p", execution_mode="LIVE",
                          content=inputs.pop("doc").normalized_text, excerpt=True)
    pending = asyncio.run(run_online(request=req, **inputs))
    assert not pending.scope.user_confirmed and not calls
    doc = _confirmed(pending)
    pin = live.confirmation_hash("A", doc)
    inputs["permit"] = inputs["permit"].model_copy(update=dict(input_sha256=input_hash(doc),
        confirmation_sha256=None if case=="no_receipt" else pin))
    if case=="other_job":
        inputs["analysis_id"]="B"
    elif case=="other_ref":
        doc=doc.model_copy(update={"scope":doc.scope.model_copy(update={"confirmation_ref":"different"})})
    elif case=="future":
        doc=doc.model_copy(update={"scope":doc.scope.model_copy(update={"confirmed_at":live.now()+timedelta(days=1)})})
    elif case=="text":
        req=req.model_copy(update={"content":req.content.replace("500","300")})
    elif case=="scope":
        doc=doc.model_copy(update={"scope":doc.scope.model_copy(update={"scope_reason":"other"})})
    elif case=="full":
        req=req.model_copy(update={"excerpt":False})
    if case=="ok":
        _, result, _ = asyncio.run(run_online(request=req, confirmed=doc, **inputs))
        assert result.scope == doc.scope and result.document_score is None
        assert "PARTIAL_EXTRACTION" in result.unavailable_reasons and len(calls)==2
    else:
        with pytest.raises(ValueError, match="CONFIRMATION|SCOPE_DRIFT"):
            asyncio.run(run_online(request=req, confirmed=doc, **inputs))
        assert not calls and not reads


@pytest.mark.parametrize("case", ["ok","missing","expired","reference","input_url"])
def test_resume_url_no_refetch_and_recheck_rights(scenario, monkeypatch, case):
    from backend.app import nguon_html
    from backend.app.dieu_phoi import run_online
    inputs, calls, reads = scenario
    text=inputs.pop("doc").normalized_text
    url="https://article.invalid.vn/tin"
    req=AnalysisRequest(input_type="url",request_id="p",execution_mode="LIVE",content=url)
    fetched, saved = [], {}
    async def get_page(original, *, authorize):
        fetched.append(original)
        return Article(original,original+"/2",live.now(),text,None,1,(original+"/2",))
    monkeypatch.setattr(nguon_html,"fetch_public",get_page)
    permit=inputs["permit"]
    rights=PageGrant(source_id="article",reference="page",final_url=url+"/2",
                     body_sha256=digest(text),scope="PARTIAL",valid_from=permit.valid_from,
                     valid_until=permit.valid_until)
    inputs["verify_input"]=lambda article:rights
    pending=asyncio.run(run_online(request=req, save_intake=saved.__setitem__, **inputs))
    assert saved["A"].document==pending and fetched==[url] and not calls
    doc=_confirmed(pending)
    inputs.update(confirmed=doc,saved_intake=saved["A"],
                  permit=permit.model_copy(update=dict(input_sha256=input_hash(doc),
                      confirmation_sha256=live.confirmation_hash("A",doc))))
    if case=="missing":
        inputs["saved_intake"]=None
    elif case=="expired":
        rights=rights.model_copy(update=dict(valid_until=live.now()))
    elif case=="reference":
        rights=rights.model_copy(update=dict(reference="another"))
    elif case=="input_url":
        req=req.model_copy(update=dict(content=url+"X"))
    if case=="ok":
        _,report,_=asyncio.run(run_online(request=req, **inputs))
        assert report.scope==doc.scope and report.document_score is None and len(calls)==2
    else:
        with pytest.raises(ValueError, match="SAVED_INTAKE|PAGE_PERMISSION|SCOPE_DRIFT|ARTICLE_REQUEST"):
            asyncio.run(run_online(request=req, **inputs))
        assert not calls and not reads
    assert fetched==[url]
