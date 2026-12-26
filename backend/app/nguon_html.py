"""S01/S03 dùng chung chính sách. Chỉ fetch_public có quyền gọi mạng sau khi kiểm quyền."""
import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from html.parser import HTMLParser
from ipaddress import ip_address
import re
import socket
import ssl
from time import monotonic
from typing import Literal, Protocol, runtime_checkable
from urllib.parse import quote, urlsplit, urljoin, urldefrag
import zlib

import certifi
import h11

from .hop_dong import AnalysisRequest, NewsDocument, Scope, SourceDocument, digest
from .than_bai import read_body
from .van_ban import normalize

LIMIT_BYTES=5_000_000
DEADLINE_SECONDS=15
REDIRECTS=3
REDIRECT_STATUSES={301,302,303,307,308}


@dataclass(frozen=True)
class Response:
    status: int
    peer_ip: str
    retrieved_at: datetime
    chunks: tuple[bytes,...] = ()  # dữ liệu đã giải nén
    mime: str = "text/html"
    location: str | None = None


@dataclass(frozen=True)
class Article:
    original_url: str
    final_url: str
    retrieved_at: datetime
    text: str
    title: str | None
    redirects: int
    redirect_chain: tuple[str,...] = ()  # Đích từng bước, gồm URL cuối nếu có chuyển hướng.
    published: datetime | None = None

    def as_source(self, source_id):
        return SourceDocument(source_id=source_id,url=self.final_url,content=self.text,
                              content_hash=digest(self.text),retrieved_at=self.retrieved_at)


def valid_url(url):
    if (not isinstance(url,str) or not url or len(url)>4096 or "\\" in url or
            any(ch.isspace() or ord(ch)<32 or ord(ch)==127 or 0xd800<=ord(ch)<=0xdfff for ch in url)):
        raise ValueError("INVALID_URL")
    try:
        u=urlsplit(url)
        port=u.port
    except ValueError:
        raise ValueError("INVALID_URL") from None
    if (u.scheme not in ("http","https") or not u.hostname or u.username is not None
            or "%" in u.hostname or port not in (None,443 if u.scheme=="https" else 80)):
        raise ValueError("UNSUPPORTED_TARGET")
    authority=f"[{u.hostname}]" if ":" in u.hostname else u.hostname
    if u.netloc.lower()!=authority+(f":{port}" if port else "") or not u.netloc.isascii():
        raise ValueError("UNSUPPORTED_TARGET")
    name=u.hostname.removesuffix(".")
    try:
        addr=ip_address(name)
    except ValueError:
        labels=name.split(".")
        if (len(labels)<2 or len(name)>253 or labels[-1] in ("internal","localhost","local")
                or not re.fullmatch(r"[a-z][a-z0-9-]*",labels[-1])
                or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",x) for x in labels)):
            raise ValueError("UNSUPPORTED_HOST")
    else:
        public_ip(str(addr))
    return name


def public_ip(value):
    addr=ip_address(value)
    if (not addr.is_global or addr.is_multicast or addr.is_reserved or addr.is_loopback
            or addr.is_link_local or addr.is_unspecified or "%" in str(addr)
            or (addr.version==6 and (addr.ipv4_mapped or addr.sixtofour or addr.teredo))):
        raise ValueError("NON_PUBLIC_ADDRESS")
    return addr


class ArticleParser(HTMLParser):
    """Nhận article hoặc thân bài được đánh dấu rõ, có các đoạn còn nguyên cấu trúc."""
    SKIP={"script","style","template","noscript","nav","aside","footer"}
    BLOCK={"h1","h2","h3","p","li","figcaption","blockquote"}
    VOID={"meta","link","img","br","hr","input","source","area","base","col","embed","param","track","wbr"}

    def __init__(self, *, body_only=False, demo_site=None):
        super().__init__(convert_charrefs=True)
        self.body_only=body_only
        self.government_site=demo_site=="baochinhphu.vn" and not body_only
        self.news_layout=False
        self.body_start=None
        self.lines=[]
        self.size=0
        self.title=None
        self.stack=[]
        self.count=0
        self.parts=[]
        self.skipping=None

    def _metadata(self, tag, attrs):
        """Mẫu Báo Chính phủ H17. Chỉ bỏ khối phụ ở đúng cấp, sau kiểm tra truy cập."""
        classes=(attrs.get("class") or "").split()
        if tag=="article" and "detail-mcontent" in classes:
            self.news_layout=True
        if self.news_layout and tag=="div" and self.stack==["article"]:
            if classes in (["detail-breadcrumb"],["detail-info"]):
                return True
            if "detail-content" in classes and attrs.get("data-role")=="content":
                if self.body_start is not None:
                    raise ValueError("MULTIPLE_ARTICLES")
                self.body_start=len(self.lines)
        return False

    def flush(self):
        s="".join(self.parts).strip()
        self.parts=[]
        if s:
            self.size+=len(s)+int(bool(self.lines))
            if self.size>30_000:
                raise ValueError("TEXT_TOO_LONG")
            self.lines.append(s)
            if "h1" in self.stack and self.title is None:
                self.title=s

    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if ((tag=="input" and (a.get("type") or "").strip().lower()=="password") or
            re.search(r"(?:captcha|pay[-_ ]?wall|(?:login|subscription)[-_ ]required)",
                      str((a.get("id"),a.get("class"))),re.I) or
            ((a.get("itemprop") or "").lower()=="isaccessibleforfree" and
             (a.get("content") or "").strip().lower()=="false")):
            raise ValueError("ACCESS_RESTRICTED")
        if self.skipping:
            if tag==self.skipping[0]:
                self.skipping[1]+=1
            return
        hidden=("hidden" in a or (a.get("aria-hidden") or "").strip().lower()=="true"
                or re.search(r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse)|"
                             r"opacity\s*:\s*0(?:\.0+)?)\s*(?:!\s*important\s*)?(?:;|$)",
                             a.get("style") or "",re.I))
        if hidden and self.stack:
            raise ValueError("UNSUPPORTED_STRUCTURE")
        if tag in self.SKIP or hidden or (self.government_site and self._metadata(tag,a)):
            if tag not in self.VOID:
                self.skipping=[tag,1]
            return
        root=(tag in ("main","section","div") and "articleBody" in (a.get("itemprop") or "").split()
              if self.body_only else tag=="article")
        if root:
            self.count+=1
            if self.count>1:
                raise ValueError("MULTIPLE_ARTICLES")
        if not root and not self.stack:
            return
        if tag=="table":
            raise ValueError("UNSUPPORTED_STRUCTURE")
        if tag in self.BLOCK or tag=="br":
            self.flush()
        if tag not in self.VOID:
            self.stack.append(tag)
            if len(self.stack)>100:
                raise ValueError("UNSUPPORTED_STRUCTURE")

    def handle_data(self,data):
        if self.stack and not self.skipping:
            if not self.BLOCK.intersection(self.stack) and data.strip():
                raise ValueError("UNSTRUCTURED_ARTICLE")
            self.parts.append(data)

    def handle_endtag(self, tag):
        if self.skipping:
            if self.skipping[0]==tag:
                self.skipping[1]-=1
                if self.skipping[1]==0:
                    self.skipping=None
            return
        if not self.stack or tag in self.VOID:
            return
        if tag!=self.stack[-1]:
            raise ValueError("BROKEN_ARTICLE")
        if self.body_start is not None and self.stack==["article","div"] and len(self.lines)<=self.body_start:
            raise ValueError("INCOMPLETE_ARTICLE")
        if tag in self.BLOCK or len(self.stack)==1:
            self.flush()
        self.stack.pop()


def extract_html(raw, *, demo_site=None):
    try:
        html=raw.decode("utf-8-sig",errors="strict")
    except UnicodeDecodeError:
        raise ValueError("UNSUPPORTED_CHARSET") from None
    for fallback in (False,True):
        parser=ArticleParser(body_only=fallback,demo_site=demo_site)
        parser.feed(html)
        parser.close()
        # Không dùng bộ dự phòng để bỏ qua bài hỏng, chặn truy cập hoặc cấu trúc mơ hồ.
        if parser.count or parser.skipping or "articleBody" not in html:
            break
    if (parser.skipping or parser.stack or not parser.count or len(parser.lines)<=int(bool(parser.title))
            or (parser.news_layout and parser.body_start is None)):
        raise ValueError("INCOMPLETE_ARTICLE")
    return "\n".join(parser.lines),parser.title


def _target(url, visited):
    host=valid_url(url)
    current=urldefrag(url).url
    if current in visited:
        raise ValueError("REDIRECT_LOOP")
    visited.append(current)
    return current,host


def _redirect(current, value, visited):
    if (len(visited)>REDIRECTS or not value or len(value)>4096 or
            any(ch.isspace() or ord(ch)<32 or ord(ch)==127 for ch in value)):
        raise ValueError("REDIRECT_LIMIT_OR_INVALID")
    try:
        return urljoin(current,value)
    except ValueError:
        raise ValueError("REDIRECT_LIMIT_OR_INVALID") from None


def _accept_html(status, mime):
    if status in (401,403,407):
        raise ValueError("ACCESS_RESTRICTED")
    if status!=200 or mime.split(";")[0].strip().lower()!="text/html":
        raise ValueError("UNSUPPORTED_RESPONSE")
    for value in mime.split(";")[1:]:
        key,_,charset=value.partition("=")
        if key.strip().lower()=="charset" and charset.strip().strip('"').lower() not in ("utf-8","utf8"):
            raise ValueError("UNSUPPORTED_CHARSET")


def _article(original, visited, retrieved_at, raw, *, demo_layout=False):
    if retrieved_at.tzinfo is None:
        raise ValueError("MISSING_ZONE")
    host=urlsplit(visited[-1]).hostname
    published=None
    if not demo_layout:
        text,title=extract_html(raw)
    else:
        # H-29. Đọc được nhiều bố cục báo. Trang quá ngắn thì dùng bộ đọc chặt từ H17.
        # Người dùng vẫn phải xem lại phần trích trước khi kiểm chứng.
        try:
            body=read_body(raw.decode("utf-8-sig",errors="strict"))
            text,title,published=body.text,body.title,body.published
        except ValueError as error:
            if str(error)=="ACCESS_RESTRICTED":
                raise
            text,title=extract_html(raw,demo_site=host)
    return Article(original,visited[-1],retrieved_at,text,title,len(visited)-1,tuple(visited[1:]),published)


def read_archive(original, addresses, responses, *, clock=monotonic):
    """Tra theo (URL, IP) trong kho mô phỏng, tuyệt đối không gọi mạng khi thiếu dữ liệu."""
    deadline=clock()+DEADLINE_SECONDS
    def check_time():
        if clock()>=deadline:
            raise TimeoutError("FETCH_TIMEOUT")
    current=original
    visited=[]
    while True:
        check_time()
        current,host=_target(current,visited)
        try:
            ip=ip_address(host)
        except ValueError:
            ips=[public_ip(a) for a in addresses.get(host,())]
            if not ips:
                raise ValueError("NO_ADDRESS")
            ip=ips[0]
        response=responses.get((current,str(ip)))
        if not response or ip!=public_ip(response.peer_ip):
            raise ValueError("UNVERIFIED_DESTINATION")
        if response.status in REDIRECT_STATUSES:
            current=_redirect(current,response.location,visited)
            continue
        _accept_html(response.status,response.mime)
        raw=bytearray()
        for chunk in response.chunks:
            check_time()
            if len(raw)+len(chunk)>LIMIT_BYTES:
                raise ValueError("RESPONSE_TOO_LARGE")
            raw.extend(chunk)
        article=_article(original,visited,response.retrieved_at,raw)
        check_time()
        return article


async def _resolve(host, port):
    try:
        literal=ip_address(host)
    except ValueError:
        pass
    else:
        return public_ip(literal)
    answers=await asyncio.get_running_loop().getaddrinfo(
        host,port,type=socket.SOCK_STREAM,proto=socket.IPPROTO_TCP)
    addresses=[public_ip(answer[4][0]) for answer in answers]
    if not addresses:
        raise ValueError("NO_ADDRESS")
    return addresses[0]  # kiểm cả tập, ghim đúng một IP, không thử đích khác


def _header(headers, name, default=""):
    values=[v for k,v in headers if k==name]
    if len(values)>1:
        raise ValueError("INVALID_RESPONSE")
    return values[0].decode("ascii").strip() if values else default


async def _receive(reader, conn, current, visited, deadline):
    """h11 bỏ khung HTTP. zlib chỉ được sinh tối đa số byte còn lại cộng một."""
    loop=asyncio.get_running_loop()
    raw=bytearray()
    decoder=None
    # Chặn cả luồng nén chứa nhiều khối rỗng hoặc phần khung HTTP quá lớn.
    wire_limit=LIMIT_BYTES+65_536
    while True:
        if loop.time()>=deadline:
            raise TimeoutError("FETCH_TIMEOUT")
        event=conn.next_event()
        if event is h11.NEED_DATA:
            block=await reader.read(min(16_384,wire_limit+1))
            wire_limit-=len(block)
            if wire_limit<0:
                raise ValueError("RESPONSE_TOO_LARGE")
            conn.receive_data(block)
        elif isinstance(event,h11.Response):
            headers=event.headers
            if event.status_code in REDIRECT_STATUSES:
                return _redirect(current,_header(headers,b"location"),visited)
            _accept_html(event.status_code,_header(headers,b"content-type"))
            length=_header(headers,b"content-length")
            if _header(headers,b"transfer-encoding") and length:
                raise ValueError("INVALID_RESPONSE")
            encoding=_header(headers,b"content-encoding","identity").lower()
            if encoding in ("gzip","deflate"):
                decoder=zlib.decompressobj(zlib.MAX_WBITS+(16 if encoding=="gzip" else 0))
            elif encoding!="identity":
                raise ValueError("UNSUPPORTED_ENCODING")
            elif length and int(length)>LIMIT_BYTES:
                raise ValueError("RESPONSE_TOO_LARGE")
        elif isinstance(event,h11.Data):
            remaining=LIMIT_BYTES-len(raw)
            data=decoder.decompress(event.data,remaining+1) if decoder else event.data
            if len(data)>remaining:
                raise ValueError("RESPONSE_TOO_LARGE")
            if decoder and (decoder.unconsumed_tail or decoder.unused_data):
                raise ValueError("INVALID_ENCODING")
            raw.extend(data)
        elif isinstance(event,h11.EndOfMessage):
            if decoder and not decoder.eof:
                raise ValueError("INVALID_ENCODING")
            return raw
        else:
            raise ValueError("INVALID_RESPONSE")


@lru_cache(maxsize=1)
def _trust():
    """Kho chứng thực của Windows cộng bộ của Mozilla. Vẫn kiểm chứng thư và tên miền như mặc định (H-38)."""
    context=ssl.create_default_context()
    context.load_verify_locations(certifi.where())
    return context


async def _download(current, host, visited, deadline):
    url=urlsplit(current)
    tls=url.scheme=="https"
    port=443 if tls else 80
    ip=await _resolve(host,port)
    if asyncio.get_running_loop().time()>=deadline:
        raise TimeoutError
    # TLS xác thực tên miền gốc. TCP chỉ kết nối đến IP đã kiểm tra.
    reader,writer=await asyncio.open_connection(
        str(ip),port,flags=socket.AI_NUMERICHOST,ssl=_trust() if tls else False,server_hostname=host if tls else None)
    try:
        if asyncio.get_running_loop().time()>=deadline:
            raise TimeoutError
        peer=writer.get_extra_info("peername")
        if not peer or public_ip(peer[0])!=ip:
            raise ValueError("UNVERIFIED_DESTINATION")
        path=quote(url.path or "/",safe="/%:@!$&'()*+,;=-._~")
        if url.query:
            path+="?"+quote(url.query,safe="/?%:@!$&'()*+,;=-._~")
        authority=f"[{host}]" if ":" in host else host
        conn=h11.Connection(h11.CLIENT)
        req=h11.Request(method="GET",target=path,headers=[
            ("Host",authority),("User-Agent","KiemTin/1.0 (student fact-check demo)"),("Accept","text/html"),
            ("Accept-Encoding","gzip, deflate"),("Connection","close")])
        writer.write(conn.send(req)+conn.send(h11.EndOfMessage()))
        await writer.drain()
        return await _receive(reader,conn,current,visited,deadline)
    finally:
        writer.close()


async def fetch_public(original: str, *, authorize: Callable[[str],bool], demo_layout=False) -> Article:
    """Kiểm quyền cục bộ trước từng lần phân giải DNS. Không lưu cookie hoặc tự thử lại."""
    loop=asyncio.get_running_loop()
    deadline=loop.time()+DEADLINE_SECONDS
    visited=[]
    current=original
    try:
        async with asyncio.timeout_at(deadline):
            while True:
                current,host=_target(current,visited)
                if authorize(current) is not True:
                    raise ValueError("FETCH_NOT_AUTHORIZED")
                if loop.time()>=deadline:
                    raise TimeoutError
                result=await _download(current,host,visited,deadline)
                if isinstance(result,str):
                    current=result
                    continue
                article=_article(original,visited,datetime.now(timezone.utc),result,demo_layout=demo_layout)
                if loop.time()>=deadline:
                    raise TimeoutError
                return article
    except TimeoutError:
        raise TimeoutError("FETCH_TIMEOUT") from None
    except OSError:
        raise ValueError("FETCH_NETWORK_ERROR") from None
    except (h11.ProtocolError,UnicodeError):
        raise ValueError("INVALID_RESPONSE") from None
    except zlib.error:
        raise ValueError("INVALID_ENCODING") from None


@runtime_checkable
class ArticleGrant(Protocol):
    """Quyền riêng do backend đối chiếu, tương thích với PageGrant của kho S03."""
    reference: str
    final_url: str
    body_sha256: str
    scope: Literal["COMPLETE","PARTIAL"]
    valid_from: datetime
    valid_until: datetime


@dataclass(frozen=True)
class URLIntake:
    document: NewsDocument
    redirect_chain: tuple[str,...]
    permission_ref: str

    @property
    def status(self):
        scope=self.document.scope
        if scope.extraction_completeness=="PARTIAL" and not scope.user_confirmed:
            return "NEED_USER_ACTION"
        return "READY_WITH_WARNING" if self.document.warnings else "READY"


def _now():
    return datetime.now(timezone.utc)


def _news(request, article, verify, verified_full_sha256, clock):
    if request.input_type!="url" or request.content!=article.original_url:
        raise ValueError("ARTICLE_REQUEST_MISMATCH")
    chain=article.redirect_chain
    if not isinstance(chain,tuple) or len(chain)!=article.redirects or len(chain)>REDIRECTS:
        raise ValueError("INVALID_REDIRECT_CHAIN")
    visited=[]
    _target(article.original_url,visited)
    for url in chain:
        current,_=_target(url,visited)
        if current!=url:
            raise ValueError("INVALID_REDIRECT_CHAIN")
    if visited[-1]!=article.final_url:
        raise ValueError("INVALID_REDIRECT_CHAIN")
    if len(article.text)>30_000:
        raise ValueError("TEXT_TOO_LONG")
    if not isinstance(article.retrieved_at,datetime) or article.retrieved_at.utcoffset() is None:
        raise ValueError("MISSING_ZONE")
    if article.title is not None and article.title not in article.text.splitlines():
        raise ValueError("TITLE_MISMATCH")
    rights=verify(article)
    if (not isinstance(rights,ArticleGrant) or not isinstance(rights.reference,str)
            or not rights.reference.strip() or rights.scope not in ("COMPLETE","PARTIAL")):
        raise ValueError("PAGE_PERMISSION_REQUIRED")
    raw_sha256=digest(article.text)
    if rights.final_url!=article.final_url or rights.body_sha256!=raw_sha256:
        raise ValueError("PAGE_PERMISSION_MISMATCH")
    now=clock()
    if (any(not isinstance(t,datetime) or t.utcoffset() is None
            for t in (now,rights.valid_from,rights.valid_until))
            or not rights.valid_from<=article.retrieved_at<=now<rights.valid_until):
        raise ValueError("PAGE_PERMISSION_EXPIRED")
    # Dấu duyệt toàn văn phải độc lập với quyền sử dụng và HTTP 200.
    if verified_full_sha256 is None:
        scope=Scope(extraction_completeness="PARTIAL",assessment_scope="EXTRACTED_CONTENT_ONLY",
                    scope_reason="Chỉ xác nhận phần văn bản đã trích, chưa xác minh đủ toàn bài.")
    elif rights.scope=="COMPLETE" and verified_full_sha256==raw_sha256:
        scope=Scope(extraction_completeness="FULL",assessment_scope="FULL_INPUT",
                    scope_reason="Bản trích khớp toàn văn đã duyệt.")
    else:
        raise ValueError("FULL_TEXT_NOT_VERIFIED")
    doc=normalize(article.text,kind="url",url=article.final_url,scope=scope,
                  original_url=article.original_url,retrieved_at=article.retrieved_at,title=article.title)
    doc=doc.model_copy(update={"warnings":(*doc.warnings,"AUTHOR_UNKNOWN","PUBLICATION_DATE_UNKNOWN")})
    return URLIntake(doc,chain,rights.reference)


def adapt_article(request: AnalysisRequest, article: Article, *,
                  verify: Callable[[Article],ArticleGrant | None],
                  verified_full_sha256: str | None=None, clock=_now) -> URLIntake:
    """S01 từ bản trích đã lưu. Backend cung cấp quyền, không nhận quyền từ bản trích."""
    if request.execution_mode not in ("MOCK","REPLAY"):
        raise ValueError("MODE_UNAVAILABLE")
    return _news(request,article,verify,verified_full_sha256,clock)


def recheck_intake(request, intake, verify):
    """Kiểm lại bản lưu của máy chủ và quyền hiện hành, không truy cập mạng."""
    if (not isinstance(intake, URLIntake) or verify is None or request.execution_mode != "LIVE"
            or intake.status != "NEED_USER_ACTION"):
        raise ValueError("SAVED_INTAKE_REQUIRED")
    doc = intake.document
    article = Article(doc.original_url, doc.source_url, doc.retrieved_at, doc.original_text,
                      doc.title, len(intake.redirect_chain), intake.redirect_chain)
    checked = _news(request, article, verify, None, _now)
    if checked != intake:
        raise ValueError("SCOPE_DRIFT")
    return checked.document


async def fetch_news(request: AnalysisRequest, *, authorize: Callable[[str],bool],
                     verify: Callable[[Article],ArticleGrant | None],
                     verified_full_sha256: str | None=None, demo_layout=False) -> URLIntake:
    """Chỉ gọi tường minh từ backend. Quyền tải từng URL khác với quyền dùng bản trích."""
    if request.input_type!="url" or request.execution_mode!="LIVE":
        raise ValueError("MODE_UNAVAILABLE")
    if demo_layout:
        article=await fetch_public(request.content,authorize=authorize,demo_layout=True)
    else:
        article=await fetch_public(request.content,authorize=authorize)
    return _news(request,article,verify,verified_full_sha256,_now)
