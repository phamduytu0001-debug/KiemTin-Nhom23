"""H17. Bài tự tạo, kiểm đường vào demo mà không kết nối mạng hay tải mô hình."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from backend.app import kiem_tin, nguon_html as html, url_demo as demo
from backend.app.hop_dong import NewsDocument, Snapshot
from backend.app.van_ban import extract


URL = "https://baochinhphu.vn/tin.htm"
OTHER = "https://www.nso.gov.vn/du-lieu-va-so-lieu-thong-ke/2025/01/tin/"
BODY = '<div class="detail-content clearfix" data-role="content"><p>Việt Nam có  5 trạm.</p></div>'
PAGE = f"""<article class="detail-mcontent">
<div class="detail-breadcrumb"><li>Chuyên mục</li></div>
<h1>Thống kê</h1><h2>Đoạn dẫn.</h2>
<div class="detail-info"><div>Ngày đăng</div></div>
{BODY}<p>Đính chính cuối bài.</p></article>"""


@pytest.fixture(autouse=True)
def robots(monkeypatch):
    """Không gọi mạng. Mặc định mọi trang cho phép đọc."""
    async def permitted(url, http):
        return "cam-doc" not in url

    monkeypatch.setattr(demo, "permitted", permitted)


@pytest.fixture
def site(monkeypatch):
    hits = []

    async def download(url, host, visited, deadline):
        hits.append(url)
        return PAGE.encode()

    monkeypatch.setattr(html, "_download", download)
    yield hits
    if demo._pending:
        demo._forget(demo._pending[0])


def preview(url=URL):
    with pytest.raises(demo.PreviewRequired) as exc:
        demo.document_from_url(url, True, False)
    return exc.value.preview


def test_exact_preview_before_analysis_and_no_refetch(site, monkeypatch):
    monkeypatch.setattr(kiem_tin.wdi, "local_data", lambda: pytest.fail("Đọc WDI trước xác nhận"))
    view = kiem_tin.check(URL, online=True)
    assert set(view) == {"status", "url", "input_type", "text", "excerpt_token"}
    assert view["status"] == "NEED_USER_ACTION" and view["url"] == URL
    assert view["text"] == "Thống kê\nĐoạn dẫn.\nViệt Nam có 5 trạm.\nĐính chính cuối bài."
    with pytest.raises(ValueError, match="NEED_USER_ACTION"):
        extract(demo._pending[1].document, Snapshot())
    token = view["excerpt_token"]
    view["text"] = "Thay đổi ngoài máy chủ."
    doc = demo.document_from_url(URL, True, token)
    assert isinstance(doc, NewsDocument) and doc.input_type == "url"
    assert doc.original_url == doc.source_url == URL and doc.retrieved_at
    assert "có 5 trạm" in doc.normalized_text and "có  5 trạm" in doc.original_text
    assert doc.scope.user_confirmed and doc.scope.confirmed_at >= doc.retrieved_at
    assert doc.scope.confirmation_ref and token not in doc.scope.confirmation_ref
    assert doc.scope.extraction_completeness == "PARTIAL"
    assert doc.scope.assessment_scope == "EXTRACTED_CONTENT_ONLY"
    assert "PARTIAL_EXTRACTION" in doc.warnings and extract(doc, Snapshot()).claims
    with pytest.raises(ValueError, match="hết hạn"):
        demo.document_from_url(URL, True, token)
    assert site == [URL] and demo._pending is None


def test_no_fetch_on_invalid_input_or_early_consent(site):
    for url in (URL.replace("tin", "..%2ftin"), "https://baochinhphu.vn/", "https://127.0.0.1/tin.htm",
                "https://8.8.8.8/tin.htm", "https://localhost/tin.htm", "https://may.internal/tin.htm",
                "https://baochinhphu.vn:8443/tin.htm", "https://abc@baochinhphu.vn/tin.htm"):
        with pytest.raises(ValueError, match="phạm vi"):
            demo.document_from_url(url, True, False)
    for token in (True, 1, 0, "", "x" * 64, "a" * 64, None):
        with pytest.raises(ValueError, match="hết hạn"):
            demo.document_from_url(URL, True, token)
    with pytest.raises(ValueError, match="trực tuyến"):
        demo.document_from_url(URL, False, False)
    assert not site


def test_any_public_article_and_tracking_is_removed(site, monkeypatch):
    """H-29. Báo bất kỳ, tự đổi sang HTTPS và bỏ tham số theo dõi."""
    async def download(url, *_):
        site.append(url)
        return ("<h1>Tin</h1><div class='bai'>" + "<p>Đội cứu hộ làm việc liên tục suốt nhiều giờ trên biển.</p>" +
                "".join(f"<p>Đội số {i} đã đưa thêm nhiều hành khách vào bờ an toàn.</p>" for i in range(5)) + "</div>").encode()

    monkeypatch.setattr(html, "_download", download)
    for raw, final in ((URL.replace("https", "http") + "?utm_source=fb&fbclid=1#x", URL),
                       ("https://bao-khac.vn/a-1.html?id=5&utm_medium=x", "https://bao-khac.vn/a-1.html?id=5")):
        assert preview(raw)["url"] == final and site[-1] == final
    with pytest.raises(ValueError, match="hạn chế"):
        demo.document_from_url("https://bao-khac.vn/cam-doc.html", True)
    assert len(site) == 2


def test_preview_replacement_expiry_and_wrong_address(site, monkeypatch):
    first, second = preview()["excerpt_token"], preview()["excerpt_token"]
    assert first != second
    demo._forget(first)
    with pytest.raises(ValueError, match="hết hạn"):
        demo.document_from_url(URL, True, first)
    with pytest.raises(ValueError, match="khớp"):
        demo.document_from_url(OTHER, True, second)
    third = preview()["excerpt_token"]
    monkeypatch.setattr(demo, "monotonic", lambda: float("inf"))
    with pytest.raises(ValueError, match="hết hạn"):
        demo.document_from_url(URL, True, third)
    assert site == [URL] * 3 and demo._pending is None


def test_concurrent_confirmation_is_single_use(site):
    token = preview()["excerpt_token"]

    def confirm():
        try:
            demo.document_from_url(URL, True, token)
            return True
        except ValueError:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(confirm) for _ in range(2)]
    assert sum(f.result() for f in results) == 1 and site == [URL]


def test_redirect_recheck_and_revocation(monkeypatch):
    hits = []

    async def download(url, *_):
        hits.append(url)
        return OTHER if url == URL else '<article><p>Việt Nam có 5 trạm.</p></article>'.encode()

    monkeypatch.setattr(html, "_download", download)
    view = preview()
    assert view["url"] == OTHER
    original = demo.allowed
    monkeypatch.setattr(demo, "allowed", lambda url: url != OTHER and original(url))
    with pytest.raises(ValueError, match="hết hạn"):
        demo.document_from_url(URL, True, view["excerpt_token"])
    assert hits == [URL, OTHER]
    with pytest.raises(ValueError, match="hạn chế"):
        demo.document_from_url(URL, True)
    assert hits == [URL, OTHER, URL]


@pytest.mark.parametrize("page", [PAGE.replace(BODY, ""), PAGE.replace(BODY, BODY + BODY),
                                  PAGE.replace(BODY, BODY.replace("<p>Việt Nam có  5 trạm.</p>", "")),
                                  PAGE.replace(BODY, "<table></table>"), PAGE + PAGE,
                                  PAGE.replace("có  5", '<b hidden>không</b> có 5'),
                                  PAGE.replace("có  5", "x"*30_000)])
def test_invalid_structure_still_rejected(page):
    with pytest.raises(ValueError):
        html.extract_html(page.encode(), demo_site="baochinhphu.vn")


def test_metadata_rules_are_scoped_and_do_not_override_restrictions(site, monkeypatch):
    for host in (None, "www.nso.gov.vn", "other.invalid"):
        with pytest.raises(ValueError, match="UNSTRUCTURED_ARTICLE"):
            html.extract_html(PAGE.encode(), demo_site=host)
    for marker in ('<input type="password">', '<div class="paywall"></div>', '<div id="captcha"></div>'):
        with pytest.raises(ValueError, match="ACCESS_RESTRICTED"):
            html.extract_html(PAGE.replace("Ngày đăng", marker).encode(), demo_site="baochinhphu.vn")

    async def blocked(*args):
        html._accept_html(403, "text/html")

    monkeypatch.setattr(html, "_download", blocked)
    with pytest.raises(ValueError, match="hạn chế truy cập"):
        demo.document_from_url(URL, True, False)
    assert demo._pending is None
