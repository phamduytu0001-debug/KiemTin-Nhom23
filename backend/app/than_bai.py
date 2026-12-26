"""H-29. Lấy tiêu đề, ngày đăng và các đoạn thân bài từ trang báo bất kỳ. Không gọi mạng.

Bộ đọc chặt ở nguon_html vẫn dùng cho hai trang đã kiểm từ H17. Bộ này chấp nhận HTML không
đóng thẻ đầy đủ, nên chỉ nhận là phần trích và người dùng phải xem lại trước khi kiểm chứng.
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from html import unescape
from html.parser import HTMLParser
import json
import re
from unicodedata import normalize

SKIP = {"script", "style", "template", "noscript", "nav", "aside", "footer",
        "button", "figure", "figcaption", "table", "iframe", "svg", "select", "video", "audio"}
VOID = {"meta", "link", "img", "br", "hr", "input", "source", "area", "base", "col", "embed",
        "param", "track", "wbr"}
TEXT = {"p", "h2", "h3", "li", "blockquote"}
BODY = re.compile(r"(?:^|\s)(?:article__body|afcbc-body|singular-content|fck_detail|maincontent|"
                  r"detail-content|content-detail|the-article-body|article-body|entry-content|"
                  r"post-content|cms-body|article-content)(?:\s|$)", re.I)
EXTRA = re.compile(r"(?:related|lien-?quan|tin-?them|relate|box-|social|share|comment|binh-?luan|author|tags?\b|"
                   r"banner|adver|quang-?cao|breadcrumb|newsletter|menu|sidebar|caption|PhotoCMS)", re.I)
WALL = re.compile(r"(?:captcha|pay[-_ ]?wall|(?:login|subscription)[-_ ]required)", re.I)
MAX_TEXT = 30_000
MORE = re.compile(r"^(?:tham khảo thêm|xem thêm|đọc thêm|tin liên quan|>>|\+ xem)", re.I)
SIGN = re.compile(r"^(?:\(\s*[\w. ]{2,16}\)|[A-Za-z]{2,14}\.(?i:vn)|TTO|PLO|NDO|VOV|TPO)\s*[-–—]\s*")


@dataclass(frozen=True)
class Body:
    title: str | None
    published: datetime | None
    paragraphs: tuple[str, ...]

    @property
    def text(self):
        return "\n".join(self.paragraphs)


def _date(value):
    try:
        found = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None
    return found if found.tzinfo else None


# Một số cổng nhà nước chỉ ghi ngày đăng trên trang, không có trong thẻ dành cho máy đọc (H-38).
SHOWN_DAY = re.compile(r"[Nn]gày đăng(?: tin)?\s*:?\s*(?:<[^>]*>\s*)*(\d{1,2})/(\d{1,2})/(20\d\d)")


def _shown(html):
    m = SHOWN_DAY.search(html)
    return _date(f"{m[3]}-{int(m[2]):02}-{int(m[1]):02}T00:00:00+07:00") if m else None


class _Reader(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.blocks, self.parts = [], [], None
        self.next = 0
        self.skip = None
        self.meta, self.h1, self.heading, self.ld = {}, [], False, None
        self.json = []

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag == "meta":
            self.meta.setdefault((a.get("property") or a.get("name") or a.get("itemprop") or "").lower(),
                                 a.get("content", ""))
            return
        if tag == "script" and "ld+json" in a.get("type", ""):
            self.ld = []
        if self.skip:
            if tag == self.skip[0]:
                self.skip[1] += 1
            return
        marks = a.get("class", "") + " " + a.get("id", "")
        body = "articleBody" in a.get("itemprop", "") or bool(BODY.search(a.get("class", "")))
        if tag in SKIP or "hidden" in a:
            if tag not in VOID:
                self.skip = [tag, 1]
            return
        if tag == "br" and self.parts is not None:
            self.parts.append("\n")
        if tag in VOID:
            return
        if tag == "h1":
            self.heading = True
        if tag in TEXT:
            self._flush()
            self.parts = []
        self.next += 1
        self.stack.append((tag, self.next, body, not body and bool(EXTRA.search(marks))))

    def handle_data(self, data):
        if self.ld is not None:
            self.ld.append(data)
        if self.skip:
            return
        if self.heading:
            self.h1.append(data)
        elif self.parts is not None:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.ld is not None:
            self.json.append("".join(self.ld))
            self.ld = None
        if self.skip:
            if tag == self.skip[0]:
                self.skip[1] -= 1
                if not self.skip[1]:
                    self.skip = None
            return
        if tag == "h1":
            self.heading = False
        if tag in TEXT:
            self._flush()
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def _flush(self):
        if self.parts:
            for line in "".join(self.parts).split("\n"):
                line = normalize("NFC", re.sub(r"\s+", " ", line)).strip()
                if len(line) > 1:
                    self.blocks.append((line, tuple(x[1:] for x in self.stack)))
        self.parts = None


def _linked(raw):
    """Ngày đăng và dấu bài thu phí trong JSON-LD, nếu đọc được."""
    try:
        queue = [json.loads(raw, strict=False)]
    except ValueError:
        return
    while queue:
        item = queue.pop()
        if isinstance(item, list):
            queue.extend(item)
        elif isinstance(item, dict):
            yield item
            queue.extend(v for v in item.values() if isinstance(v, (list, dict)))


def _inside(parents, best):
    """Đoạn nằm trong khối đã chọn và không thuộc khối phụ lồng bên trong."""
    for i, (number, _, _) in enumerate(parents):
        if number == best:
            return not any(extra for _, _, extra in parents[i + 1:])
    return False


def read_body(html: str) -> Body:
    reader = _Reader()
    reader.feed(html)
    reader.close()
    reader._flush()
    published = _date(reader.meta.get("article:published_time")) or _date(reader.meta.get("datepublished"))
    for raw in reader.json:
        for item in _linked(raw):
            if str(item.get("isAccessibleForFree", "")).lower() == "false":
                raise ValueError("ACCESS_RESTRICTED")
            published = published or _date(item.get("datePublished"))
    published = published or _shown(html)
    # Ưu tiên khối báo tự đánh dấu là thân bài. Nếu không có, chọn khối chứa nhiều chữ nhất.
    marked, close = defaultdict(int), defaultdict(float)
    for line, parents in reader.blocks:
        for number, body, _ in parents:
            if body:
                marked[number] += len(line)
        # Phần tử cuối là chính đoạn văn. Hai khối bọc gần nhất được tính điểm.
        if len(line) > 40 and not any(extra for _, _, extra in parents[-3:]):
            for step, (number, _, _) in enumerate(reversed(parents[-3:-1])):
                close[number] += len(line) / (step + 1)
    best = None
    if marked and max(marked.values()) >= 200:
        best = max(marked, key=lambda n: (marked[n], n))
    elif close and max(close.values()) >= 200:
        best = max(close, key=lambda n: (close[n], n))
    if best is None:
        if WALL.search(html):
            raise ValueError("ACCESS_RESTRICTED")
        raise ValueError("INCOMPLETE_ARTICLE")
    title = re.sub(r"\s+", " ", "".join(reader.h1)).strip() or reader.meta.get("og:title", "").strip() or None
    title = SIGN.sub("", normalize("NFC", unescape(title))).strip() or None if title else None
    lead = normalize("NFC", re.sub(r"\s+", " ", reader.meta.get("og:description", ""))).strip()
    lines, size = [], 0
    for line in ([title] if title else []) + ([lead] if len(lead) > 60 else []) + [
            line for line, parents in reader.blocks if _inside(parents, best)]:
        line = SIGN.sub("", unescape(line)).strip()
        if not line or line in lines or MORE.match(line):
            continue
        size += len(line) + 1
        if size > MAX_TEXT:
            break
        lines.append(line)
    return Body(title, published, tuple(lines))
