"""H-29. Chỉ mục địa chỉ bài báo, lập từ sơ đồ trang mà các báo công bố cho máy đọc.

Chỉ lưu địa chỉ và ngày, không lưu nội dung bài. Tìm bằng từ không dấu trong địa chỉ, nên chạy
trên máy và không gửi câu của người dùng cho dịch vụ tìm kiếm.
"""
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from html import unescape
from pathlib import Path
import re
import sqlite3
from threading import Lock
from unicodedata import normalize
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
FILE = ROOT / "runtime" / "bao" / "chi_muc.sqlite"
AGENT = "KiemTin/1.0 (student fact-check demo)"
# Báo có sơ đồ trang mở. VnExpress không trả sơ đồ trang cho công cụ này, sơ đồ của Người Lao Động trống.
SITES = {
    "www.vietnamplus.vn": "https://www.vietnamplus.vn/sitemap.xml",
    "nhandan.vn": "https://nhandan.vn/sitemap.xml",
    "tienphong.vn": "https://tienphong.vn/sitemaps.xml",
    "dantri.com.vn": "https://dantri.com.vn/sitemap.xml",
    "vietnamnet.vn": "https://vietnamnet.vn/sitemap.xml",
    "tuoitre.vn": "https://tuoitre.vn/sitemaps/index.rss",
    "thanhnien.vn": "https://thanhnien.vn/sitemap.xml",
    "vtv.vn": "https://vtv.vn/sitemap.xml",
    # H-38. Thêm đài, báo của cơ quan nhà nước và báo kinh tế có sơ đồ trang mở.
    "vov.vn": "https://vov.vn/sitemap.xml",
    "baotintuc.vn": "https://baotintuc.vn/sitemap.xml",
    "cand.vn": "https://cand.vn/sitemap.xml",
    "daibieunhandan.vn": "https://daibieunhandan.vn/sitemap.xml",
    "baoquocte.vn": ("https://baoquocte.vn/sitemap-by-year-site-1.xml", "https://baoquocte.vn/sitemap-current-year-site-1.xml"),
    "www.sggp.org.vn": "https://www.sggp.org.vn/sitemap.xml",
    "vneconomy.vn": "https://vneconomy.vn/sitemap.xml",
    "kinhtedothi.vn": "https://kinhtedothi.vn/sitemap.xml",
    # Nơi công bố gốc.
    "www.nso.gov.vn": "https://www.nso.gov.vn/sitemap.xml",
    "bocongan.gov.vn": "https://bocongan.gov.vn/sitemap.xml",
    "mst.gov.vn": "https://mst.gov.vn/sitemap.xml",
    "vff.org.vn": "https://vff.org.vn/sitemap.xml",
}
# Trang không chia sơ đồ theo tháng. Mỗi tệp chứa bài nhiều năm nên lần cập nhật nào cũng đọc lại. None là bài nằm ngay ở tệp gốc.
WHOLE = {
    "vov.vn": re.compile(r"/(?:news-sitemap|sitemap-(?!categories|videos|multimedia)[a-z-]+)\.xml$"),
    "www.nso.gov.vn": re.compile(r"/wp-sitemap-posts-post-\d+\.xml$"),
    "vff.org.vn": re.compile(r"/post-sitemap\d+\.xml$"),
    "bocongan.gov.vn": None,
}
PARTS = (re.compile(r"/news-(?P<y>20\d\d)-(?P<m>\d{1,2})\.xml$"),
         re.compile(r"/article-(?P<y>20\d\d)-(?P<m>\d{1,2})-\d+\.xml$"),
         re.compile(r"/sitemap-article-(?P<m>\d{1,2})-(?P<y>20\d\d)-\d+\.xml$"),
         re.compile(r"/sitemaps-(?P<y>20\d\d)-(?P<m>\d{1,2})-\d+-(?P<d>\d+)\.xml$"),
         re.compile(r"/sitemap-article-(?P<y>20\d\d)-(?P<m>\d\d)(?:-(?P<d>\d\d))?\.xml$"),
         re.compile(r"/sitemap-month-(?P<y>20\d\d)-(?P<m>\d{1,2})\.xml$"))
LOC = re.compile(r"<url>\s*<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]\s]+)[^<]*(?:\]\]>)?\s*</loc>(.*?)</url>", re.S)
CHILD = re.compile(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]\s]+)")
MONTH_IN_PATH = re.compile(r"/(20\d\d)/(\d\d)/")
STAMP = re.compile(r"<(?:news:publication_date|lastmod)>\s*(?:<!\[CDATA\[)?\s*(\d{4}-\d\d-\d\d)")
# Từ quá phổ biến trong địa chỉ bài, không giúp phân biệt bài.
STOP = set("la va cua cho co cac nhung mot trong ngoai tren duoi tai voi duoc bi do de den tu ve khi da dang se "
           "nay kia nhu hay hoac thi ma o ra vao len xuong rang nhieu it rat cung con theo sau truoc".split())
_lock = Lock()


def plain(text):
    text = normalize("NFD", text.casefold().replace("đ", "d"))
    return re.sub(r"[^a-z0-9]+", " ", "".join(c for c in text if not "\u0300" <= c <= "\u036f")).strip()


def slug(url):
    name = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    name = re.sub(r"\.[a-z]+$", "", name)
    return plain(re.sub(r"-(?:post|c\d+a)?\d{5,}$", "", name))


def connect(file=None):
    file = Path(file or FILE)
    file.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(file, timeout=20)
    db.executescript("""CREATE TABLE IF NOT EXISTS bai(id INTEGER PRIMARY KEY, url TEXT UNIQUE NOT NULL,
            host TEXT NOT NULL, ngay TEXT NOT NULL);
        CREATE VIRTUAL TABLE IF NOT EXISTS tu USING fts5(chu, content='', tokenize='ascii');
        CREATE TABLE IF NOT EXISTS phan(url TEXT PRIMARY KEY, luc TEXT NOT NULL, so INTEGER NOT NULL);""")
    return db


def add(db, host, xml, day=None):
    """Thêm các bài mới của một tệp sơ đồ trang. Bỏ địa chỉ của máy chủ khác."""
    count = 0
    for raw, rest in LOC.findall(xml):
        url = unescape(raw)
        words = slug(url)
        if urlsplit(url).hostname != host or urlsplit(url).scheme != "https" or len(words.split()) < 4:
            continue
        stamp = STAMP.search(rest)
        when = stamp[1] if stamp else (day or "")
        # Tháng trong địa chỉ là tháng đăng, còn lastmod có thể là ngày sửa sau đó nhiều năm.
        if (m := MONTH_IN_PATH.search(url)) and not when.startswith(f"{m[1]}-{m[2]}"):
            when = f"{m[1]}-{m[2]}-15"
        row = db.execute("INSERT OR IGNORE INTO bai(url,host,ngay) VALUES(?,?,?)", (url, host, when))
        if row.rowcount:
            db.execute("INSERT INTO tu(rowid,chu) VALUES(?,?)", (row.lastrowid, words))
            count += 1
    return count


def parts(xml, since):
    """Các tệp con chứa bài từ tháng since, kèm ngày cuối ước tính của tệp."""
    found = {}
    for url in map(unescape, CHILD.findall(xml)):
        for pattern in PARTS:
            m = pattern.search(url)
            if not m:
                continue
            year, month = int(m["y"]), int(m["m"])
            if (year, month) >= (since.year, since.month):
                following = date(year + month // 12, month % 12 + 1, 1)
                last = following - timedelta(days=1)
                if m.groupdict().get("d"):  # sơ đồ theo ngày hoặc theo vài ngày
                    last = min(last, date(year, month, min(int(m["d"]), last.day)))
                found[url] = last
    return found


def search(text, limit=40, *, file=None, skip_hosts=(), since=None, until=None, only=None):
    """Địa chỉ bài có nhiều cặp từ trùng câu nhất. Cặp từ liền nhau giảm nhầm do bỏ dấu."""
    file = Path(file or FILE)
    if not file.is_file():
        return []
    tokens = plain(text).split()
    pairs = [f'"{a} {b}"' for a, b in zip(tokens, tokens[1:]) if not (a in STOP and b in STOP)]
    single = [f'"{t}"' for t in tokens if len(t) > 3 or (t.isdigit() and len(t) > 1)]
    terms = list(dict.fromkeys(pairs + single))[:80]
    if not terms:
        return []
    with closing(sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True, timeout=5)) as db:
        # Câu nêu tháng hoặc năm thì lấy rộng rồi mới lọc theo ngày đăng.
        rows = db.execute("""SELECT b.url, b.host, b.ngay, t.s FROM
            (SELECT rowid AS i, bm25(tu) AS s FROM tu WHERE tu MATCH ? ORDER BY s LIMIT ?) t
            JOIN bai b ON b.id=t.i WHERE (? IS NULL OR b.ngay BETWEEN ? AND ?) AND (? IS NULL OR b.host=?) ORDER BY t.s LIMIT ?""",
                          ((" AND " if only else " OR ").join(terms), 5000 if since else limit * 2, since, since, until, only, only, limit * 2)).fetchall()
    return [dict(url=u, host=h, date=d, score=-s) for u, h, d, s in rows if h not in skip_hosts][:limit]


def info(file=None):
    file = Path(file or FILE)
    if not file.is_file():
        return dict(ready=False, articles=0, hosts=0, first=None, last=None)
    try:
        with closing(sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True, timeout=5)) as db:
            n, hosts, first, last = db.execute(
                "SELECT count(*), count(DISTINCT host), min(nullif(ngay,'')), max(ngay) FROM bai").fetchone()
    except sqlite3.Error:
        return dict(ready=False, articles=0, hosts=0, first=None, last=None)
    return dict(ready=n > 0, articles=n, hosts=hosts, first=first, last=last)


def update(since, *, file=None, get=None, pause=.3, report=print):
    """Tải sơ đồ trang, mỗi báo một luồng và lần lượt từng tệp. Tệp cũ đã đọc thì bỏ qua."""
    from concurrent.futures import ThreadPoolExecutor
    from time import sleep
    import httpx
    if get is None:
        client = httpx.Client(trust_env=False, timeout=httpx.Timeout(30, connect=6), follow_redirects=True, headers={"User-Agent": AGENT})

        def get(url):
            reply = client.get(url)
            if reply.status_code != 200 or "xml" not in reply.headers.get("content-type", "") + reply.text[:80]:
                raise ValueError(f"HTTP_{reply.status_code}")
            return reply.text
    db = connect(file)
    with closing(db):
        done = {u: datetime.fromisoformat(t).date() for u, t in db.execute("SELECT url,luc FROM phan")}
    totals = {}

    def site(item):
        host, roots = item
        total, failed, wanted = 0, 0, {}
        try:
            for root in (roots,) if isinstance(roots, str) else roots:
                xml = get(root)
                if host not in WHOLE:
                    wanted |= parts(xml, since)
                elif WHOLE[host] is None:
                    wanted[root] = date.today()
                else:
                    wanted |= {re.sub(r"^http:", "https:", u): date.today() for u in map(unescape, CHILD.findall(xml)) if WHOLE[host].search(u)}
        except (httpx.HTTPError, ValueError) as error:
            report(f"{host}: không đọc được sơ đồ trang ({type(error).__name__})")
            return host, 0
        for url, last in sorted(wanted.items(), key=lambda x: x[1], reverse=True):
            if url in done and done[url] > last + timedelta(days=2):
                continue
            sleep(pause)
            try:
                xml = get(url)
            except (httpx.HTTPError, ValueError):
                failed += 1
                if failed >= 5:
                    break
                continue
            with _lock, closing(connect(file)) as db, db:
                n = add(db, host, xml, None if host in WHOLE else last.isoformat())
                db.execute("INSERT OR REPLACE INTO phan VALUES(?,?,?)", (url, datetime.now(UTC).isoformat(), n))
            total += n
        report(f"{host}: thêm {total:,} bài, {len(wanted)} tệp, {failed} tệp lỗi")
        return host, total

    with ThreadPoolExecutor(max_workers=len(SITES)) as pool:
        totals = dict(pool.map(site, SITES.items()))
    return totals


if __name__ == "__main__":
    import sys
    months = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    today = date.today()
    index = today.year * 12 + today.month - 1 - (months - 1)
    update(date(index // 12, index % 12 + 1, 1))
    print(info())
