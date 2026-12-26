"""H-29. Tìm báo trực tuyến và kết luận nhiều nguồn, dùng dữ liệu tự tạo, không gọi mạng."""
import asyncio
from datetime import date

import pytest

from backend.app import bao_truc_tuyen as web, chi_muc_bao as index, kho_bao, khop_tin as khop, kiem_tin as demo, tim_tavily
from backend.app.tach_y import ideas, tangled
from backend.app import ket_luan_tin as rule, than_bai

SUP, REF, NEI = (.96, .02, .02), (.02, .96, .02), (.02, .02, .96)
web_refresh = web.refresh  # bản thật, các test khác thay bằng bản rỗng
LONG = "Đoàn cứu hộ đã đưa toàn bộ hành khách vào bờ an toàn sau hai giờ làm việc liên tục trên biển động mạnh. "


def page(host, text, title="Bản tin"):
    return web.Page(f"https://{host}/bai-1.htm", host, title, "2026-12-01", text)


def test_article_reader_keeps_body_and_drops_side_blocks():
    html = f"""<html><head><meta property="article:published_time" content="2026-12-01T08:00:00+07:00">
    </head><body class="sidebar-1"><h1>Tàu &amp;quot;Sao Biển&amp;quot; cập bến</h1><div class="detail-content">
    <p>VOV.VN - {LONG}<p>{LONG}Có 40 người.</p><script>x</script><div class="box-related"><p>{LONG}Tin khác.</p></div>
    <p>Xem thêm: tin cũ</p></div><footer><p>{LONG}Chân trang.</p></footer></body></html>"""
    body = than_bai.read_body(html)
    assert body.title == 'Tàu "Sao Biển" cập bến' and body.published.date() == date(2026, 12, 1)
    assert body.paragraphs[1].startswith("Đoàn cứu hộ") and "Có 40 người." in body.text
    assert not any(x in body.text for x in ("Tin khác", "Chân trang", "Xem thêm"))
    for bad, code in (("<p>Ngắn.</p>", "INCOMPLETE"), ('<div class="paywall"></div>', "RESTRICTED"), (
            html + '<script type="application/ld+json">{"isAccessibleForFree": "False"}</script>', "RESTRICTED")):
        with pytest.raises(ValueError, match=code):
            than_bai.read_body(bad)


def test_robots_longest_rule_wins():
    text = "User-agent: Khac\nDisallow: /\n\nUser-agent: *\nDisallow: /tim-kiem\nDisallow: /*.tag$\nAllow: /tim-kiem/mo\n"
    allowed = {p: web.robots_allow(text, p) for p in ("/bai.htm", "/tim-kiem?q=a", "/tim-kiem/mo", "/a.tag", "/a.tag2")}
    assert allowed == {"/bai.htm": True, "/tim-kiem?q=a": False, "/tim-kiem/mo": True, "/a.tag": False, "/a.tag2": True}
    assert web.robots_allow("", "/x") and not web.robots_allow("User-agent: *\nDisallow: /", "/x")


def test_index_reads_sitemaps_once_and_ranks_by_word_pairs(tmp_path):
    file, calls = tmp_path / "i.sqlite", []
    row = "<url><loc>https://{}/{}</loc><lastmod>2026-12-0{}T01:00:00+07:00</lastmod></url>"
    files = {"https://nhandan.vn/sitemap.xml": "<loc>https://nhandan.vn/sitemaps/news-2026-12.xml</loc>"
             "<loc>https://nhandan.vn/sitemaps/news-2020-1.xml</loc>",
             "https://nhandan.vn/sitemaps/news-2026-12.xml": "<urlset>" + "".join((
                 row.format("nhandan.vn", "tau-sao-bien-cap-ben-an-toan-post123456.html", 1),
                 row.format("nhandan.vn", "gia-vang-hom-nay-tang-manh-post123457.html", 2),
                 row.format("trang-la.vn", "tau-sao-bien-cap-ben-an-toan-post123458.html", 2))) + "</urlset>"}

    def get(url):
        calls.append(url)
        if url not in files:
            raise ValueError("HTTP_404")
        return files[url]

    index.update(date(2026, 12, 1), file=file, get=get, pause=0, report=lambda *_: None)
    assert index.info(file)["articles"] == 2 and not any("2020" in c for c in calls)
    hit, = index.search("Tàu Sao Biển đã cập bến", file=file)
    assert hit["url"].endswith("post123456.html") and hit["date"] == "2026-12-01"
    assert index.search("Đỗ xe", file=file) == [] and index.search("x", file=tmp_path / "khong-co") == []


def test_numbers_dates_and_names():
    assert khop.unmatched("Có hơn 1.500 người", "Có 1.560 người") == []
    assert khop.unmatched("Thu 1,5 tỷ đồng", "Thu 1.500 triệu đồng") == []
    assert khop.unmatched("Cứu 5 người ngày 3/12", "Cứu năm người") == []
    assert khop.unmatched("Cứu 12 người", "Cứu 5 người") and khop.conflict("Cứu 12 người", "Cứu 5 người")
    assert khop.conflict("Giá vàng tăng", "Giá vàng giảm") and not khop.conflict("Giá vàng tăng", "Giá vàng tăng")
    assert khop.other_day("Sáng 25/12", "Sáng 26-12") and not khop.other_day("Sáng 25/12", "Ngày 25-12-2026")
    assert khop.other_day("Vận hành tháng 12/2024", "Vận hành tháng 7") and khop.other_day("Năm 2023", "Năm 2024")
    assert khop.missing_names("Bão đổ bộ Nghệ An", "Bão đổ bộ Quảng Ninh") == 1
    assert khop.question("Chanh trị bệnh!?") and khop.assumed("A thắng", "Thưởng lớn nếu A thắng")
    champion = "Việt Nam vô địch AFF Cup 2024."
    assert khop.aim(champion, "VFF phủ nhận đặt mục tiêu vô địch AFF Cup 2024 với đội tuyển Việt Nam")
    assert khop.aim(champion, "Agribank sẽ trao thưởng 1 tỉ đồng khi Đội tuyển Việt Nam vô địch AFF Cup 2024")
    assert not khop.aim(champion, "Việt Nam vô địch AFF Cup 2024. Mục tiêu tiếp theo là vòng loại châu Á.")
    assert not khop.aim("VFF đặt mục tiêu vô địch.", "VFF phủ nhận đặt mục tiêu vô địch.")


def test_one_source_needs_agreement(monkeypatch):
    monkeypatch.setattr(kho_bao, "_store", kho_bao.Store([dict(url="https://a.vn/1", host="a.vn", text=LONG)]))
    near = dict(passage="Cứu 5 người tại Nghệ An.", similarity=.9)
    claim = "Cứu 5 người tại Nghệ An."
    assert rule.judge(claim, near, SUP, SUP) == "SUPPORTED"
    assert rule.judge("Cứu 9 người tại Nghệ An.", near, SUP, SUP) == "NEI"          # số lệch thì không ủng hộ
    assert rule.judge("Cứu 9 người tại Nghệ An.", near, REF, REF) == "REFUTED"
    assert rule.judge(claim, near, REF, NEI) == "NEI"                               # người đọc chính không thấy đủ
    assert rule.judge(claim, near, SUP, REF) == "NEI"
    assert rule.judge("Cứu 9 người tại Nghệ An.", near, SUP, REF) == "NEI"          # PhoBERT phủ quyết
    assert rule.judge(claim, near, NEI, (.7, .2, .1)) == "NEI"                       # chưa đủ chắc
    assert rule.judge(claim, dict(near, similarity=.6), REF, REF) == "NEI"          # liên quan lỏng
    assert rule.judge("Cứu 5 người tại Nghệ An ngày 3/12.", dict(near, passage="Ngày 4/12 cứu 5 người tại Nghệ An."),
                      REF, REF) == "NEI"
    assert rule.judge("Cứu 9 người tại Nghệ An.", dict(near, passage="Quý I/2023 cứu 5 người tại Nghệ An."), REF, REF) == "NEI"
    assert rule.judge(claim, near, None, None) == "NEI"
    assert [rule.combine(x) for x in (["SUPPORTED", "NEI"], ["REFUTED"], ["SUPPORTED", "REFUTED"], [])] == \
        ["SUPPORTED", "REFUTED", "CONFLICT", "NEI"]


@pytest.fixture
def online(monkeypatch):
    text = "Tàu Sao Biển đưa 40 hành khách vào bờ tại Nghệ An. " + LONG
    hosts = [f"b{i}.vn" for i in range(4)]
    monkeypatch.setattr(kho_bao, "_store", kho_bao.Store([dict(url="https://a.vn/1", host="a.vn", text="Giá vàng hôm nay.")]))
    monkeypatch.setattr(web.chi_muc_bao, "search", lambda q, *a: [
        dict(url=f"https://{h}/bai-{n}.htm", host=h) for h in hosts for n in range(1, 5)])
    monkeypatch.setattr(web, "refresh", lambda: False)
    monkeypatch.setattr(tim_tavily, "_key", lambda: None)
    monkeypatch.setattr(web, "_robots", dict.fromkeys(hosts, ""))
    monkeypatch.setattr(web, "_pages", web.OrderedDict())
    read = []

    async def fetch(url, authorize, demo_layout):
        read.append(url)
        assert authorize(url) and not authorize("https://noi-khac.vn/x")
        if "b1.vn" in url:
            raise ValueError("ACCESS_RESTRICTED")
        return type("A", (), dict(final_url=url, title="Tàu cập bến", published=None, text=text))

    monkeypatch.setattr(web, "fetch_public", fetch)
    return read


CLAIM = "Tàu Sao Biển đưa 40 hành khách vào bờ tại Nghệ An."


def test_live_search_limits_hosts_and_skips_own_page(online):
    found = web.find({CLAIM: [CLAIM]}, ["https://b0.vn/bai-1.htm"])
    assert len(online) == web.PAGES and "https://b0.vn/bai-1.htm" not in online and found.pages == 9
    assert max(sum(h in u for u in online) for h in ("b0.vn", "b1.vn", "b2.vn", "b3.vn")) == web.PER_PAPER
    rows = found.passages[CLAIM]
    hosts = [r["host"] for r in rows]
    assert list(dict.fromkeys(hosts)) == ["b0.vn", "b2.vn", "b3.vn"] and max(map(hosts.count, hosts)) <= web.PER_PAGE and all(r["origin"] == "ONLINE" for r in rows)
    web.find({CLAIM: [CLAIM]}, ["https://b0.vn/bai-1.htm"])
    assert len([u for u in online if "b0" in u]) == web.PER_PAPER   # đọc lại từ bộ nhớ


def test_full_check_shows_every_source(online, monkeypatch):
    monkeypatch.setattr(demo.nli_demo, "predict", lambda c, p, **_: SUP)
    monkeypatch.setattr(demo.second_reader, "predict", lambda c, p: SUP)
    out = demo.check(CLAIM, online=True, progress=lambda *a, **k: None)
    row, = out["claims"]
    assert row["label"] == "SUPPORTED" and out["mode"] == "ONLINE" and len(row["evidence"]) == 1
    assert len(row["sources"]) >= 2 and {s["verdict"] for s in row["sources"]} == {"SUPPORTED"}
    monkeypatch.setattr(demo.second_reader, "predict", lambda c, p: (_ for _ in ()).throw(RuntimeError("NLI_OOM")))
    out = demo.check(CLAIM, online=True, progress=lambda *a, **k: None)
    assert out["claims"][0]["label"] == "NEI" and any("Người đọc chính" in w for w in out["warnings"])


def test_network_failure_falls_back_to_local_store(online, monkeypatch):
    def broken(*_):
        raise OSError("máy nội bộ")
    monkeypatch.setattr(web, "find", broken)
    out = demo.check(CLAIM, online=True, progress=lambda *a, **k: None)
    assert out["claims"][0]["label"] == "UNASSESSED" and "máy nội bộ" not in str(out)
    assert any("kết nối mạng" in w for w in out["warnings"])


def test_dead_host_is_left_alone(monkeypatch):
    calls = []

    class Http:
        async def get(self, url):
            calls.append(url)
            raise web.httpx.ConnectTimeout("x")

    monkeypatch.setattr(web, "_robots", {})
    monkeypatch.setattr(web, "_down", {})
    with pytest.raises(web.httpx.TransportError):
        asyncio.run(web.permitted("https://im-lang.vn/a", Http()))
    assert asyncio.run(web.permitted("https://im-lang.vn/b", Http())) is False and len(calls) == 1


def test_reason_names_the_number_that_was_not_found(monkeypatch):
    item = dict(passage="Ronaldo có 988 bàn thắng.", similarity=.6, host="a.vn", title="T", url="https://a.vn/1",
                date=None, origin="ONLINE")
    row = dict(text="Ronaldo có 1.923,5 bàn thắng.", reason="")
    demo._judge_news(row, [item], lambda *_: REF)
    other = dict(text="Năm 2050 Ronaldo ghi bàn.", reason="")
    demo._judge_news(other, [dict(item)], lambda *_: REF)
    assert "con số" not in other["reason"]
    assert row["label"] == "NEI" and "con số 1.923,5 trong" in row["reason"] and "a.vn" in row["reason"]


def test_check_waits_for_preload(monkeypatch):
    from threading import Thread
    monkeypatch.setattr(demo.nli_demo, "predict", lambda *_, **__: REF)
    stages, done = [], []
    demo._warming.acquire()
    try:
        worker = Thread(target=lambda: done.append(
            demo.check("Dân số Việt Nam năm 2023 là 85 triệu người.", progress=lambda s, **_: stages.append(s))), daemon=True)
        worker.start()
        worker.join(.3)
        assert not done and stages[-1] == "LOADING"
    finally:
        demo._warming.release()
    worker.join(30)
    assert done[0]["claims"][0]["label"] == "REFUTED"


# H-30. Tách ý, bài gần nhất và Tavily.

TWO = "Từ ngày 1/1/2027, việc dán tem kiểm định ô tô chấm dứt, giấy kiểm định được cấp dạng điện tử."


@pytest.mark.parametrize("text,count", [
    (TWO, 2), ("Giá xăng tăng 500 đồng, giá dầu giảm 200 đồng, giá gas không đổi.", 3),
    ("Paris là nơi tổ chức Olympic 2024 còn London là nơi tổ chức Olympic 2012.", 2),
    ("Năm 2026, cả nước xảy ra 2.899 vụ cháy, làm 86 người tử vong.", 1),
    ("Metro số 1 được khai thác từ năm 2024, tuyến này có chiều dài gần 20 km.", 2),
    ("Tây Ban Nha vô địch EURO 2024, đội tuyển Anh là á quân.", 2),
    ("Từ 1/7/2025, cả nước có 34 tỉnh, thành phố.", 1), ("Hà Nội và TPHCM có mưa lớn.", 1),
    ("Ông A là chủ tịch công ty, ông cũng là đại biểu Quốc hội.", 1), ("", 1)])
def test_only_clauses_with_own_subject_are_split(text, count):
    found = ideas(text)
    assert len(found) == count and (count > 1 or found == [text])
    if text == TWO:
        assert all(x.startswith("Từ ngày 1/1/2027, ") for x in found)


def _idea_row(monkeypatch, whole, verdicts):
    """Mỗi câu nhận nhãn định sẵn, không chạy mô hình."""
    monkeypatch.setattr(demo, "examine", lambda text, item, a, b, others: (verdicts.get(text, whole), "", ""))
    row = demo._row("Cả câu", "")
    item = dict(passage="Đoạn", similarity=.9, host="a.vn", title="T", url="https://a.vn/1", date=None, origin="ONLINE")
    if whole:
        demo._judge_news(row, [dict(item)], lambda *_: SUP)
    demo._judge_ideas(row, [(k, [dict(item)] if v else []) for k, v in verdicts.items()], lambda *_: SUP)
    return row


def test_sentence_needs_every_idea(monkeypatch):
    def label(whole, *verdicts):
        return _idea_row(monkeypatch, whole, dict(zip(("ý a", "ý b"), verdicts)))["label"]
    assert label("NEI", "SUPPORTED", "SUPPORTED") == "SUPPORTED"
    assert label("NEI", "SUPPORTED", "NEI") == label("NEI", "SUPPORTED", None) == "NEI"
    assert label(None, "SUPPORTED", "REFUTED") == "REFUTED"
    assert label("SUPPORTED", "NEI", "REFUTED") == "NEI"
    # H-35: mọi ý có nguồn ủng hộ thì cả câu đúng, dù một đoạn chỉ nói về một ý bị AI coi là trái với cả câu.
    assert label("REFUTED", "SUPPORTED", "SUPPORTED") == "SUPPORTED"
    assert label("SUPPORTED", "NEI", "SUPPORTED") == "SUPPORTED"
    # Bác bỏ cả câu mà không ý nào bị bác bỏ thì không đủ căn cứ.
    assert label("REFUTED", "SUPPORTED", "NEI") == "NEI" and label("REFUTED", "NEI", "NEI") == "NEI"
    assert label("REFUTED", "NEI", "REFUTED") == "REFUTED"
    row = _idea_row(monkeypatch, None, {"ý a": "SUPPORTED", "ý b": None})
    assert "ý 2 chưa tìm thấy bài" in row["reason"] and row["model_text"] == "ý a"
    assert [p["label"] for p in row["parts"]] == ["SUPPORTED", "UNASSESSED"] and len(row["evidence"]) == 1


def test_each_idea_gets_its_own_articles(monkeypatch):
    monkeypatch.setattr(web.chi_muc_bao, "search", lambda q, *a: [
        dict(url=f"https://{q[0]}{n}.vn/bai-1.htm", host=f"{q[0]}{n}.vn") for n in range(30)])
    urls = [h["host"][0] for h in web._candidates(["c cả câu", "a ý một", "b ý hai"], set(), 6)]
    assert urls[:3] == ["a", "b", "c"] and len(urls) == 14 and min(map(urls.count, "abc")) >= 4


def test_nearest_articles_are_shown_without_verdict(online, monkeypatch):
    monkeypatch.setattr(web, "NEAR", .05)
    out = demo.check("Tàu Sao Biển chở gỗ quý từ Lào bị giữ tại cảng Cửa Lò vì trốn thuế.", online=True, progress=lambda *a, **k: None)
    row, = out["claims"]
    assert row["label"] == "UNASSESSED" and not row["evidence"] and row["near"]
    assert "gần nhất" in row["reason"] and all("verdict" not in n for n in row["near"])


def _tavily(monkeypatch, tmp_path, handler, text="câu"):
    monkeypatch.setattr(tim_tavily, "_key", lambda: "tvly-thu-nghiem")
    monkeypatch.setattr(tim_tavily, "USED", tmp_path / "dung.sqlite")
    monkeypatch.setattr(tim_tavily, "_state", dict(off=None))
    return lambda: asyncio.run(tim_tavily.search(text, transport=web.httpx.MockTransport(handler)))


def test_tavily_keeps_only_trusted_addresses(monkeypatch, tmp_path):
    import json
    seen = []

    def handler(request):
        seen.append(request)
        return web.httpx.Response(200, json=dict(answer="bỏ", results=[dict(url=u, content="bỏ") for u in (
            "https://vnexpress.net/a-1.html#x", "https://www.vtv.vn/b.htm", "https://facebook.com/x", "http://vtv.vn/c.htm",
            "https://vnexpress.net.gia.com/a.html", "https://vnexpress.net/a-1.html")]))
    urls, problem = _tavily(monkeypatch, tmp_path, handler)()
    assert urls == ["https://vnexpress.net/a-1.html", "https://www.vtv.vn/b.htm"] and problem is None
    body = json.loads(seen[0].content)
    assert body["search_depth"] == "basic" and body["include_answer"] is False and "facebook.com" not in body["include_domains"]
    assert tim_tavily.used() == 1 and "tvly" not in str(tim_tavily.info())


def test_tavily_remembers_answers_without_the_question(monkeypatch, tmp_path):
    calls = []
    call = _tavily(monkeypatch, tmp_path, lambda r: calls.append(r) or web.httpx.Response(200, json=dict(results=[dict(url="https://vtv.vn/b.htm")])), "câu riêng tư")
    assert call() == call() == (["https://vtv.vn/b.htm"], None)
    assert len(calls) == 1 and tim_tavily.used() == 1
    assert "riêng tư".encode() not in (tmp_path / "dung.sqlite").read_bytes()
    monkeypatch.setattr(tim_tavily, "KEEP", tim_tavily.timedelta(0))
    call()
    assert len(calls) == 2


def test_tavily_stops_before_the_free_limit(monkeypatch, tmp_path):
    calls = []
    call = _tavily(monkeypatch, tmp_path, lambda r: calls.append(r) or web.httpx.Response(500))
    monkeypatch.setattr(tim_tavily, "MONTHLY", 2)
    assert [call()[1] for _ in range(3)][-1].startswith("Đã hết lượt") and len(calls) == 2


@pytest.mark.parametrize("code,word", [(401, "Khóa"), (432, "hết lượt"), (433, "hết lượt")])
def test_tavily_refusal_turns_it_off_and_hides_key(monkeypatch, tmp_path, code, word):
    calls = []
    call = _tavily(monkeypatch, tmp_path, lambda r: calls.append(r) or web.httpx.Response(code, text="tvly-thu-nghiem"))
    problem = call()[1]
    assert word in problem and "tvly" not in problem and call()[1] == problem and len(calls) == 1
    assert tim_tavily.info()["ready"] is False


def test_tavily_key_is_encrypted_on_disk(monkeypatch, tmp_path):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.setattr(tim_tavily, "KEY", tmp_path / "k.dpapi")
    monkeypatch.setattr(tim_tavily, "PAUSED", tmp_path / "tavily_tat")
    assert tim_tavily._key() is None
    for bad in ("", "abc", "tvly-có dấu cách", "tvly-" + "x" * 300):
        with pytest.raises(ValueError):
            tim_tavily.save(bad)
    tim_tavily.save(" tvly-khoa-gia-1234 ")
    assert b"tvly" not in (tmp_path / "k.dpapi").read_bytes() and tim_tavily._key() == "tvly-khoa-gia-1234"


def test_tavily_articles_join_the_reading_list(online, monkeypatch):
    async def search(text):
        return ["https://b9.vn/bai-1.htm", "https://127.0.0.1/x.htm"], "Tavily đang bận."
    monkeypatch.setattr(tim_tavily, "search", search)
    web._robots["b9.vn"] = ""
    found = web.find({CLAIM: [CLAIM]})
    assert online[0] == "https://b9.vn/bai-1.htm" and not any("127" in u for u in online) and found.note == "Tavily đang bận."


@pytest.mark.parametrize("keys,clip,want", [
    ("\x16\r", " tvly-dev-abc123\r\n", "tvly-dev-abc123"),            # Ctrl+V
    ("\xe0\x52\r", "tvly-dev-abc123", "tvly-dev-abc123"),            # Shift+Insert
    ("\r", '"tvly-dev-abc123"', "tvly-dev-abc123"),                   # chỉ nhấn Enter
    ("tvly-dev-abc12\x0834\r", "không dùng", "tvly-dev-abc134"),       # chuột phải hoặc gõ tay
    ("\xe0\x48\r", "", "")])
def test_tavily_key_can_be_pasted_without_being_shown(capsys, keys, clip, want):
    from collections import deque
    queue = deque(keys)
    assert tim_tavily.ask("Khóa: ", queue.popleft, lambda: clip) == want and not queue
    assert "tvly" not in capsys.readouterr().out


def test_later_idea_keeps_subject_and_event():
    """S02 mục 3: chỉ bổ sung chủ thể hoặc tên giải khi câu cho đúng một cách hiểu."""
    assert ideas("Cầu Phong Châu bị sập tháng 9/2024, cây cầu này nằm ở Phú Thọ.") == [
        "Cầu Phong Châu bị sập tháng 9/2024.", "Cầu Phong Châu nằm ở Phú Thọ."]
    assert ideas("Tây Ban Nha vô địch EURO 2024, đội tuyển Anh là á quân.")[1] == "Đội tuyển Anh là á quân tại EURO 2024."
    assert ideas("Việt Nam vô địch AFF Cup 2024, Nguyễn Xuân Son là vua phá lưới của giải.")[1].endswith("vua phá lưới của AFF Cup 2024.")
    for unclear in ("Công ty A kiện công ty B, vụ việc này kéo dài 5 năm.", "Việt Nam vô địch AFF Cup 2024, giá vàng tăng mạnh.",
                    "Hà Nội và Huế mở lễ hội, thành phố này đón 5 triệu khách."):
        assert ideas(unclear) == [unclear]


# H-35. Câu ghép có chữ "và", hai việc của một chủ thể, và các mẫu phải giữ nguyên.

@pytest.mark.parametrize("text,parts", [
    ("Đội Sao Mai vô địch Cúp Biển 2024 và đội Hải Âu về nhì.", ["Đội Sao Mai vô địch Cúp Biển 2024.", "Đội Hải Âu về nhì tại Cúp Biển 2024."]),
    ("Bồ Đào Nha vô địch Nations League 2025 và Tây Ban Nha về nhì.",
     ["Bồ Đào Nha vô địch Nations League 2025.", "Tây Ban Nha về nhì tại Nations League 2025."]),
    ("Ông Lê An là Bí thư và bà Trần Bình là Chủ tịch.", ["Ông Lê An là Bí thư.", "Bà Trần Bình là Chủ tịch."]),
    ("VinFast bàn giao 97.000 xe năm 2024 và khởi công nhà máy tại Ấn Độ.",
     ["VinFast bàn giao 97.000 xe năm 2024.", "VinFast khởi công nhà máy tại Ấn Độ."]),
    ("Chính phủ sẽ bỏ thuế khoán và áp dụng hóa đơn điện tử.",
     ["Chính phủ sẽ bỏ thuế khoán.", "Chính phủ sẽ áp dụng hóa đơn điện tử."]),
    ("Bão Yagi đổ bộ vào Quảng Ninh tháng 9/2024, khiến hơn 300 người chết và mất tích.",
     ["Bão Yagi đổ bộ vào Quảng Ninh tháng 9/2024.", "Bão Yagi khiến hơn 300 người chết và mất tích."]),
    ("Lương cơ sở tăng lên 2,34 triệu đồng từ 1/7/2024 và lương hưu tăng 15%.",
     ["Lương cơ sở tăng lên 2,34 triệu đồng từ 1/7/2024.", "Lương hưu tăng 15% năm 2024."]),
    ("Pháp vô địch World Cup 2018 sau khi thắng Croatia 4-2.",
     ["Pháp vô địch World Cup 2018.", "Pháp thắng Croatia 4-2 tại World Cup 2018."]),
    ("Real Madrid không chỉ vô địch Champions League 2024 mà còn vô địch La Liga.", None),
    ("SEA Games 33 được tổ chức tại Thái Lan, SEA Games 32 được tổ chức tại Campuchia.",
     ["SEA Games 33 được tổ chức tại Thái Lan.", "SEA Games 32 được tổ chức tại Campuchia."]),
    ("Ông Trump là Tổng thống Mỹ từ ngày 20/1/2025, ông Vance là Phó Tổng thống.",
     ["Ông Trump là Tổng thống Mỹ từ ngày 20/1/2025.", "Ông Vance là Phó Tổng thống năm 2025."])])
def test_compound_sentence_is_split_into_entailed_ideas(text, parts):
    assert ideas(text) == (parts or [text])


@pytest.mark.parametrize("text", [
    "Hà Nội và TP.HCM là hai thành phố lớn nhất Việt Nam.", "Hội nghị diễn ra tại Hà Nội và Đà Nẵng.",
    "Bộ Y tế và Bộ Giáo dục ký thỏa thuận hợp tác.", "Ông An cho biết Hà Nội và Huế sẽ mở lễ hội.",
    "Quốc hội thảo luận và thông qua Luật Nhà ở.", "Quốc hội yêu cầu Chính phủ và Bộ Tài chính trình dự án.",
    "Món mới được ra mắt tại Nemo, Hà Lan đã thu hút nhiều người.", "Vụ cháy làm 3 người chết và 5 người bị thương.",
    "Cầu Hoa Mai được Công ty An Bình khánh thành và bàn giao cho tỉnh."])
def test_joined_nouns_and_nested_content_stay_whole(text):
    assert ideas(text) == [text]


def test_ai_refutation_is_dropped_when_the_passage_does_not_contradict():
    assert khop.stated("Trái đất quay quanh Mặt trời.", "Ta được dạy rằng Trái Đất quay xung quanh Mặt Trời.")
    assert not khop.stated("Trái đất quay quanh Mặt trời.", "Trái Đất không quay quanh Mặt Trời.")
    assert not khop.stated("Lào thắng Việt Nam 2-0.", "Việt Nam thắng Lào 2-0.")
    assert khop.other_forecast("UOB dự báo GDP năm 2025 tăng 7,5%.", "UOB nâng dự báo GDP năm 2025 lên 7,7%.")
    assert not khop.other_forecast("GDP năm 2024 tăng 12%.", "GDP năm 2024 tăng 7,09%.")
    assert khop.earlier_stage("Olympic 2024 được tổ chức tại Paris.", "Vòng loại Olympic Paris 2024 diễn ra tại Nepal.")
    assert khop.beaten_finalist("Đức là á quân.", "Hạ Đức, Anh vô địch.") and not khop.beaten_finalist("Đức là á quân.", "Pháp là á quân.")


def test_neutral_query_drops_only_the_value_under_check():
    assert web.neutral("Lương cơ sở tăng 30% từ ngày 1/7/2024.") == "Lương cơ sở tăng từ ngày 1/7/2024."
    assert web.neutral("U23 Việt Nam dự SEA Games 33 năm 2025.") == "U23 Việt Nam dự SEA Games 33 năm 2025."
    assert web.neutral("Bão làm hơn 300 người chết.") == "Bão làm người chết."
    assert web.period("Bão Yagi đổ bộ tháng 9/2024.") == ("2024-08-12", "2024-11-15")
    assert web.period("Hà Nội là thủ đô.") is None and web.period("Lộ trình đến năm 2045.") is None


def test_publication_date_stands_in_for_a_missing_year():
    claim, passage = "Quốc hội thông qua dự án đường sắt tháng 11/2024.", "Quốc hội thông qua dự án đường sắt tốc độ cao."
    assert khop.timeless(claim, passage, "2024-11-30") == "Quốc hội thông qua dự án đường sắt."
    for text, day in ((passage, "2024-12-02"), (passage, None), (passage + " Năm 2023 đã trình.", "2024-11-30")):
        assert khop.timeless(claim, text, day) == claim


def test_leading_place_must_be_reported():
    assert khop.other_place("TPHCM: Lật xe khách ở đèo Tô Na", "Lật xe khách trên đèo Tô Na", "Gia Lai: Lật xe")
    assert not khop.other_place("TPHCM: Cháy nhà xưởng", "Cháy lớn tại TP Hồ Chí Minh")
    assert not khop.other_place("Lật xe khách ở đèo Tô Na", "Tin khác")


def test_second_round_runs_only_when_the_first_is_weak(online, monkeypatch):
    calls = []
    monkeypatch.setattr(web, "_second", lambda text, skip: calls.append(text) or [])
    web.find({"Tàu Sao Biển cập bến an toàn với 40 người": ["Tàu Sao Biển cập bến an toàn với 40 người"]})
    strong = len(calls)
    web.find({"Giá thép xây dựng tại Quảng Ngãi lập đỉnh": ["Giá thép xây dựng tại Quảng Ngãi lập đỉnh"]})
    assert len(calls) == strong + 1


def test_different_event_is_not_a_refutation(monkeypatch):
    monkeypatch.setattr(kho_bao, "_store", kho_bao.Store([dict(url="https://a.vn/1", host="a.vn", text=LONG)]))

    def judge(claim, passage, *others):
        return rule.judge(claim, dict(passage=passage, similarity=.9), REF, REF, others)
    # Số thương vong tăng dần, hoặc nguồn khác đã nêu đúng con số.
    assert judge("Bạo loạn tại Colombo, ít nhất 25 người chết.", "Ít nhất 19 người chết tại Colombo.") == "NEI"
    assert judge("Cứu 9 người tại Nghệ An.", "Cứu 5 người tại Nghệ An.", "Đến tối đã cứu 9 người tại Nghệ An.") == "NEI"
    assert judge("Cứu 9 người tại Nghệ An.", "Cứu 5 người tại Nghệ An.", "Cứu 5 người tại Nghệ An.") == "REFUTED"
    # Nơi khác cũng làm được thì không bác bỏ, việc chỉ có một chủ thể thì bác bỏ.
    assert judge("Hà Giang có sản phẩm mới.", "Quảng Bình có sản phẩm mới.") == "NEI"
    assert judge("Thái Lan vô địch giải đấu.", "Việt Nam vô địch giải đấu.") == "REFUTED"
    assert judge("TPHCM: Cứu 5 người trên biển.", "Cứu 5 người trên biển.") == "NEI"


def test_calibration_keeps_order_and_softens():
    row = demo.second_reader.calibrated((.9, .05, .05))
    assert sum(row) == pytest.approx(1) and .7 < row[0] < .9 and row[1] == row[2]
    assert demo.second_reader.calibrated((.2, .3, .5), 1) == pytest.approx([.2, .3, .5])


def test_conflict_and_reader_are_reported(online, monkeypatch):
    monkeypatch.setattr(demo.nli_demo, "predict", lambda c, p, **_: SUP)
    monkeypatch.setattr(demo.second_reader, "predict", lambda c, p: SUP)
    sides = {"b0.vn": "SUPPORTED", "b2.vn": "REFUTED"}
    monkeypatch.setattr(demo, "examine", lambda text, item, *_: (sides.get(item["host"], "NEI"), "", ""))
    row, = demo.check(CLAIM, online=True, progress=lambda *a, **k: None)["claims"]
    assert row["conflict"] is True and row["label"] == "NEI" and "trái nhau" in row["reason"]
    assert row["reader"] == demo.second_reader.META["name"] and sum(row["calibrated"]) == pytest.approx(1)
    assert all(len(s["calibrated"]) == 3 for s in row["sources"])


def test_slow_newspaper_does_not_hold_the_check(tmp_path, monkeypatch):
    from os import utime
    from threading import Event
    from time import monotonic
    old = tmp_path / "chi_muc.sqlite"
    old.touch()
    utime(old, (0, 0))
    release, calls = Event(), []
    monkeypatch.setattr(index, "FILE", old)
    monkeypatch.setattr(index, "update", lambda *a, **k: calls.append(1) or release.wait(20))
    monkeypatch.setattr(web, "REFRESH_WAIT", .05)
    monkeypatch.setattr(web, "_worker", None)
    start = monotonic()
    assert web_refresh() is True and monotonic() - start < 5
    assert web_refresh() is False and calls == [1]      # không mở thêm luồng khi luồng trước chưa xong
    release.set()
    web._worker.join(10)
    assert old.stat().st_mtime > 0 and web_refresh() is False
    # Cập nhật lỗi thì giữ chỉ mục cũ, không làm hỏng lượt kiểm.
    utime(old, (0, 0))
    monkeypatch.setattr(index, "update", lambda *a, **k: 1 / 0)
    assert web_refresh() is True and old.stat().st_mtime == 0


def test_wrapped_or_borrowed_meaning_keeps_the_sentence_whole():
    """H-35, QA vòng 5: tách ra mà vế sau mất phủ định, đổi chủ thể, đổi năm hoặc đổi giải thì không tách."""
    for text in ("Không có chuyện Apple mua lại Netflix, Google thâu tóm hãng TikTok.",
                 "Tin đồn Quang Hải gia nhập Pau FC và Công Phượng ký hợp đồng với Buriram là sai sự thật.",
                 "Điện Kremlin bác tin Nga rút quân khỏi Syria và ông Assad qua đời ở Moskva.",
                 "Bộ Công an khởi tố ông Nguyễn Văn Hùng về tội lừa đảo và nhận hối lộ.",
                 "Cảnh sát Thái Lan bắt giữ người đàn ông sát hại vợ và bỏ trốn sang Campuchia.",
                 "Samsung ra mắt điện thoại gập ba và có màn hình 10 inch.",
                 "Tesla sắp ra mắt robot Optimus và SpaceX phóng tàu Starship lên sao Hỏa.",
                 "Xuất khẩu gạo của Thái Lan giảm 10%, Việt Nam tăng 5%.",
                 "Chelsea vô địch Conference League 2025, PSG thắng Inter Milan 5-0.",
                 "Ông Trump đắc cử năm 2024 và ông JD Vance là Phó Tổng thống."):
        assert ideas(text) == [text]
    # Cơ quan tố tụng làm hai việc thì vẫn tách.
    assert ideas("Công an Hà Nội bắt giữ 5 người và thu giữ 20 kg ma túy.")[1] == "Công an Hà Nội thu giữ 20 kg ma túy."
    # Việc khác loại không nhận năm của vế trước.
    assert ideas("Facebook ra mắt năm 2004 và Mark Zuckerberg mua lại Instagram.")[1] == "Mark Zuckerberg mua lại Instagram."


def test_common_compound_sentences_are_split():
    for text, later in {
            "Ronaldo khoác áo Al Nassr, còn Messi khoác áo Inter Miami.": "Messi khoác áo Inter Miami.",
            "VinFast không mở nhà máy tại Đức và Tesla không bán xe tại Việt Nam.": "Tesla không bán xe tại Việt Nam.",
            "Việt Nam có 34 tỉnh, thành phố và không còn cấp huyện.": "Việt Nam không còn cấp huyện.",
            "Trái đất quay quanh Mặt trời và Mặt trăng quay quanh Trái đất.": "Mặt trăng quay quanh Trái đất.",
            "Học sinh được miễn học phí và giáo viên được tăng lương.": "Giáo viên được tăng lương.",
            "Cầu Mỹ Thuận 2 khánh thành năm 2023 và cầu Rạch Miễu 2 khánh thành năm 2025.": "Cầu Rạch Miễu 2 khánh thành năm 2025."}.items():
        assert len(ideas(text)) == 2 and ideas(text)[1] == later


SURE_REF = (.01, .98, .01)


@pytest.mark.parametrize("claim,passage,date,label", [
    # Trước giải, dù có chữ "vô địch", chưa cho biết ai thắng.
    ("Philippines vô địch bóng đá nữ SEA Games 33.", "Philippines là ứng viên vô địch bóng đá nữ SEA Games 33 cùng Việt Nam.", "2025-11-22", "NEI"),
    ("Philippines vô địch bóng đá nữ SEA Games 33.", "Tuyển nữ Việt Nam giành huy chương vàng bóng đá nữ SEA Games 33 sau khi thắng Philippines.", "2025-12-17", "REFUTED"),
    # Vô địch giải khác.
    ("Jannik Sinner vô địch Wimbledon 2025.", "Jannik Sinner vô địch Australian Open 2025.", "2025-01-26", "NEI"),
    # Tên một từ đứng đầu câu vẫn là tên.
    ("Facebook ra mắt năm 2004.", "Nam diễn viên Yoo Ah In ra mắt vào năm 2004.", "2023-01-01", "NEI"),
    # Bài đăng lúc khác hẳn mốc trong câu.
    ("Động đất mạnh 8,8 độ xảy ra ngoài khơi Kamchatka của Nga tháng 7/2025.", "Nga: Hai trận động đất độ mạnh 6,2 xảy ra ngoài khơi Kamchatka.", "2025-11-03", "NEI"),
    # Số thương vong của bài đăng sớm.
    ("Bão Yagi làm 300 người chết.", "Bão Yagi đổ bộ khiến 58 người chết, 752 người bị thương.", "2024-09-09", "NEI"),
    # Hai mô hình cùng chắc, đoạn thiếu đúng cái tên bị nói sai.
    ("Vịnh Hạ Long thuộc tỉnh Nghệ An.", "Vịnh Hạ Long và Cửa Lục là hai vùng nước thuộc tỉnh Quảng Ninh.", "2025-05-05", "REFUTED"),
    # Bão đi qua nhiều nơi nên nơi khác không phải là trái.
    ("Bão Yagi đổ bộ vào miền Bắc Việt Nam.", "Siêu bão Yagi đổ bộ miền Nam Trung Quốc.", "2024-09-06", "NEI"),
])
def test_refutation_needs_the_same_thing(claim, passage, date, label):
    item = dict(passage=passage, similarity=.8, date=date, title="")
    assert rule.judge(claim, item, SURE_REF, SURE_REF) == label


def test_more_papers_do_not_outvote_the_other_side():
    """H-36 bỏ luật đa số của H-35: số bài không phải số xác nhận độc lập."""
    def said(host, verdict, day="2025-06-04", similarity=.8):
        return dict(host=host, verdict=verdict, date=day, similarity=similarity, probabilities=[1, 0, 0])
    yes = [said(h, "SUPPORTED") for h in "abc"]
    assert rule.weigh([*yes, said("d", "REFUTED")]) == "CONFLICT"
    assert rule.weigh(yes) == "SUPPORTED"
    assert rule.weigh([*yes[:2], said("d", "REFUTED")]) == "CONFLICT"
    # Trong một báo, đoạn sát câu nhất nói thay báo đó.
    assert rule.weigh([said("a", "SUPPORTED", similarity=1.), said("a", "REFUTED", similarity=.7)]) == "SUPPORTED"
    assert rule.weigh([]) == "NEI"


def test_new_connectors_and_verbs_split_only_real_pairs():
    for text, later in {
            "Tây Ban Nha vô địch World Cup 2026 còn Anh giành hạng ba.": "Anh giành hạng ba tại World Cup 2026.",
            "Nhật Bản vô địch U23 châu Á 2026 còn U23 Việt Nam về nhì.": "U23 Việt Nam về nhì tại U23 châu Á 2026.",
            "Bão số 3 gây mưa lớn ở miền Bắc và làm 10 người chết.": "Bão số 3 làm 10 người chết.",
            "Giá vàng miếng SJC vượt 100 triệu đồng năm 2025 rồi giảm xuống dưới 50 triệu đồng cuối năm.": "Giá vàng miếng SJC giảm xuống dưới 50 triệu đồng cuối năm."}.items():
        assert ideas(text)[1:] == [later]
    for text in ("Ăn xong rồi mới được đi chơi.", "Mỹ rút quân, tạo cơ hội cho Nga và Trung Quốc gây ảnh hưởng lên khu vực."):
        assert ideas(text) == [text]


@pytest.mark.parametrize("claim,passage,date,scores,label", [
    # Nghiệm thu lần bốn. Mua cổ phần không phải mua lại công ty.
    ("Nvidia mua lại Intel.", "Nvidia mua 5 tỷ USD cổ phần Intel theo thỏa thuận đã ký kết", "2025-12-30", "S", "NEI"),
    ("Grab mua lại Uber Đông Nam Á.", "Grab mua lại toàn bộ hoạt động của Uber Đông Nam Á, đổi lại Uber nhận cổ phần.", "2018-03-26", "S", "SUPPORTED"),
    # Nhất về mặt khác.
    ("Nvidia là hãng sản xuất chip lớn nhất thế giới.", "Nvidia trở thành nhà sản xuất chip có giá trị nhất thế giới.", "2023-08-23", "S", "NEI"),
    ("TSMC là hãng sản xuất chip lớn nhất thế giới.", "TSMC là hãng sản xuất chip lớn nhất thế giới hiện nay.", "2024-08-23", "S", "SUPPORTED"),
    # "A thua B ở chung kết" nghĩa là B vô địch.
    ("Philippines vô địch bóng đá nữ SEA Games 33.", "Việt Nam thua Philippines 5-6 trên loạt đá luân lưu, trận chung kết bóng đá nữ SEA Games 33.", "2025-12-17", "R", "NEI"),
    ("Việt Nam vô địch bóng đá nữ SEA Games 33.", "Việt Nam thua Philippines 5-6 trên loạt đá luân lưu, trận chung kết bóng đá nữ SEA Games 33.", "2025-12-17", "S", "NEI"),
    ("Việt Nam vô địch bóng đá nữ SEA Games 33.", "Việt Nam thua Philippines 5-6 trên loạt đá luân lưu, trận chung kết bóng đá nữ SEA Games 33.", "2025-12-17", "R", "REFUTED"),
    # Thắng một vòng giữa giải chưa phải vô địch.
    ("Novak Djokovic vô địch US Open 2025.", "Novak Djokovic vượt qua Zachary Svajda ở vòng 2 US Open 2025.", "2025-08-28", "S", "NEI"),
    ("Novak Djokovic vô địch US Open 2025.", "Novak Djokovic vô địch US Open 2025 sau ba ván đấu.", "2025-09-08", "S", "SUPPORTED"),
    # Giải nhiều nội dung có nhiều nhà vô địch.
    ("Aryna Sabalenka vô địch US Open 2025.", "Carlos Alcaraz vô địch US Open 2025 sau khi thắng Sinner.", "2025-09-08", "R", "NEI"),
    ("Alexander Zverev vô địch đơn nam US Open 2025.", "Carlos Alcaraz vô địch đơn nam US Open 2025 sau khi thắng Sinner.", "2025-09-08", "R", "REFUTED"),
    # Chưa có kết quả thì không bác bỏ được.
    ("Hoa hậu Hoàn vũ 2026 là người Thái Lan.", "Hoa hậu Hoàn vũ 2026 đang diễn ra với các người đẹp Pháp, Colombia và Thái Lan.", "2026-11-20", "R", "NEI"),
    ("Hoa hậu Thùy Tiên được tòa tuyên trắng án.", "Trước khi tòa tuyên án, Hoa hậu Thùy Tiên nói rất hối hận.", "2025-11-19", "R", "NEI"),
    ("Hoa hậu Thùy Tiên được tòa tuyên trắng án.", "Hoa hậu Thùy Tiên bị tuyên phạt 2 năm tù.", "2025-11-20", "R", "REFUTED"),
    # Nghiệm thu lần năm. Ứng phó với bão không phải là bão đổ bộ.
    ("Siêu bão Ragasa đổ bộ vào Hà Nội tháng 9/2025.", "Hà Nội chủ động ứng phó với siêu bão Ragasa.", "2025-09-24", "S", "NEI"),
    ("Siêu bão Ragasa đổ bộ vào Quảng Đông.", "Siêu bão Ragasa đã vào đất liền tỉnh Quảng Đông.", "2025-09-24", "S", "SUPPORTED"),
    # Đội khác giành vé không trái với câu, nói đúng đội đó mất vé thì trái.
    ("Đội tuyển Haiti giành vé dự World Cup 2026.", "Ghana giành vé dự World Cup 2026, trở thành đội tuyển thứ 21 góp mặt.", "2025-10-13", "R", "NEI"),
    ("Đội tuyển Haiti giành vé dự World Cup 2026.", "Đội tuyển Haiti thua trận cuối và mất vé dự World Cup 2026.", "2025-11-19", "R", "REFUTED"),
    # Nước nhập nhiều nhất không nói gì về nước xuất, dự báo không bác bỏ việc đã xảy ra, mùa sau không phải mùa này.
    ("Việt Nam là nước xuất khẩu gạo lớn nhất thế giới.", "Philippines nhập khẩu gạo lớn nhất thế giới, 80% từ Việt Nam.", "2024-11-01", "R", "NEI"),
    ("Bão Yagi đổ bộ Quảng Ninh.", "Dự kiến bão Yagi sẽ đổ bộ đảo Hải Nam và Quảng Đông chiều nay.", "2024-09-06", "R", "NEI"),
    ("Real Madrid vô địch Cúp Nhà vua Tây Ban Nha năm 2025.", "Real Madrid thua sốc, bị loại khỏi Cúp Nhà vua Tây Ban Nha.", "2026-01-15", "R", "NEI"),
    # Tên có số, và "vượt mục tiêu" là kết quả.
    ("Xăng E10 được bán thay xăng RON95.", "Từ hôm nay xăng E10 được bán trên toàn quốc thay xăng RON95.", "2026-06-01", "S", "SUPPORTED"),
    ("VinFast bán 97.000 ô tô.", "VinFast đã bán 97.000 ô tô, vượt 20% mục tiêu.", "2025-01-10", "S", "SUPPORTED"),
])
def test_acceptance_four_causes(claim, passage, date, scores, label):
    item = dict(passage=passage, similarity=.9, date=date, title="")
    points = {"S": SUP, "R": SURE_REF}[scores]
    assert rule.judge(claim, item, points, points) == label


def live(monkeypatch, passages, scores):
    """Chạy đủ luồng trực tuyến của kiem_tin.check với đoạn báo và điểm cho sẵn."""
    seen = []
    def find(wanted, own):
        seen.extend(i for part in wanted.values() for i in part)
        rows = lambda: [dict(host=f"b{n}.vn", url=f"https://b{n}.vn/1", title="", date=d, origin="ONLINE", passage=p, similarity=.9)
                        for n, (d, p) in enumerate(passages)]
        return web.Found({t: rows() for t in {*wanted, *(i for part in wanted.values() for i in part)}}, {}, len(passages), "")
    monkeypatch.setattr(kho_bao, "find", lambda *_: None)
    monkeypatch.setattr(web, "refresh", lambda: False)
    monkeypatch.setattr(web, "find", find)
    monkeypatch.setattr(demo.nli_demo, "predict", lambda c, p, **_: scores)
    monkeypatch.setattr(demo.second_reader, "predict", lambda c, p: scores)
    return seen, lambda text: demo.check(text, online=True, progress=lambda *a, **k: None)


def test_online_flow_closes_the_acceptance_faults(monkeypatch):
    """QA5-01, NT5-01, NT5-02 qua đúng luồng người dùng đi."""
    final = "Việt Nam thua Philippines 5-6 trên loạt đá luân lưu, trận chung kết bóng đá nữ SEA Games 33."
    _, check = live(monkeypatch, [("2025-12-17", final)], SURE_REF)
    assert check("Philippines vô địch bóng đá nữ SEA Games 33.")["claims"][0]["label"] == "NEI"
    assert check("Việt Nam vô địch bóng đá nữ SEA Games 33.")["claims"][0]["label"] == "REFUTED"

    stake = "Nvidia mua 5 tỷ USD cổ phần Intel theo thỏa thuận đã ký kết."
    _, check = live(monkeypatch, [("2025-12-30", stake)] * 4, SUP)
    assert check("Nvidia mua lại Intel và trở thành hãng sản xuất chip lớn nhất thế giới.")["claims"][0]["label"] == "NEI"

    # Câu không nêu tên riêng: con số giống nhau ở dự án khác không phải căn cứ, bài về đúng con đường thì được.
    article = ("Đường Hồ Chí Minh có điểm đầu tại Pác Bó, Cao Bằng và điểm cuối tại Đất Mũi, Cà Mau.\n\n"
               "Bộ Xây dựng và Quốc hội đã cho ý kiến về dự án.\n\nQuy mô từ 2 đến 6 làn xe.")
    lanes = lambda out: next(c["label"] for c in out["claims"] if c["text"].startswith("Quy mô"))
    _, check = live(monkeypatch, [("2025-10-18", "Bộ Xây dựng cho biết cầu Tứ Liên có quy mô 6 làn xe, đường dẫn từ 2 đến 6 làn xe.")], SUP)
    assert lanes(check(article)) == "NEI"
    _, check = live(monkeypatch, [("2025-10-18", "Đường Hồ Chí Minh từ Cao Bằng đến Cà Mau có quy mô từ 2 đến 6 làn xe.")], SUP)
    assert lanes(check(article)) == "SUPPORTED"


def test_section_headings_are_not_checked_online(monkeypatch):
    """NT5-03: bước chọn thêm câu khi trực tuyến không nhận lại tiêu đề mục."""
    article = "\n\n".join((
        "Điểm tin hạ tầng và kinh tế", "Cầu Rạch Miễu 2 và đường dẫn",
        "Cầu Rạch Miễu 2 nối Tiền Giang với Bến Tre được khánh thành ngày 19/8/2025.", "Cao tốc Tân Phú - Bảo Lộc giai đoạn 1",
        "Dự án cao tốc Tân Phú - Bảo Lộc đi qua Đồng Nai và Lâm Đồng.", "Ba động lực chính của nền kinh tế",
        "Ngân hàng Nhà nước đã giảm lãi suất điều hành.", "Mạch máu giao thông gắn kết 3 miền", "Chính phủ đã giao Bộ Xây dựng theo dõi.",
        "Cảng hàng không quốc tế Long Thành", "Quốc hội đã yêu cầu báo cáo bổ sung.", "Đường sắt tốc độ cao Lào Cai - Hà Nội - Hải Phòng", "Dự án đã khởi công.", "“Báo động đỏ” tại nhiều dự án", "Ba dự án đang chậm tiến độ."))
    _, check = live(monkeypatch, [("2025-10-18", "Tin khác.")], NEI)
    asked = {c["text"] for c in check(article)["claims"] if c["selected"]}
    assert not asked & {"Cầu Rạch Miễu 2 và đường dẫn", "Cao tốc Tân Phú - Bảo Lộc giai đoạn 1", "Ba động lực chính của nền kinh tế",
                        "Mạch máu giao thông gắn kết 3 miền", "Cảng hàng không quốc tế Long Thành",
                        "Đường sắt tốc độ cao Lào Cai - Hà Nội - Hải Phòng", "“Báo động đỏ” tại nhiều dự án"}
    assert len(asked) >= 6
    # Danh sách câu người dùng dán, không có dấu chấm cuối, vẫn được kiểm.
    asked = {c["text"] for c in check("Nga tấn công Ukraine\n\nNgân hàng Nhà nước đã giảm lãi suất điều hành\n\nViệt Nam vô địch AFF Cup 2024")["claims"] if c["selected"]}
    assert len(asked) >= 2


def test_number_without_subject_needs_the_same_road():
    road = "Đường Vành đai 4 vùng Thủ đô dài hơn 112 km, đi qua Hà Nội, Hưng Yên và Bắc Ninh."
    before = khop.anchors([road, "Quy mô từ 4 đến 8 làn xe."])["Quy mô từ 4 đến 8 làn xe."]
    assert before.head == ("Vành đai 4",)
    assert khop.strayed(before, "Vành đai 3 qua Hà Nội và Bắc Ninh có 4 đến 8 làn xe.", strict=True)
    assert not khop.strayed(before, "Vành đai 4 có 4 đến 8 làn xe.", strict=True)
    # Câu không có số thì chỉ cần nhắc một tên như trước.
    assert not khop.strayed(before, "Người dân Bắc Ninh ủng hộ dự án.")


def test_lone_refutation_yields_to_a_paper_leaning_the_other_way():
    def said(host, verdict, calibrated):
        return dict(host=host, verdict=verdict, similarity=.8, date="2025-11-14", probabilities=[1, 0, 0], calibrated=calibrated)
    no, lean, blank = said("a", "REFUTED", [.1, .8, .1]), said("b", "NEI", [.63, .32, .05]), said("c", "NEI", [.2, .2, .6])
    assert rule.doubted([no, lean]) and not rule.doubted([no, blank])
    assert tangled("Tên lửa New Glenn phóng thành công tháng 11/2025 và tầng đẩy hạ cánh xuống sà lan trên biển.")
    assert not tangled("Elon Musk mua lại TikTok.")
    assert not rule.doubted([no, said("d", "REFUTED", [.1, .8, .1]), lean])


def test_number_after_a_named_project_keeps_that_project():
    for first, claim, wrong, right in (
        ("Dự án đường Vành đai 4 vùng Thủ đô khởi công ngày 25/6/2023.", "Quy mô từ 4 đến 8 làn xe.", "Vành đai 3 có 4 đến 8 làn xe.", "Vành đai 4 có 4 đến 8 làn xe."),
        ("Dự án đường Vành đai 4 vùng Thủ đô đang được thi công.", "Tổng mức đầu tư hơn 85.000 tỷ đồng.", "Dự án ở Đồng Tháp có tổng mức đầu tư 418 tỷ đồng.", "Vành đai 4 cần hơn 85.000 tỷ đồng."),
    ):
        before = khop.anchors([first, claim])[claim]
        assert khop.strayed(before, wrong, strict=True, claim=claim) and not khop.strayed(before, right, strict=True, claim=claim)
    # Không rõ dự án nào thì không đối chiếu. Câu có chủ thể riêng thì vẫn đối chiếu.
    assert khop.strayed((), "Dự án ở Đồng Tháp có tổng mức đầu tư 418 tỷ đồng.", strict=True, claim="Tổng mức đầu tư hơn 85.000 tỷ đồng.")
    assert not khop.strayed((), "Lạm phát năm 2025 là 3,3%.", strict=True, claim="Lạm phát năm 2025 dưới 4%.")


def test_team_result_belongs_to_the_season_just_named():
    claim = "Đội tuyển thắng Thái Lan sau hai lượt trận chung kết."
    before = khop.anchors(["Việt Nam vô địch ASEAN Cup 2026.", claim])[claim]
    passage = "Tuyển Việt Nam thắng Thái Lan sau hai lượt trận chung kết."
    assert khop.strayed(before, passage, claim=claim, day="2025-01-03")
    assert not khop.strayed(before, passage, claim=claim, day="2026-08-27")


@pytest.mark.parametrize("claim,passage,other", [
    ("Việt Nam là nước xuất khẩu hồ tiêu lớn nhất thế giới năm 2024.", "Việt Nam giữ vị trí top 3 nước xuất khẩu gạo lớn nhất thế giới.", True),
    ("Việt Nam là nước xuất khẩu hồ tiêu lớn nhất thế giới năm 2024.", "Việt Nam dẫn đầu thế giới về xuất khẩu tiêu.", False),
    ("Việt Nam là nước xuất khẩu gạo lớn nhất thế giới năm 2024.", "Ấn Độ là nước xuất khẩu gạo lớn nhất thế giới.", False),
    ("Việt Nam là nước xuất khẩu cà phê robusta lớn nhất thế giới.", "Brazil là nước xuất khẩu cà phê lớn nhất thế giới.", False),
    ("Việt Nam là nước xuất khẩu cà phê lớn thứ hai thế giới năm 2024.", "Việt Nam xuất khẩu smartphone lớn thứ hai thế giới sau Trung Quốc.", True),
    ("Việt Nam là nước xuất khẩu cà phê lớn thứ hai thế giới năm 2024.", "Giá cà phê tăng vì Việt Nam là nước xuất khẩu robusta lớn nhất thế giới.", True),
    ("Việt Nam là nước xuất khẩu gạo lớn thứ mười thế giới.", "Việt Nam là nước xuất khẩu gạo lớn thứ ba thế giới.", False),
])
def test_top_exporter_of_other_goods(claim, passage, other):
    assert khop.other_goods(claim, passage) is other


@pytest.mark.parametrize("claim,passage,silent", [
    ("Tuyển Việt Nam thua Indonesia ở vòng loại World Cup 2026.", "Lúc 20h30 hôm nay 21-3, tuyển Việt Nam sẽ chạm trán Indonesia ở vòng loại World Cup 2026.", True),
    ("Tuyển Việt Nam thua Indonesia ở vòng loại World Cup 2026.", "Thất bại ở lượt đi đẩy Đội tuyển Việt Nam vào thế khó và buộc phải giành chiến thắng trong cuộc tái đấu Indonesia.", True),
    ("Tuyển Việt Nam thua Indonesia ở vòng loại World Cup 2026.", "Tuyển Việt Nam đánh bại Indonesia ở vòng loại World Cup 2026.", False),
    ("Tuyển Việt Nam thắng Indonesia ở vòng loại World Cup 2026.", "Tuyển Việt Nam thất bại trước Indonesia ở vòng loại World Cup 2026.", False),
    ("Tuyển Việt Nam thắng Indonesia ở vòng loại World Cup 2026.", "Thất bại ở lượt đi đẩy Đội tuyển Việt Nam vào thế khó.", False),
    ("Tuyển Việt Nam thắng Malaysia ở vòng loại Asian Cup 2027.", "Tại vòng loại Asian Cup 2027, Malaysia bị xử thua 0-3 ở hai trận gặp Nepal và Việt Nam.", True),
    ("Inter Milan thắng PSG ở chung kết Champions League 2025.", "Inter Milan đã thất bại 0-5 trước PSG trong trận chung kết.", False),
    ("Argentina đánh bại Tây Ban Nha trong trận chung kết.", "Thất bại của Argentina trước Tây Ban Nha gây ra bạo loạn.", False),
    ("Bà Kamala Harris thắng ông Donald Trump trong cuộc bầu cử tổng thống Mỹ 2024.", "Bà Kamala Harris đang có lợi thế trước ông Donald Trump.", True),
    ("Tuyển Việt Nam thắng Thái Lan ở lượt đi.", "Tuyển Việt Nam hòa Thái Lan 1-1 ở lượt đi.", False),
])
def test_match_result_needs_a_told_result(claim, passage, silent):
    assert khop.no_outcome(claim, passage) is silent


def test_team_season_from_qualifiers():
    claim = "Đội tuyển vô địch sau khi thắng Thái Lan ở chung kết lượt về."
    assert khop.anchors(["Việt Nam dự vòng loại World Cup 2026.", claim])[claim].season == "2026"


@pytest.mark.parametrize("claim,passage,empty", [
    # Việc khác của cùng nhân vật không trái với câu.
    ("Tổng thống Hàn Quốc Yoon Suk Yeol bị phế truất năm 2025.", "Tổng thống Hàn Quốc Yoon Suk Yeol bị truy tố.", True),
    ("Ông Lee Jae-myung đắc cử Tổng thống Hàn Quốc.", "Ông Lee Jae Myung tuyên thệ nhậm chức Tổng thống Hàn Quốc.", True),
    ("Mỹ bắt giữ Tổng thống Venezuela Nicolas Maduro.", "Thụy Sĩ phong tỏa tài sản của Tổng thống Venezuela Nicolas Maduro.", True),
    ("Ông Bashar al-Assad vẫn giữ chức Tổng thống Syria.", "Ông Bashar al-Assad đã từ chức và rời khỏi Syria.", False),
    # Có việc loại trừ, người khác giữ vai trò, nơi khác, con số khác thì vẫn bác bỏ được.
    ("Real Madrid vô địch Cúp Nhà vua.", "Real Madrid bị loại khỏi Cúp Nhà vua.", False),
    ("Quốc hội bác bỏ chủ trương đầu tư đường sắt.", "Quốc hội đã thông qua chủ trương đầu tư đường sắt.", False),
    ("Olympic 2028 sẽ diễn ra tại Tokyo.", "Sau Tokyo 2020, Olympic 2028 được trao cho Los Angeles.", False),
    ("Ông Trump là Thủ tướng Canada.", "Ông Mark Carney là Thủ tướng Canada.", False),
    ("Bà Le Pen được tuyên trắng án.", "Bà Le Pen bị tuyên án 4 năm tù.", False),
])
def test_refutation_needs_grounds(claim, passage, empty):
    assert khop.no_grounds(claim, passage) is empty


@pytest.mark.parametrize("guard,claim,passage,blocked", [
    ("one_of_many", "Trường A đứng đầu thế giới về y khoa.", "Trường A là một trong những trường hàng đầu thế giới về y khoa.", True),
    ("one_of_many", "Trường A đứng đầu thế giới về y khoa.", "Trường A đứng đầu thế giới về y khoa và là một trong những trường lâu đời.", False),
    ("other_initials", "Ông N.V.A bị bắt vì lừa đảo.", "Ông N.V.B bị bắt vì lừa đảo.", True),
    ("other_initials", "Ông N.V.A bị bắt vì lừa đảo.", "Công an bắt ông N.V.A.", False),
    ("other_speaker", "Giám đốc bệnh viện cho biết 20 người nhập viện.", "Một người dân cho biết 20 người nhập viện.", True),
    ("other_speaker", "Giám đốc bệnh viện cho biết 20 người nhập viện.", "Theo giám đốc bệnh viện, ông cho biết 20 người nhập viện.", False),
    ("opinion_only", "Nước A phá đường ống của nước B.", "Một nhà báo cho rằng nước A phá đường ống. Nước A chưa bình luận gì.", True),
    ("opinion_only", "Nước A phá đường ống của nước B.", "Nước A thừa nhận đã phá đường ống của nước B.", False),
    ("conditional", "Nhà đầu tư đã hoàn tất thủ tục.", "Lương chỉ cải thiện khi nhà đầu tư hoàn tất thủ tục.", True),
    ("conditional", "Giáo hoàng qua đời tháng 4.", "Giáo hoàng qua đời chỉ một ngày sau khi xuất hiện trước công chúng.", False),
    ("undecided", "Đội tuyển Anh vô địch Euro 2024.", "Tuyển Anh lên kế hoạch diễu hành ăn mừng vô địch EURO 2024.", True),
])
def test_support_needs_the_same_claim(guard, claim, passage, blocked):
    assert getattr(khop, guard)(claim, passage) is blocked


def test_current_office_needs_a_recent_article():
    claim, today = "Ông A hiện là Chủ tịch công ty B.", date(2026, 12, 26)
    assert khop.outdated(claim, "2025-04-22", today) and not khop.outdated(claim, "2026-08-01", today)
    assert not khop.outdated("Ông A làm Chủ tịch công ty B từ năm 2020.", "2020-05-01", today)


@pytest.mark.parametrize("guard,claim,passage,blocked", [
    ("same_successor", "Bà Lan làm Thủ tướng nước A, thay ông Bình.", "Bà Lan nhậm chức. Ông Bình, người tiền nhiệm của bà Lan, giữ ghế Bộ trưởng.", True),
    ("same_successor", "Hồng y Prevost trở thành Giáo hoàng Leo XIV, kế vị Giáo hoàng Francis.", "Hồng y Prevost được bầu làm người kế vị Thánh Phêrô và trở thành Giáo hoàng.", True),
    ("same_successor", "Ông Scholz kế nhiệm ông Merz làm Thủ tướng Đức.", "Ông Merz nhậm chức Thủ tướng Đức, kế nhiệm ông Scholz.", False),
    ("same_successor", "Ông Carney kế nhiệm ông Harper làm Thủ tướng Canada.", "Ông Carney kế nhiệm ông Trudeau làm Thủ tướng Canada.", False),
    ("other_house", "Hạ viện Mỹ thông qua dự luật.", "Thượng viện Mỹ thông qua dự luật.", True),
    ("other_house", "Hạ viện Mỹ thông qua dự luật.", "Hạ viện Mỹ bác dự luật mà Thượng viện đã thông qua.", False),
    ("no_outcome", "Tuyển nữ Anh thắng Tây Ban Nha ở chung kết Euro nữ.", "Đánh bại Đức, Tây Ban Nha tiến vào chung kết Euro nữ chạm trán tuyển nữ Anh.", True),
    ("no_outcome", "Tuyển nữ Anh thắng Tây Ban Nha ở chung kết Euro nữ.", "Tây Ban Nha đánh bại Anh ở chung kết Euro nữ.", False),
    ("won_instead", "PSG dừng bước ở bán kết Club World Cup.", "PSG 'nhấn chìm' Real Madrid ở bán kết Club World Cup.", True),
    ("won_instead", "Real Madrid dừng bước ở bán kết Club World Cup.", "PSG 'nhấn chìm' Real Madrid ở bán kết Club World Cup.", False),
    ("act_missing", "Tuyến metro số 9 đã đưa vào khai thác.", "Dự án metro số 9 dự tính sử dụng vốn đầu tư công.", True),
    ("act_missing", "Tuyến metro số 9 đã đưa vào khai thác.", "Metro số 9 chính thức vận hành từ sáng nay.", False),
])
def test_related_event_is_not_the_claim(guard, claim, passage, blocked):
    assert getattr(khop, guard)(claim, passage) is blocked


def test_tavily_can_be_paused_without_losing_the_key(monkeypatch, tmp_path):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-thu-nghiem")
    monkeypatch.setattr(tim_tavily, "PAUSED", tmp_path / "tavily_tat")
    assert tim_tavily._key() == "tvly-thu-nghiem"
    tim_tavily.PAUSED.touch()
    assert tim_tavily._key() is None and asyncio.run(tim_tavily.search("câu")) == ([], None)


@pytest.mark.parametrize("guard,claim,passage,blocked", [
    ("act_missing", "Tuyến đường sắt A bắt đầu đón khách từ năm 2025.", "Lễ khởi công tuyến đường sắt A diễn ra năm 2025.", True),
    ("act_missing", "Tuyến metro số 2 đã đưa vào khai thác.", "Tuyến metro số 2 dự kiến đưa vào khai thác năm 2030.", True),
    ("act_missing", "Tuyến metro số 1 bắt đầu đón khách.", "Metro số 1 phục vụ 150.000 lượt khách trong ngày đầu.", False),
    ("act_missing", "Tuyến metro số 9 đã thông xe năm 2025.", "Tuyến metro số 9 hình thành nhằm đáp ứng nhu cầu vận tải hành khách.", True),
    ("act_missing", "Cầu B thông xe ngày 19/8/2025.", "Ngày 19.8 tới, cầu B sẽ thông xe.", False),
    ("act_missing", "Cầu B thông xe ngày 19/8/2025.", "Cầu B lùi ngày, sẽ thông xe sau 19.8.", True),
    ("act_missing", "Cầu A khởi công năm 2025.", "Cầu A được triển khai lập dự án đầu tư năm 2025.", True),
    ("act_missing", "Ông B bị bắt giữ tháng 3/2025.", "Ông B bị dẫn giải về trụ sở công an tháng 3/2025.", False),
    ("other_house", "Hạ viện Mỹ bác dự luật X.", "Hạ viện Mỹ thông qua dự luật X, sau khi Thượng viện thông qua tháng trước.", False),
    ("other_house", "Hạ viện Mỹ thông qua dự luật X.", "Dự luật X thất bại ở Hạ viện dù Thượng viện đã thông qua.", False),
    ("same_successor", "Ông Starmer thay ông Rishi Sunak làm Thủ tướng Anh.", "Ông Starmer trở thành Thủ tướng Anh, người tiền nhiệm là ông Rishi Sunak.", True),
    ("no_grounds", "Lễ hội Oktoberfest 2025 bị hủy.", "Lễ hội Oktoberfest 2025 khép lại với 6,5 triệu lượt khách.", False),
    ("no_grounds", "Ông An bị phế truất năm 2025.", "Ông An vẫn điều hành chính phủ cuối năm 2025.", False),
    ("conditional", "Lương tối thiểu tăng từ ngày 1/1/2026.", "Lương tối thiểu tăng từ ngày 1/1/2026 và chỉ áp dụng khi người lao động có hợp đồng.", False),
    ("lower_place", "Trường Bách khoa đứng đầu châu Á trong bảng xếp hạng QS 2026.", "Theo bảng xếp hạng QS 2026, trường Bách khoa ở vị trí thứ 158 châu Á.", True),
    ("lower_place", "Trường Bách khoa đứng đầu châu Á trong bảng xếp hạng QS 2026.", "Theo bảng xếp hạng THE 2026, trường Bách khoa ở vị trí thứ 158 châu Á.", False),
])
def test_guards_found_too_tight_or_too_loose(guard, claim, passage, blocked):
    assert getattr(khop, guard)(claim, passage) is blocked


def test_project_still_ahead_refutes_open_claim():
    claim, plan = "Đường Vành đai 4 đã thông xe năm 2025.", "Đường Vành đai 4 đặt mục tiêu thông toàn tuyến trong tháng 10/2027."
    assert khop.still_ahead(claim, plan, "2026-12-16")
    assert not khop.still_ahead(claim, plan, "2024-03-01")        # kế hoạch cũ có thể đã xong sớm
    assert not khop.still_ahead(claim, "Đoạn 2 của đường Vành đai 4 dự kiến thông xe năm 2027.", "2026-12-16")
    assert not khop.still_ahead("Đường Vành đai 4 sẽ thông xe năm 2025.", plan, "2026-12-16")


def test_pageants_are_not_mixed():
    claim = "Miss Universe 2025 diễn ra tại Việt Nam và người đẹp Thái Lan đăng quang."
    assert khop.other_pageant(claim, "Người đẹp Thái Lan đăng quang Miss World 2025.")
    assert not khop.other_pageant(claim, "Hoa hậu Hoàn vũ 2025 tổ chức tại Thái Lan.")
    assert not khop.other_pageant(claim, "Người đẹp Thái Lan từng dự Miss World, nay thi Miss Universe.")


def test_opened_project_is_refuted_only_by_another_date():
    claim = "Tuyến metro số 1 chính thức đón khách cuối năm 2024."
    assert khop.may_be_open(claim, "Tuyến metro số 1 sẽ đi vào hoạt động chính thức ngày 22/12.", "2024-12-19")
    assert khop.may_be_open(claim, "Tuyến metro số 1 chính thức được khai thác từ ngày 22/12.", "2024-12-24")
    assert not khop.may_be_open("Cầu Rạch Miễu 2 được khánh thành tháng 8/2022.", "Cầu Rạch Miễu 2 khánh thành ngày 19/8/2025.", "2025-08-19")
    assert not khop.may_be_open(claim, "Tuyến metro số 1 lại lùi ngày khai thác.", "2024-12-19")


@pytest.mark.parametrize("claim,parts", [
    ("Bayern Munich vô địch Bundesliga mùa 2024-2025 còn Leverkusen về nhì.",
     ["Bayern Munich vô địch Bundesliga mùa 2024-2025.", "Leverkusen về nhì tại Bundesliga mùa 2024-2025."]),
    ("Nhật Bản và Hàn Quốc đàm phán tại Seoul tháng 3/2025 và đồng ý giảm thuế.",
     ["Nhật Bản và Hàn Quốc đàm phán tại Seoul tháng 3/2025.", "Nhật Bản và Hàn Quốc đồng ý giảm thuế."]),
    ("Ấn Độ không kích Pakistan tháng 5/2025 và hai nước ngừng bắn ngày 10/5/2025.",
     ["Ấn Độ không kích Pakistan tháng 5/2025.", "Ấn Độ và Pakistan ngừng bắn ngày 10/5/2025."]),
    ("Cầu Tứ Liên khởi công tháng 5/2025 và dự kiến hoàn thành năm 2027.",
     ["Cầu Tứ Liên khởi công tháng 5/2025.", "Cầu Tứ Liên dự kiến hoàn thành năm 2027."]),
    # Vế thiếu tên giải, "hai nước" không rõ là ai, hai bên cùng làm một việc: giữ nguyên.
    ("Crystal Palace thua Liverpool ở Siêu cúp Anh 2025 và Liverpool nâng cúp.", None),
    ("Thủ tướng công bố kế hoạch năm 2025 và hai nước ngừng bắn.", None),
    ("Mỹ và Trung Quốc đàm phán tại Geneva tháng 5/2025.", None),
])
def test_joint_subjects_and_short_clauses(claim, parts):
    assert ideas(claim) == (parts or [claim])


@pytest.mark.parametrize("passage,blocked", [
    ("Từ mùa giải 2025, Hamilton đầu quân cho Ferrari. Anh giữ kỷ lục 7 lần vô địch F1.", True),
    ("Hamilton thắng chặng mở màn mùa 2025 và dẫn đầu cuộc đua vô địch.", True),
    ("Hamilton lần thứ tám vô địch F1 sau chặng cuối mùa 2025.", False),
    ("Hamilton đăng quang mùa giải F1 2025.", False),
])
def test_past_titles_do_not_support_this_season(passage, blocked):
    assert khop.no_title("Lewis Hamilton vô địch giải đua xe F1 mùa 2025.", passage) is blocked
