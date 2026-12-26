"""H17, CHG-17C, H-29. Một bản trích công khai trong RAM, một lần xác nhận, không tải lại."""
import asyncio
from datetime import UTC, datetime, timedelta
import re
import secrets
from threading import Lock, Timer
from time import monotonic
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from .ban_chup import PageGrant
from .bao_truc_tuyen import client, permitted
from .hop_dong import AnalysisRequest, NewsDocument, Scope, digest
from .nguon_html import fetch_news, recheck_intake, valid_url

SECONDS = 300
_lock = Lock()
_pending = None
_expired = "Xác nhận không khớp hoặc đã hết hạn. Hãy đọc lại phần trích."
_fallback = "Bạn có thể dán đoạn văn được phép dùng để kiểm tra ngoại tuyến."


class PreviewRequired(ValueError):
    def __init__(self, document, token):
        super().__init__("Hãy xem và xác nhận phần trích trước khi kiểm chứng.")
        self.preview = dict(status="NEED_USER_ACTION", input_type="url", url=document.source_url,
                            text=document.normalized_text, excerpt_token=token)


def clean(url):
    """Dùng HTTPS, bỏ dấu trang và tham số theo dõi mà mạng xã hội gắn thêm."""
    parts = urlsplit(url)
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                       if not re.match(r"(?i)(?:utm_|fbclid|gclid|zarsrc|gidzl|ref$|source$)", k)])
    return urlunsplit(("https", parts.netloc, parts.path, query, ""))


def allowed(url):
    """Bài công khai của trang bất kỳ qua HTTPS. Chặn địa chỉ nội bộ, tài khoản kèm URL và trang chủ."""
    try:
        host = valid_url(url)
    except ValueError:
        return False
    parts = urlsplit(url)
    return (parts.scheme == "https" and parts.netloc.lower() == host and "#" not in url
            and "%2f" not in parts.path.lower() and len(parts.path.strip("/")) > 0
            and not re.fullmatch(r"[\d.:\[\]a-f]+", host))


async def _fetch(request):
    async with client() as http:
        if not await permitted(request.content, http):
            raise ValueError("PAGE_PERMISSION_REQUIRED")
    return await fetch_news(request, authorize=allowed, verify=_grant, demo_layout=True)


def _grant(article):
    # CHG-17C và H-29 chỉ áp dụng cho phần đã đọc trong phiên, không cấp quyền lưu hoặc phát lại.
    if not all(allowed(url) for url in (article.original_url, *article.redirect_chain, article.final_url)):
        return None
    return PageGrant(source_id="demo-url", reference="CHG-17C", scope="PARTIAL",
                     final_url=article.final_url, body_sha256=digest(article.text),
                     valid_from=article.retrieved_at, valid_until=article.retrieved_at + timedelta(seconds=SECONDS))


def _forget(token):
    global _pending
    with _lock:
        if _pending and _pending[0] == token:
            _pending = None


def _preview(intake):
    global _pending
    token = secrets.token_hex(32)
    timer = Timer(SECONDS, _forget, args=(token,))
    timer.daemon = True
    with _lock:
        timer.start()
        if _pending:
            _pending[-1].cancel()
        _pending = token, intake, monotonic() + SECONDS, timer
    raise PreviewRequired(intake.document, token)


def _confirm(request, token):
    global _pending
    if type(token) is not str or not re.fullmatch("[0-9a-f]{64}", token):
        raise ValueError(_expired)
    with _lock:
        if not _pending or not secrets.compare_digest(token, _pending[0]):
            raise ValueError(_expired)
        _, intake, deadline, timer = _pending
        _pending = None
        timer.cancel()
    if monotonic() >= deadline or request.content != intake.document.original_url:
        raise ValueError(_expired)
    try:
        doc = recheck_intake(request, intake, _grant)
    except ValueError:
        raise ValueError(_expired) from None
    scope = Scope(extraction_completeness="PARTIAL", assessment_scope="EXTRACTED_CONTENT_ONLY",
                  scope_reason=doc.scope.scope_reason, user_confirmed=True, confirmed_at=datetime.now(UTC),
                  confirmation_ref=digest(token + doc.raw_sha256))
    return doc.model_copy(update={"scope": scope})


def document_from_url(url, online, accept_excerpt=False) -> NewsDocument:
    if online is not True:
        raise ValueError("Hãy bật tra cứu trực tuyến để đọc đường dẫn.")
    try:
        url = clean(url)
    except ValueError:
        url = ""
    if not allowed(url):
        raise ValueError("URL ngoài phạm vi. Hãy dán địa chỉ đầy đủ của một bài báo công khai.")
    request = AnalysisRequest(input_type="url", content=url, request_id="demo", execution_mode="LIVE")
    if accept_excerpt is not False:
        return _confirm(request, accept_excerpt)
    try:
        intake = asyncio.run(_fetch(request))
    except (OSError, ValueError, RuntimeError, httpx.HTTPError) as error:
        if str(error) in {"ACCESS_RESTRICTED", "FETCH_NOT_AUTHORIZED", "PAGE_PERMISSION_REQUIRED"}:
            raise ValueError("Trang bị hạn chế truy cập hoặc ngoài phạm vi cho phép. " + _fallback) from None
        raise ValueError("Không đọc được bài này. " + _fallback) from None
    _preview(intake)
