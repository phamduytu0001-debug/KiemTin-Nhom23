"""H-29. Tìm báo khi người dùng bật tra cứu trực tuyến.

Chọn địa chỉ bằng chỉ mục trên máy, tải các bài đứng đầu rồi chọn đoạn liên quan nhất của từng bài.
Trang báo chỉ nhận yêu cầu mở bài, không nhận câu của người dùng. Tavily nhận câu cần tìm khi máy có khóa.
Wikipedia nhận từ khóa của câu khi báo không có bài phù hợp. Bài tải về chỉ giữ trong bộ nhớ, không ghi ra đĩa.
"""
import asyncio
from collections import OrderedDict, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import partial
from itertools import zip_longest
import re
from threading import Lock, Thread
from time import monotonic
from unicodedata import normalize
from urllib.parse import quote, urlsplit

import httpx

from . import chi_muc_bao, khop_tin, kho_bao, nguon_tin, tham_dinh, tim_tavily
from .chi_muc_bao import AGENT, STOP, plain
from .nguon_html import fetch_public, valid_url
from .truy_hoi import url_key

PAGES = 12           # số bài tải cho mỗi câu, tính riêng cho chỉ mục và cho Tavily
PAGES_MANY = 6       # khi kiểm nhiều câu một lượt
FEW = 3
PER_PAPER = 3
ASK = 8              # số lượt hỏi Tavily tối đa mỗi lần kiểm chứng
AGAIN = 8            # số bài đọc thêm cho mỗi câu ở vòng tìm thứ hai
ENOUGH = .75         # độ liên quan để khỏi tìm vòng hai, bằng mức được phép kết luận
NEAR = .25           # mức tối thiểu để hiện một bài là bài gần nhất
BODY = .75           # thân bài phải sát mệnh đề đến mức này mới được đọc thêm cùng tựa bài
PER_PAGE = 2         # số đoạn đọc trong mỗi báo
NEAREST = 3          # số bài gần nhất hiện khi chưa đủ liên quan
SOURCES = 5          # số nguồn giữ lại cho mỗi câu
PAGE_SECONDS = 8
CONNECT_SECONDS = 4
REST_SECONDS = 60    # báo không trả lời thì tạm bỏ qua. Để lâu hơn thì một lúc nghẽn mạng làm mất báo đó suốt nhiều lượt kiểm (H-38)
PAUSES = (.4, 1.2, 0)    # giây chờ trước khi thử lại. Hỏi hai mươi tên miền cùng lúc thì vài lần tra tên bị rớt, vài trăm mili giây sau lại được
PER_HOST = 2         # số yêu cầu cùng lúc cho mỗi báo
KEEP_SECONDS = 1800
REFRESH = timedelta(hours=3)
REFRESH_WAIT = 8         # giây một lượt kiểm chờ cập nhật chỉ mục
_worker = None
WIKI = "https://vi.wikipedia.org/w/api.php"
_lock = Lock()
_pages = OrderedDict()
_robots = {}
_down = {}


def visible(text):
    """Bỏ ký tự không nhìn thấy mà trang báo chèn giữa chữ, như "Hoa \u200bhậu". Để lại thì luật và mô hình đều đọc sai từ."""
    return re.sub("[\u200b-\u200d\u2060\ufeff\u00ad]", "", text)


@dataclass(frozen=True)
class Page:
    url: str
    host: str
    title: str
    date: str | None
    text: str
    kind: str = "NEWS"


def _rule(path):
    end = path.endswith("$")
    return re.compile(".*".join(map(re.escape, path.rstrip("$").split("*"))) + ("$" if end else ""))


def robots_allow(text, path):
    """Nhóm User-agent: * của robots.txt. Quy tắc dài nhất thắng, bằng nhau thì cho phép."""
    rules, agents, body = [], [], False
    for line in text.splitlines():
        key, _, value = line.split("#")[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            if body:
                agents, body = [], False
            agents.append(value.lower())
        elif key in ("allow", "disallow"):
            body = True
            if value and any(a == "*" or a == "kiemtin" for a in agents):
                rules.append((len(value), key == "allow", _rule(value)))
    hit = max((r[:2] for r in rules if r[2].match(path)), default=(0, True))
    return hit[1]


async def permitted(url, client):
    """Trang không có robots.txt thì được đọc. Lỗi máy chủ thì không đọc."""
    parts = urlsplit(url)
    host = parts.hostname
    if _down.get(host, 0) > monotonic():
        return False
    if host not in _robots:
        for pause in PAUSES:
            try:
                reply = await client.get(f"https://{host}/robots.txt")
                break
            except httpx.TransportError as error:
                # Hết giờ chờ thì thử lại chỉ kéo dài lượt kiểm.
                if not pause or isinstance(error, httpx.TimeoutException):
                    _down[host] = monotonic() + REST_SECONDS
                    raise
                await asyncio.sleep(pause)
        if reply.status_code >= 500:
            return False
        kind = reply.headers.get("content-type", "")
        _robots[host] = reply.text[:200_000] if reply.status_code == 200 and "html" not in kind else ""
    return robots_allow(_robots[host], parts.path + ("?" + parts.query if parts.query else ""))


def client():
    return httpx.AsyncClient(trust_env=False, timeout=httpx.Timeout(PAGE_SECONDS, connect=CONNECT_SECONDS), follow_redirects=True,
                             headers={"User-Agent": AGENT})


async def _page(url, http, gates):
    with _lock:
        saved = _pages.get(url)
    if saved and monotonic() - saved[0] < KEEP_SECONDS:
        return saved[1]
    page = None
    host = valid_url(url)
    async with gates[host]:
        try:
            async with asyncio.timeout(PAGE_SECONDS):
                if await permitted(url, http):
                    for pause in PAUSES:
                        try:
                            article = await fetch_public(
                                url, authorize=lambda u: urlsplit(u).scheme == "https" and valid_url(u) == host,
                                demo_layout=True)
                            break
                        except ValueError as error:
                            if not pause or str(error) != "FETCH_NETWORK_ERROR":
                                raise
                            await asyncio.sleep(pause)
                    day = article.published.date().isoformat() if article.published else None
                    page = Page(article.final_url, host, visible(article.title or host), day, visible(article.text))
        except (OSError, ValueError, TimeoutError, httpx.HTTPError):
            return None
    with _lock:
        _pages[url] = monotonic(), page
        while len(_pages) > 200:
            _pages.popitem(last=False)
    return page


def _candidates(texts, skip, room=None):
    """Lấy lần lượt bài đứng đầu của từng ý rồi đến cả câu, để ý ngắn không bị ý dài lấn át."""
    order = [*texts[1:], texts[0]]
    room = (room or PAGES) + 4 * (len(texts) - 1)
    jobs = []
    for t in order:
        # Câu nêu rõ năm thì bài đăng quanh thời điểm đó đứng trước, bài khác năm cùng chủ đề xếp sau (H-38).
        if window := period(t):
            jobs.append(partial(chi_muc_bao.search, khop_tin.undate(t), since=window[0], until=window[1]))
        jobs.append(partial(chi_muc_bao.search, t))
    with ThreadPoolExecutor(4) as pool:
        lists = [[h for h in found if url_key(h["url"]) not in skip] for found in pool.map(lambda job: job(), jobs)]
    chosen, hosts = {h["url"]: h for t in order for h in official(t) if url_key(h["url"]) not in skip}, defaultdict(int)
    for hit in (h for row in zip_longest(*lists) for h in row if h):
        if hit["url"] not in chosen and hosts[hit["host"]] < PER_PAPER:
            hosts[hit["host"]] += 1
            chosen[hit["url"]] = hit
        if len(chosen) >= room:
            break
    return list(chosen.values())


def neutral(claim):
    """Truy vấn trung lập (S03 mục 4): giữ thực thể, sự kiện, mốc thời gian, bỏ con số đang cần kiểm chứng."""
    claim = text = re.sub(r"(?<![\w.,/-])\d{1,2}\s?[-–]\s?\d{1,2}(?![\w/-])", "", claim)  # tỉ số
    keep = khop_tin.dates(claim)
    for m in reversed(list(khop_tin.NUMBER.finditer(claim))):
        dated = re.search(r"(?:năm|tháng|ngày|quý|mùa|khóa|nghị định|luật|số)\s*$", claim[:m.start()], re.I)
        named = re.search(r"[A-ZĐ][\w-]*\s$", claim[:m.start()]) and not m[3]
        inside = any(m.start() < e and s < m.end() for s, e in keep)
        if not (dated or named or inside or re.fullmatch(r"(?:19|20)\d\d", m[0].strip())):
            text = re.sub(khop_tin.HEDGE.pattern, "", text[:m.start()], flags=re.I) + re.sub(r"^\s*%", " ", text[m.end():])
    return " ".join(text.split())


def period(claim):
    """Khoảng ngày đăng hợp lý khi câu nêu rõ năm. Câu nói về tương lai hoặc nhiều năm thì không giới hạn."""
    months, years = khop_tin.months(claim)
    today = date.today()
    if len(years) != 1 or int(min(years)) > today.year:
        return None
    year = int(min(years))
    month = min(months) if len(months) == 1 else None
    start = date(year, month, 1) if month else date(year, 1, 1)
    last = (date(year, month, 1) + timedelta(days=75)) if month else date(year + 1, 2, 28)
    return (start - timedelta(days=20)).isoformat(), last.isoformat()


def official(claim):
    """Báo cáo của Cục Thống kê cho đúng kỳ, khi câu nêu chỉ tiêu của cả nước. Tựa báo cáo không nhắc chỉ tiêu nên tìm theo chữ của câu không ra (H-38)."""
    months, years = khop_tin.months(claim)
    if not tham_dinh.national(claim) or len(years) != 1:
        return []
    year, quarter = int(min(years)), re.search(r"(?<!\w)quý (IV|I{1,3}|[1-4])(?!\w)", claim, re.I)
    spans = [int(m[1]) for m in re.finditer(r"(?<!\w)(\d{1,2}) tháng(?! tuổi)", claim) if 1 <= int(m[1]) <= 12]
    last = max([*months, *spans]) if months or spans else 3 * {"I": 1, "II": 2, "III": 3, "IV": 4}.get(quarter[1].upper(), int(quarter[1]) if quarter[1].isdigit() else 4) if quarter else 12
    end = date(year + last // 12, last % 12 + 1, 1)
    return chi_muc_bao.search("tình hình kinh tế xã hội", 2, only="www.nso.gov.vn", since=(end - timedelta(days=5)).isoformat(), until=(end + timedelta(days=20)).isoformat())


def _second(text, skip):
    """Bài cho vòng hai: theo mốc thời gian của câu, rồi theo truy vấn trung lập."""
    window, plain_text = period(text), neutral(text)
    lists = [chi_muc_bao.search(text, since=window[0], until=window[1])] if window else []
    if plain_text != text:
        lists.append(chi_muc_bao.search(plain_text))
    lists.append(chi_muc_bao.search(keywords(plain_text)))
    return [h["url"] for row in zip_longest(*lists) for h in row if h and url_key(h["url"]) not in skip]


def keywords(claim):
    return " ".join([w for w in re.findall(r"[\w.,%-]*\w", claim) if plain(w) not in STOP][:12])


async def _wiki(claim, http):
    params = dict(action="query", format="json", generator="search", gsrsearch=keywords(claim), gsrlimit=1,
                  prop="extracts", explaintext=1, exlimit=1, redirects=1)
    try:
        reply = await http.get(WIKI, params=params)
        found = list(reply.json()["query"]["pages"].values())
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        return []
    return [Page("https://vi.wikipedia.org/wiki/" + quote(p["title"].replace(" ", "_")), "vi.wikipedia.org",
                 p["title"], None, normalize("NFC", p["extract"])[:120_000], "WIKI")
            for p in found if p.get("extract")]


def passages(claim, pages, threshold=None):
    """Đoạn liên quan nhất của từng trang, đạt cùng ngưỡng như kho trên máy."""
    return _choose(claim, pages, kho_bao.RELEVANCE if threshold is None else threshold)[0]


def _choose(claim, pages, threshold):
    """(đoạn đạt ngưỡng, đoạn gần nhất chưa đạt). Mỗi báo tối đa PER_PAGE đoạn, bài gần nhất thì mỗi báo một.

    Khi đoạn được chọn chỉ là tựa bài, đọc thêm đoạn sát nhất trong thân bài đó để biết thân bài xác nhận hay nói khác (H-37).
    """
    pages = [p for p in pages if p and p.text]
    if not pages:
        return [], []
    local = kho_bao.Store([dict(url=p.url, host=p.host, text=p.text) for p in pages])
    common = kho_bao.store()
    best = []
    for hit in local.search(claim, limit=60):
        score = common.relevance(claim, hit["passage"])
        if score >= min(NEAR, threshold):
            best.append((score, hit["article"], hit))
    chosen, near, hosts, origins = [], [], defaultdict(int), {}
    best.sort(key=lambda x: (-x[0], x[1]))

    def told(score, number, hit):
        page = pages[number]
        return dict(kind=page.kind, title=page.title, host=page.host, url=page.url, passage=hit["passage"],
                    origin="ONLINE", date=page.date, similarity=round(score, 5),
                    license="CC BY-SA 4.0" if page.kind == "WIKI" else None, _origin=origins[number])

    for score, number, hit in best:
        page = pages[number]
        if hosts[page.host] >= (PER_PAGE if score >= threshold else 1) or score >= threshold and page.host not in hosts and len(hosts) == SOURCES:
            continue
        hosts[page.host] += 1
        if number not in origins:  # đọc dấu hiệu nguồn gốc trên cả bài, không chỉ trên đoạn trích
            origins[number] = nguon_tin.origin(page.text, page.host)
        (chosen if score >= threshold else near).append(told(score, number, hit))
    for item in [i for i in chosen if khop_tin.headline(i)]:
        picked = {i["passage"] for i in chosen}
        more = next(((s, n, h) for s, n, h in best if pages[n].url == item["url"] and s >= BODY and not khop_tin.headline(dict(item, passage=h["passage"]))), None)
        if more and more[2]["passage"] not in picked:
            chosen.append(told(*more))
    return chosen, near[:NEAREST]


async def _more(weak, texts, skip, allowed, wanted, pages, found, near, http, gates, spent):
    """Vòng tìm thứ hai cho câu chưa có đoạn đủ để kết luận. Dùng ngân sách còn lại của lượt."""
    loop = asyncio.get_running_loop()
    queries = [neutral(t) for _, t in weak]
    asks = [q if q != t else keywords(q) for q, (_, t) in zip(queries, weak)][:max(0, ASK - spent)]
    index, answers = await asyncio.gather(
        asyncio.gather(*(loop.run_in_executor(None, _second, t, skip) for _, t in weak)),
        asyncio.gather(*(tim_tavily.search(q) for q in asks)))
    chosen = defaultdict(list)
    for i, (claim, _) in enumerate(weak):
        web = [u for u in (answers[i][0] if i < len(answers) else ()) if allowed(u) and url_key(u) not in skip]
        hosts = defaultdict(int)
        for url in (u for row in zip_longest(web, index[i]) for u in row if u):
            host = urlsplit(url).hostname
            if url not in pages and url not in chosen[claim] and hosts[host] < PER_PAPER and len(chosen[claim]) < AGAIN:
                hosts[host] += 1
                chosen[claim].append(url)
    urls = list(dict.fromkeys(u for more in chosen.values() for u in more))
    if not urls:
        return
    await asyncio.gather(*(permitted("https://" + h + "/", http) for h in {urlsplit(u).hostname for u in urls}),
                         return_exceptions=True)
    pages.update(zip(urls, await asyncio.gather(*(_page(u, http, gates) for u in urls))))
    for claim, more in chosen.items():
        wanted[claim] += more
        read = [p for u in wanted[claim] if (p := pages.get(u)) and url_key(p.url) not in skip]
        near[claim] = []
        for text in texts[claim]:
            found[text], close = _choose(text, read, kho_bao.RELEVANCE)
            near[claim].extend(close)


@dataclass
class Found:
    passages: dict      # câu hoặc ý → các đoạn đủ liên quan
    near: dict          # câu → bài gần nhất khi không đoạn nào đủ liên quan
    pages: int = 0
    note: str | None = None


async def _collect(groups, skip):
    from .url_demo import allowed
    few = len(groups) <= FEW
    room = PAGES if few else PAGES_MANY
    texts = {c: [c, *(i for i in ideas if i != c)] for c, ideas in groups.items()}
    # Câu ghép hỏi theo từng ý, câu đơn hỏi nguyên câu.
    asked = [q for ts in texts.values() for q in (ts[1:] or ts)][:ASK]

    async def index():
        with ThreadPoolExecutor(max_workers=4) as pool:
            loop = asyncio.get_running_loop()
            return await asyncio.gather(*(loop.run_in_executor(pool, _candidates, ts, skip, room) for ts in texts.values()))

    ranked, answers = await asyncio.gather(index(), asyncio.gather(*(tim_tavily.search(q) for q in asked)))
    extra = {q: [u for u in urls if allowed(u) and url_key(u) not in skip] for q, (urls, _) in zip(asked, answers)}
    note = next((problem for _, problem in answers if problem), None)
    wanted = {}
    for claim, hits in zip(texts, ranked):
        lists = [extra[q][:room] for q in texts[claim] if q in extra]
        web = [u for row in zip_longest(*lists) for u in row if u]
        wanted[claim] = list(dict.fromkeys([*web[:room], *(h["url"] for h in hits)]))
    gates = defaultdict(lambda: asyncio.Semaphore(PER_HOST))
    async with client() as http:
        urls = list(dict.fromkeys(u for hits in wanted.values() for u in hits))
        # Đọc robots.txt mỗi báo một lần trước khi tải bài.
        await asyncio.gather(*(permitted("https://" + h + "/", http) for h in {urlsplit(u).hostname for u in urls}),
                             return_exceptions=True)
        pages = dict(zip(urls, await asyncio.gather(*(_page(u, http, gates) for u in urls))))
        found, near = {}, {}
        for claim, hits in wanted.items():
            read = [p for u in hits if (p := pages.get(u)) and url_key(p.url) not in skip]
            for text in texts[claim]:
                found[text], close = _choose(text, read, kho_bao.RELEVANCE)
                near.setdefault(claim, []).extend(close)
        weak = [(c, t) for c, ts in texts.items() for t in (ts[1:] or ts)
                if not any(p["similarity"] >= ENOUGH for p in found[t])][:FEW]
        if weak:
            await _more(weak, texts, skip, allowed, wanted, pages, found, near, http, gates, len(asked))
        missing = [c for c in texts if not any(found[t] for t in texts[c])]
        for claim, more in zip(missing, await asyncio.gather(*(_wiki(c, http) for c in missing))):
            found[claim] = passages(claim, more)
    for claim, rows in near.items():
        best = {}
        for row in sorted(rows, key=lambda r: -r["similarity"]):
            best.setdefault(row["host"], row)
        near[claim] = [] if any(found[t] for t in texts[claim]) else list(best.values())[:NEAREST]
    return Found(found, near, sum(p is not None for p in pages.values()), note)


def _refresh():
    try:
        chi_muc_bao.update(date.today().replace(day=1), pause=0, report=lambda *_: None)
        chi_muc_bao.FILE.touch()
    except Exception:  # Luồng nền. Lỗi thì giữ chỉ mục đang có, lượt sau thử lại.
        pass


def refresh():
    """Lấy thêm bài của tháng này nếu chỉ mục đã cũ. Một báo chậm không được giữ cả lượt kiểm, phần còn lại chạy nền."""
    global _worker
    try:
        stamp = datetime.fromtimestamp(chi_muc_bao.FILE.stat().st_mtime, UTC)
    except OSError:
        return False
    if _worker and _worker.is_alive() or datetime.now(UTC) - stamp < REFRESH:
        return False
    _worker = Thread(target=_refresh, daemon=True)
    _worker.start()
    _worker.join(REFRESH_WAIT)
    return True


def find(groups, own_urls=()):
    """groups là {câu: các ý}. Mỗi câu và mỗi ý có danh sách đoạn riêng."""
    if not groups:
        return Found({}, {})
    return asyncio.run(_collect(groups, {url_key(u) for u in own_urls}))
