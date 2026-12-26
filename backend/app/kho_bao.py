"""S03 cho bản trình diễn. Tìm đoạn bằng chứng trong kho báo ViFactCheck lưu trên máy.

Kho gồm bài thuộc phần học và phát triển theo nhóm bài (H-25). Không đọc phần test.
Dùng nội bộ, không đưa bài gốc vào Git và không gửi ra ngoài.
"""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
from threading import Lock
from unicodedata import normalize
from urllib.parse import urlsplit

from . import nguon_tin
from .truy_hoi import url_key, windows, words

ROOT = Path(__file__).resolve().parents[2]
# Thư mục V1 nằm ngoài kho này nên có thể bị dời hay xóa. Khi đó dùng bản sao đã kiểm băm của mốc M02 (H-37).
HOMES = ROOT.parent / "V1/data/processed", ROOT / "runtime/v1/snapshot/data/processed"


def home(places=HOMES):
    return next((p for p in places if (p / "manifest.json").is_file()), places[0])


V1 = home()
FREQUENCY = ROOT / "runtime/kho-bao/tan_suat.json"
SIDES = ("train", "dev")
K1, B = 1.5, .75
# Chọn trên 700 câu phần học: ngưỡng nhỏ nhất từ chối ít nhất 85% câu không có bài trong kho.
# Trên dev giữ 87,9% câu có bài và từ chối 88,7% câu khi bỏ bài gốc khỏi kho.
RELEVANCE = .55
_lock = Lock()
_store = None


class Store:
    """BM25 như truy_hoi.rankings, thêm chỉ mục ngược để tra cả kho trong vài mili giây."""

    def __init__(self, articles):
        self.articles = articles
        self.passages, self.lengths, postings = [], [], defaultdict(list)
        for a, article in enumerate(articles):
            for span in windows(article["text"]):
                counts = Counter(words(article["text"][span.start:span.end]))
                if not counts:
                    continue
                for word, n in counts.items():
                    postings[word].append((len(self.passages), n))
                self.passages.append((a, span.start, span.end))
                self.lengths.append(counts.total())
        self.postings = dict(postings)
        self.average = sum(self.lengths) / len(self.lengths) if self.lengths else 1.

    def rank(self, query):
        scores = defaultdict(float)
        for word in Counter(words(query)):
            rows = self.postings.get(word, ())
            idf = self.idf(word)
            for i, f in rows:
                scores[i] += idf * f * (K1 + 1) / (f + K1 * (1 - B + B * self.lengths[i] / self.average))
        return sorted(scores.items(), key=lambda r: (-r[1], r[0]))

    def idf(self, word):
        n, df = len(self.passages), len(self.postings.get(word, ()))
        return math.log(1 + (n - df + .5) / (df + .5))

    def relevance(self, query, passage):
        """Phần từ khóa của câu, tính theo độ hiếm, có mặt trong đoạn."""
        need, have = set(words(query)), set(words(passage))
        total = sum(map(self.idf, need))
        return sum(self.idf(w) for w in need & have) / total if total else 0.

    def search(self, query, limit=5, skip=()):
        """Các đoạn không chồng nhau, xếp theo BM25. skip là khóa URL của chính bài đang kiểm."""
        chosen = []
        for i, score in self.rank(query):
            a, start, end = self.passages[i]
            if skip and url_key(self.articles[a]["url"]) in skip:
                continue
            if any(a == c["article"] and start < c["end"] and c["start"] < end for c in chosen):
                continue
            article = self.articles[a]
            chosen.append(dict(article=a, url=article["url"], start=start, end=end, bm25=score,
                               passage=article["text"][start:end]))
            if len(chosen) == limit:
                break
        return chosen


class Frequencies(Store):
    """Kho không có bài, dùng cho gói giao ra ngoài. Chỉ mang số đoạn chứa từng từ để điểm liên quan không đổi."""

    def __init__(self, passages, words):
        super().__init__([])
        self.count, self.words = passages, words

    def idf(self, word):
        n, df = self.count, self.words.get(word, 0)
        return math.log(1 + (n - df + .5) / (df + .5))


def write_frequencies(file=None):
    s = _articles_store()
    data = dict(passages=len(s.passages), words={w: len(rows) for w, rows in sorted(s.postings.items())})
    file = Path(file or FREQUENCY)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), "utf-8")


def _articles_store():
    return Store(_articles())


def evidence(hits, budget):
    """Ghép các đoạn cùng bài với đoạn đứng đầu theo thứ tự trong bài, tối đa budget từ.

    Bài khác chỉ là nguồn tham khảo, không trộn vào một bằng chứng. Đoạn đầu luôn được giữ
    nguyên. Nếu vẫn quá dài, bộ xác minh báo lỗi thay vì cắt ngầm.
    """
    if not hits:
        return None
    chosen, total = [hits[0]], len(words(hits[0]["passage"]))
    for hit in hits[1:]:
        size = len(words(hit["passage"]))
        if hit["article"] == hits[0]["article"] and total + size <= budget:
            chosen.append(hit)
            total += size
    chosen.sort(key=lambda h: h["start"])
    return dict(url=hits[0]["url"], passage=" […] ".join(h["passage"] for h in chosen),
                spans=[(h["start"], h["end"]) for h in chosen])


def _articles():
    import pyarrow.parquet as pq
    pins = json.loads((V1 / "manifest.json").read_bytes())["splits"]
    seen = {}
    for side in SIDES:
        raw = (V1 / f"{side}.parquet").read_bytes()
        if sha256(raw).hexdigest() != pins[side]["sha256"]:
            raise ValueError("STORE_HASH")
        for row in pq.read_table(V1 / f"{side}.parquet", columns=["Url", "Context"]).to_pylist():
            seen.setdefault(row["Url"], dict(url=row["Url"], text=normalize("NFC", row["Context"]),
                                             host=urlsplit(row["Url"]).hostname))
    return [seen[u] for u in sorted(seen)]


def store():
    global _store
    with _lock:
        if _store is None:
            if not (V1 / "manifest.json").is_file() and FREQUENCY.is_file():
                _store = Frequencies(**json.loads(FREQUENCY.read_bytes()))
            else:
                _store = _articles_store()
        return _store


def find(claim, own_urls=()):
    """Một bằng chứng đủ liên quan hoặc None. Lỗi kho được báo cho nơi gọi.

    Bài đang kiểm không được làm bằng chứng cho chính nó (S03, SELF).
    """
    s = store()
    hits = s.search(claim, limit=1, skip={url_key(u) for u in own_urls})
    if not hits:
        return None
    relevance = s.relevance(claim, hits[0]["passage"])
    if relevance < RELEVANCE:
        return None
    article = s.articles[hits[0]["article"]]
    host = article["host"]
    return dict(kind="NEWS", title="Bài báo · " + host, host=host, url=hits[0]["url"],
                passage=hits[0]["passage"], origin="OFFLINE", date=nguon_tin.day_in(article["url"]), license=None, _origin=nguon_tin.origin(article["text"], host),
                similarity=round(relevance, 5))


def info():
    try:
        s = store()
    except (OSError, ValueError, KeyError, ImportError):
        return dict(ready=False, articles=0, passages=0)
    if not s.articles:
        return dict(ready=False, articles=0, passages=0)
    return dict(ready=True, articles=len(s.articles), passages=len(s.passages))
