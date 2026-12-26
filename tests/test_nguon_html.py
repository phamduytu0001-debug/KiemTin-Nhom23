"""Phản hồi trong bộ nhớ, không dùng Web hay truy cập máy đích."""
import asyncio
from dataclasses import replace
from datetime import timedelta
import gzip
import socket
import ssl
import zlib

import pytest

from backend.app import mo_phong, nguon_html as html
from backend.app.ban_chup import PageGrant
from backend.app.hop_dong import AnalysisRequest, NewsDocument, Snapshot, digest
from backend.app.van_ban import extract

IP="93.184.216.34"
START="https://mau.example/news"
DNS={"mau.example":[IP]}
PAGE="""<html><nav>Menu</nav><article><h1>Chỉ tiêu năm 2026</h1>
<p>Nếu <b>đủ vốn</b>, dự kiến tăng 7,5% &amp; mở rộng.</p>
<script>không thực thi</script><aside>quảng cáo</aside>
<p>Đính chính ngày 12/12/2026, chưa đạt kế hoạch.</p></article></html>"""
BODY=PAGE.encode()
RESP=html.Response(200,IP,mo_phong.WHEN,(BODY[:51],BODY[51:]))


def read(response=RESP,**kwargs):
    return html.read_archive(START,DNS,{(START,IP):response},**kwargs)


def test_original_text_and_provenance():
    r=html.Response(302,IP,mo_phong.WHEN,location="/final")
    page=html.read_archive(START,DNS,{(START,IP):r,("https://mau.example/final",IP):RESP})
    assert page.original_url==START and page.final_url.endswith("/final") and page.redirects==1
    assert page.redirect_chain==(page.final_url,)
    assert page.title=="Chỉ tiêu năm 2026" and len(page.text.splitlines())==3
    assert "Nếu đủ vốn, dự kiến tăng 7,5% & mở rộng." in page.text
    assert "chưa đạt" in page.text and "quảng cáo" not in page.text and "thực thi" not in page.text
    assert page.as_source("s").content==page.text
    for typ,content in (("text"," Công ty A có   5 trạm.\r\nDự kiến tăng."),("url",mo_phong.FULL)):
        doc=mo_phong.intake(AnalysisRequest(input_type=typ,request_id="x",content=content),Snapshot())
        if typ=="text":
            assert doc.original_text==content and doc.original_url is doc.retrieved_at is None
        else:
            assert doc.original_text==mo_phong.ARTICLE and doc.retrieved_at==mo_phong.WHEN
            assert doc.original_url==doc.source_url==mo_phong.FULL
        with pytest.raises(ValueError):
            NewsDocument(**{**doc.model_dump(),"original_text":"khác"})


@pytest.mark.parametrize("target",["file:///abc","http://127.0.0.1","https://[::1]",
    "https://[::ffff:127.0.0.1]","https://[fe80::1]","http://10.0.0.1","http://169.254.1.1",
    "https://user@mau.example","https://mau.example:9090","https://abc.local","http://127.1",
    "https://localhost", "https://mau.example\\abc"])
def test_revalidate_each_redirect(target):
    with pytest.raises(ValueError):
        html.valid_url(target)
    with pytest.raises(ValueError):
        read(replace(RESP,status=301,location=target))


def test_no_address_fallback():
    for answers in ([],[IP,"192.168.1.2"],["::1",IP]):
        with pytest.raises(ValueError):
            html.read_archive(START,{"mau.example":answers},{(START,IP):RESP})
    with pytest.raises(ValueError,match="UNVERIFIED"):
        read(replace(RESP,peer_ip="93.184.216.35"))
    with pytest.raises(ValueError,match="LOOP"):
        read(replace(RESP,status=302,location=START))
    responses={(START+("x"*i),IP):replace(RESP,status=302,location=START+"x"*(i+1)) for i in range(4)}
    with pytest.raises(ValueError,match="LIMIT"):
        html.read_archive(START,DNS,responses)


def test_hard_limits_and_deadline(monkeypatch):
    with pytest.raises(TimeoutError):
        read(clock=iter([0,0,8,15]).__next__)
    monkeypatch.setattr(html,"LIMIT_BYTES",len(BODY))
    assert read().text
    with pytest.raises(ValueError,match="TOO_LARGE"):
        read(replace(RESP,chunks=(*RESP.chunks,b"x")))
    with pytest.raises(ValueError):
        read(replace(RESP,mime="application/json"))
    with pytest.raises(ValueError):
        read(replace(RESP,status=403))


@pytest.mark.parametrize("page",["<main>Trang chủ</main>","<article><p>Đầu bài", "<article></article>",
        "<article><p>Bài</p><div class='paywall'>Đăng nhập</div></article>",
        "<article><p>Đoạn</p><table></table></article>",PAGE+PAGE,
        "<article><p>Đầu</p>Đính chính ngoài khối</article>"])
def test_no_silent_acceptance(page):
    with pytest.raises(ValueError):
        read(replace(RESP,chunks=(page.encode(),)))


def test_article_body_fallback_only_when_primary_is_absent():
    body='<div itemprop="articleBody"><p>Không đạt mục tiêu.</p><p>Đính chính ngày 12/12.</p></div>'
    assert html.extract_html(("<main>"+body+"</main>").encode())==(
        "Không đạt mục tiêu.\nĐính chính ngày 12/12.",None)
    primary="<article><h1>Tiêu đề</h1>"+body+"</article>"
    assert html.extract_html(primary.encode())[0].startswith("Tiêu đề\nKhông đạt")
    for invalid in (body+body,"<article></article>"+body,"<div hidden>"+body+"</div>",
                    "<section itemprop='articleBody'>Không có cấu trúc.</section>"):
        with pytest.raises(ValueError):
            html.extract_html(invalid.encode())


@pytest.mark.parametrize("marker",["<aside><div class='pay-wall'></div></aside>",
    "<meta itemprop='isAccessibleForFree' content='false'>","<div class='subscription_required'></div>"])
def test_fallback_does_not_override_access_restrictions(marker):
    with pytest.raises(ValueError,match="ACCESS_RESTRICTED"):
        html.extract_html((marker+"<main itemprop='articleBody'><p>Một phần.</p></main>").encode())


@pytest.mark.parametrize("attribute",["style='display: none !important'","style='color:red;opacity:0.0'",
                                       "aria-hidden='TRUE'","style='visibility:hidden;'"])
def test_ambiguous_visibility_does_not_reverse_meaning(attribute):
    body=f"<article><p>Công ty <span {attribute}>chưa</span> đạt mục tiêu.</p></article>"
    with pytest.raises(ValueError,match="UNSUPPORTED_STRUCTURE"):
        html.extract_html(body.encode())


def reply(body=BODY, headers=b""):
    return (b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"+headers+
            b"Content-Length: "+str(len(body)).encode()+b"\r\n\r\n"+body)


def redirect(location):
    return b"HTTP/1.1 302 Found\r\nLocation: "+location.encode()+b"\r\n\r\n"


class Writer:
    def __init__(self,peer):
        self.peer=peer
        self.sent=bytearray()
        self.closed=False

    def get_extra_info(self,name):
        assert name=="peername"
        return (self.peer,443)

    def write(self,data):
        self.sent.extend(data)

    async def drain(self):
        pass

    def close(self):
        self.closed=True


class Site:
    """Thay DNS và socket. Thư viện HTTP vẫn đọc từng byte của phản hồi mẫu."""
    def __init__(self,monkeypatch):
        self.authorized=[]
        self.lookups=[]
        self.connections=[]
        self.writers=[]
        self.addresses=[IP]
        self.peer=None
        self.patches=monkeypatch
        monkeypatch.setattr(asyncio,"open_connection",self.connect)

    def permit(self,url):
        self.authorized.append(url)
        return True

    async def resolve(self,host,port,**kwargs):
        self.lookups.append((host,port))
        return [(None,None,None,None,(ip,port)) for ip in self.addresses]

    async def connect(self,ip,port,**kwargs):
        self.connections.append((ip,port,kwargs))
        data=next(self.responses)
        if isinstance(data,Exception):
            raise data
        reader=asyncio.StreamReader()
        writer=Writer(self.peer or ip)
        self.writers.append(writer)
        if data is not None:
            reader.feed_data(data)
            reader.feed_eof()
        return reader,writer

    def fetch(self,*responses,url=START,authorize=None,request=None,verify=None):
        self.responses=iter(responses)
        async def run():
            self.patches.setattr(asyncio.get_running_loop(),"getaddrinfo",self.resolve)
            if request is not None:
                return await html.fetch_news(request,authorize=authorize or self.permit,verify=verify)
            return await html.fetch_public(url,authorize=authorize or self.permit)
        return asyncio.run(run())


@pytest.fixture
def site(monkeypatch):
    return Site(monkeypatch)


def test_pinned_host_tls_and_redirection(site):
    original="https://mau.example/bài?mục=1#trang"
    final="https://hai.example/tin"
    page=site.fetch(redirect(final),reply(),url=original)
    assert site.authorized==[original.split("#")[0],final]
    assert site.lookups==[("mau.example",443),("hai.example",443)]
    assert page.original_url==original and page.final_url==final and page.redirect_chain==(final,)
    assert page.retrieved_at.utcoffset().total_seconds()==0 and page.text==read().text
    assert site.connections==[
        (IP,443,dict(ssl=html._trust(),server_hostname=host,flags=socket.AI_NUMERICHOST))
        for host in ("mau.example","hai.example")]
    assert site.writers[0].sent.startswith(b"GET /b%C3%A0i?m%E1%BB%A5c=1 HTTP/1.1\r\nHost: mau.example\r\n")
    assert b"Host: hai.example\r\n" in site.writers[1].sent
    assert all(w.closed and b"Cookie:" not in w.sent for w in site.writers)


def test_public_ipv6_literal_without_dns(site):
    ip="2606:4700:4700::1111"
    assert site.fetch(reply(),url=f"http://[{ip}]/tin").text
    assert not site.lookups
    assert site.connections==[(ip,80,dict(ssl=False,server_hostname=None,flags=socket.AI_NUMERICHOST))]
    assert f"Host: [{ip}]\r\n".encode() in site.writers[0].sent


def test_authorization_before_every_dns(site):
    with pytest.raises(ValueError,match="FETCH_NOT_AUTHORIZED"):
        site.fetch(authorize=lambda _:1)
    assert not site.lookups and not site.connections
    with pytest.raises(ValueError,match="FETCH_NOT_AUTHORIZED"):
        site.fetch(redirect("https://hai.example/tin"),authorize=lambda url:url==START)
    assert site.lookups==[("mau.example",443)] and site.writers[0].closed


def test_mixed_dns_or_peer_mismatch(site):
    site.addresses=[IP,"fd00::1"]
    with pytest.raises(ValueError,match="NON_PUBLIC_ADDRESS"):
        site.fetch()
    assert not site.connections
    site.addresses=[IP]
    site.peer="93.184.216.35"
    with pytest.raises(ValueError,match="UNVERIFIED_DESTINATION"):
        site.fetch(reply())
    assert site.writers[0].closed and not site.writers[0].sent


def test_revalidate_dns_for_same_host_on_redirect(site):
    async def resolve(host,port,**kwargs):
        ip=IP if not site.connections else "169.254.169.254"
        return [(None,None,None,None,(ip,port))]
    site.resolve=resolve
    with pytest.raises(ValueError,match="NON_PUBLIC_ADDRESS"):
        site.fetch(redirect("/next"))
    assert len(site.connections)==1 and site.writers[0].closed


@pytest.mark.parametrize("url",["http://127.0.0.1/","http://[::1]/","http://user@mau.example/",
                                "http://mau.example:8080/","http://mau.example:/","//[::ffff:127.0.0.1]"])
def test_block_redirect_before_connect(site,url):
    with pytest.raises(ValueError):
        site.fetch(redirect(url))
    assert len(site.connections)==1 and len(site.lookups)==1


def test_redirect_budget_and_loop(site):
    redirects=[redirect(f"/{i}") for i in range(4)]
    assert site.fetch(*redirects[:3],reply()).redirects==3
    with pytest.raises(ValueError,match="REDIRECT_LIMIT"):
        site.fetch(*redirects)
    with pytest.raises(ValueError,match="REDIRECT_LOOP"):
        site.fetch(redirect(START+"#khac"))
    assert len(site.connections)==9 and all(w.closed for w in site.writers)


def test_stream_decoding_and_limits(site,monkeypatch):
    monkeypatch.setattr(html,"LIMIT_BYTES",len(BODY))
    headers=b"Content-Encoding: gzip\r\n"
    assert site.fetch(reply(gzip.compress(BODY),headers)).text==read().text
    with pytest.raises(ValueError,match="RESPONSE_TOO_LARGE"):
        site.fetch(reply(gzip.compress(BODY+b"!"),headers))
    data=zlib.compress(BODY)
    chunks=b"".join(b"%x\r\n"%len(s)+s+b"\r\n" for s in (data[:3],data[3:]))
    response=(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nTransfer-Encoding: chunked\r\n"
              b"Content-Encoding: deflate\r\n\r\n"+chunks+b"0\r\n\r\n")
    assert site.fetch(response).text==read().text
    with pytest.raises(ValueError,match="RESPONSE_TOO_LARGE"):
        site.fetch(reply(BODY+b"!"))
    assert all(w.closed for w in site.writers)


def test_five_megabytes_after_decompression(site):
    assert html.LIMIT_BYTES==5_000_000
    headers=b"Content-Encoding: gzip\r\n"
    body=BODY.ljust(html.LIMIT_BYTES,b" ")
    assert site.fetch(reply(gzip.compress(body,1),headers)).text==read().text
    with pytest.raises(ValueError,match="RESPONSE_TOO_LARGE"):
        site.fetch(reply(gzip.compress(body+b"!",1),headers))


@pytest.mark.parametrize(("response","code"),[
    (b"HTTP/1.1 403 Forbidden\r\n\r\n","ACCESS_RESTRICTED"),
    (b"HTTP/1.1 200 OK\r\nContent-Type: application/pdf\r\n\r\n","UNSUPPORTED_RESPONSE"),
    (reply(headers=b"Content-Encoding: br\r\n"),"UNSUPPORTED_ENCODING"),
    (reply(gzip.compress(BODY)[:-2],b"Content-Encoding: gzip\r\n"),"INVALID_ENCODING"),
    (reply(gzip.compress(BODY)+b"!",b"Content-Encoding: gzip\r\n"),"INVALID_ENCODING"),
    (reply(headers=b"Content-Encoding: gzip\r\n"),"INVALID_ENCODING"),
    (reply(headers=b"Content-Type: text/html\r\n"),"INVALID_RESPONSE"),
    (reply()[:-1],"INVALID_RESPONSE"),
    (reply(b"\xff"),"UNSUPPORTED_CHARSET"),
    (reply(BODY+b"<input TYPE=PASSWORD>"),"ACCESS_RESTRICTED"),
    (reply().replace(b"charset=utf-8",b"charset=iso-8859-1"),"UNSUPPORTED_CHARSET"),
    (b"bad header with secrets\r\n\r\n","INVALID_RESPONSE"),
    (ssl.SSLError("secret"),"FETCH_NETWORK_ERROR")])
def test_fail_closed_without_disclosing_details(site,response,code):
    with pytest.raises(ValueError,match=f"^{code}$"):
        site.fetch(response,url=START+"?token=secret")
    assert all(w.closed for w in site.writers)


def test_one_timeout_across_redirects(site,monkeypatch):
    deadlines=[]
    download=html._download
    async def capture(*args):
        deadlines.append(args[-1])
        return await download(*args)
    monkeypatch.setattr(html,"_download",capture)
    monkeypatch.setattr(html,"DEADLINE_SECONDS",.05)
    with pytest.raises(TimeoutError,match="^FETCH_TIMEOUT$"):
        site.fetch(redirect("/final"),None)  # máy chủ giữ kết nối và không gửi thêm dữ liệu
    assert len(deadlines)==2 and deadlines[0]==deadlines[1]
    assert all(w.closed for w in site.writers)


def test_timeout_while_resolving_host(site,monkeypatch):
    async def stalled_dns(*args,**kwargs):
        await asyncio.Future()
    site.resolve=stalled_dns
    monkeypatch.setattr(html,"DEADLINE_SECONDS",.05)
    with pytest.raises(TimeoutError,match="^FETCH_TIMEOUT$"):
        site.fetch()
    assert not site.connections


REQUEST=AnalysisRequest(input_type="url",content=START,request_id="test",execution_mode="REPLAY")


def grant(page):
    return PageGrant(source_id="test",reference="demo",final_url=page.final_url,
                     body_sha256=digest(page.text),scope="COMPLETE",valid_from=page.retrieved_at,
                     valid_until=page.retrieved_at+timedelta(hours=1))


def adapt(page,request=REQUEST,verify=grant,**kwargs):
    return html.adapt_article(request,page,verify=verify,clock=lambda:mo_phong.WHEN,**kwargs)


def test_url_intake_preserves_origin_and_scope():
    final="https://mau.example/final"
    source=html.read_archive(START,DNS,{(START,IP):replace(RESP,status=301,location="/final"),
                                        (final,IP):RESP})
    result=adapt(source,verified_full_sha256=digest(source.text))
    doc=result.document
    assert result.status=="READY_WITH_WARNING" and result.permission_ref=="demo"
    assert result.redirect_chain==(final,) and doc.original_url==START and doc.source_url==final
    assert doc.original_text==source.text and doc.raw_sha256==digest(source.text)
    assert doc.retrieved_at==mo_phong.WHEN and doc.title==source.title
    assert doc.scope.assessment_scope=="FULL_INPUT" and not doc.scope.user_confirmed
    assert doc.blocks[0].role=="title" and "PUBLICATION_DATE_UNKNOWN" in doc.warnings
    for block in doc.blocks:
        block.raw_span.check(doc.original_text,block.text)
    assert extract(doc,Snapshot()).document_id==doc.document_id


def test_url_waits_for_confirmation_even_with_content_permission():
    source=read()
    for scope in ("PARTIAL","COMPLETE"):
        rights=grant(source).model_copy(update={"scope":scope})
        result=adapt(source,verify=lambda _:rights)
        doc=result.document
        assert result.status=="NEED_USER_ACTION" and "PARTIAL_EXTRACTION" in doc.warnings
        assert doc.scope.assessment_scope=="EXTRACTED_CONTENT_ONLY" and not doc.scope.user_confirmed
        with pytest.raises(ValueError,match="NEED_USER_ACTION"):
            extract(doc,Snapshot())
    with pytest.raises(ValueError,match="FULL_TEXT_NOT_VERIFIED"):
        adapt(source,verify=lambda _:grant(source).model_copy(update={"scope":"PARTIAL"}),
              verified_full_sha256=digest(source.text))
    with pytest.raises(ValueError,match="FULL_TEXT_NOT_VERIFIED"):
        adapt(source,verified_full_sha256="0"*64)


def test_url_permission_bound_to_approved_content_window_and_target():
    page=read()
    rights=grant(page)
    for denied in (None,True,rights.model_copy(update={"reference":" "}),
                   rights.model_copy(update={"final_url":START+"/other"}),
                   rights.model_copy(update={"body_sha256":"0"*64}),
                   rights.model_copy(update={"valid_from":mo_phong.WHEN+timedelta(seconds=1)}),
                   rights.model_copy(update={"valid_until":mo_phong.WHEN})):
        with pytest.raises(ValueError,match="PAGE_PERMISSION"):
            adapt(page,verify=lambda _:denied)
    with pytest.raises(ValueError,match="PAGE_PERMISSION_MISMATCH"):
        adapt(replace(page,text=page.text+"!"),verify=lambda _:rights)


def test_url_revalidates_saved_article_and_limits():
    page=read()
    for edit in (dict(original_url=START+"/different"),dict(final_url=START+"/none"),
                 dict(title="Tiêu đề không có trong bài"),dict(redirects=1),
                 dict(redirects=1,redirect_chain=(START,)),
                 dict(retrieved_at=mo_phong.WHEN.replace(tzinfo=None)),
                 dict(redirects=2,redirect_chain=("http://127.0.0.1","https://mau.example/end"),
                      final_url="https://mau.example/end")):
        with pytest.raises(ValueError):
            adapt(replace(page,**edit))
    long=replace(page,text=page.text.ljust(30_000,"x"))
    doc=adapt(long).document
    assert "LONG_TEXT" in doc.warnings and doc.original_text==long.text
    with pytest.raises(ValueError,match="TEXT_TOO_LONG"):
        adapt(replace(long,text=long.text+"!"))


def test_fetch_news_refuses_mode_confusion_and_checks_separate_rights(site):
    live=REQUEST.model_copy(update={"execution_mode":"LIVE"})
    for request in (REQUEST,REQUEST.model_copy(update={"execution_mode":"MOCK"}),
                    live.model_copy(update={"input_type":"text"})):
        with pytest.raises(ValueError,match="MODE_UNAVAILABLE"):
            site.fetch(request=request,verify=grant)
    with pytest.raises(ValueError,match="MODE_UNAVAILABLE"):
        adapt(read(),request=live)
    assert not site.lookups
    with pytest.raises(ValueError,match="FETCH_NOT_AUTHORIZED"):
        site.fetch(request=live,verify=grant,authorize=lambda _:False)
    assert not site.lookups
    with pytest.raises(ValueError,match="PAGE_PERMISSION_REQUIRED"):
        site.fetch(reply(),request=live,verify=lambda _:None)
    result=site.fetch(redirect("/final"),reply(),request=live,verify=grant)
    assert result.redirect_chain==("https://mau.example/final",)
    assert result.status=="NEED_USER_ACTION" and result.document.original_text==read().text


def test_added_roots_do_not_weaken_verification():
    context = html._trust()
    assert context.verify_mode is ssl.CERT_REQUIRED and context.check_hostname
