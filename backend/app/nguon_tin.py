"""S04 §14–16, 21–24. Nguồn là ai, tin lấy từ đâu và hai bài có phụ thuộc nhau không.

Danh mục chỉ ghi danh tính, loại nguồn và cơ quan chủ quản. Có tên trong danh mục không có nghĩa là nội dung đúng.
Nguồn gốc tin đọc từ chính câu chữ của bài ("theo Reuters", "phóng viên ghi nhận"), không suy từ tên miền.
"""
from dataclasses import dataclass
from functools import lru_cache
import re
from unicodedata import normalize
from urllib.parse import urlsplit

from .van_ban import UP

PRESS, STATE, BODY, DATA, OPEN, UNKNOWN = "PRESS", "STATE", "BODY", "DATA", "OPEN", "UNKNOWN"
_GOVERNMENT = "Cổng thông tin điện tử Chính phủ"
_STATE_AGENCY = "Cơ quan nhà nước"


@dataclass(frozen=True)
class Publisher:
    name: str
    kind: str
    owner: str              # cùng chủ quản thì không tính là hai nguồn độc lập
    field: tuple = ()       # cơ quan mà trang này công bố thay, xem authority


PUBLISHERS = {
    "vietnamplus.vn": Publisher("VietnamPlus", PRESS, "Thông tấn xã Việt Nam"),
    "baotintuc.vn": Publisher("báo Tin tức", PRESS, "Thông tấn xã Việt Nam"),
    "nhandan.vn": Publisher("báo Nhân Dân", PRESS, "Báo Nhân Dân"),
    "tienphong.vn": Publisher("báo Tiền Phong", PRESS, "Báo Tiền Phong"),
    "dantri.com.vn": Publisher("báo Dân trí", PRESS, "Báo Dân trí"),
    "vietnamnet.vn": Publisher("báo VietNamNet", PRESS, "Báo VietNamNet"),
    "tuoitre.vn": Publisher("báo Tuổi Trẻ", PRESS, "Báo Tuổi Trẻ"),
    "thanhnien.vn": Publisher("báo Thanh Niên", PRESS, "Báo Thanh Niên"),
    "vtv.vn": Publisher("VTV", PRESS, "Đài Truyền hình Việt Nam", ("VTV", "Đài Truyền hình Việt Nam")),
    "vnexpress.net": Publisher("VnExpress", PRESS, "VnExpress"),
    "nld.com.vn": Publisher("báo Người Lao Động", PRESS, "Báo Người Lao Động"),
    "vov.vn": Publisher("VOV", PRESS, "Đài Tiếng nói Việt Nam", ("VOV", "Đài Tiếng nói Việt Nam")),
    "qdnd.vn": Publisher("báo Quân đội nhân dân", PRESS, "Bộ Quốc phòng", ("Bộ Quốc phòng", "Quân ủy Trung ương")),
    "znews.vn": Publisher("Znews", PRESS, "Znews"),
    "laodong.vn": Publisher("báo Lao Động", PRESS, "Báo Lao Động"),
    "sggp.org.vn": Publisher("báo Sài Gòn Giải Phóng", PRESS, "Báo Sài Gòn Giải Phóng"),
    "cand.com.vn": Publisher("báo Công an nhân dân", PRESS, "Bộ Công an", ("Bộ Công an",)),
    "cand.vn": Publisher("báo Công an nhân dân", PRESS, "Bộ Công an", ("Bộ Công an",)),
    "baoquocte.vn": Publisher("báo Thế giới và Việt Nam", PRESS, "Bộ Ngoại giao", ("Bộ Ngoại giao",)),
    "hanoimoi.vn": Publisher("báo Hà Nội mới", PRESS, "Thành phố Hà Nội"),
    "plo.vn": Publisher("báo Pháp Luật TP.HCM", PRESS, "Báo Pháp Luật TP.HCM"),
    "vneconomy.vn": Publisher("VnEconomy", PRESS, "VnEconomy"),
    "suckhoedoisong.vn": Publisher("báo Sức khỏe và Đời sống", PRESS, "Bộ Y tế"),
    "kinhtedothi.vn": Publisher("báo Kinh tế và Đô thị", PRESS, "Thành phố Hà Nội"),
    "baophapluat.vn": Publisher("báo Pháp luật Việt Nam", PRESS, "Bộ Tư pháp"),
    "daibieunhandan.vn": Publisher("báo Đại biểu Nhân dân", PRESS, "Văn phòng Quốc hội", ("Quốc hội", "Ủy ban Thường vụ Quốc hội")),
    "cafef.vn": Publisher("CafeF", PRESS, "CafeF"),
    "baochinhphu.vn": Publisher("báo điện tử Chính phủ", PRESS, _GOVERNMENT, ("Chính phủ", "Thủ tướng", "Phó Thủ tướng")),
    "vtcnews.vn": Publisher("VTC News", PRESS, "Đài Tiếng nói Việt Nam"),
    "chinhphu.vn": Publisher("Cổng thông tin điện tử Chính phủ", STATE, _GOVERNMENT, ("Chính phủ", "Thủ tướng", "Phó Thủ tướng")),
    "quochoi.vn": Publisher("Cổng thông tin điện tử Quốc hội", STATE, "Văn phòng Quốc hội", ("Quốc hội", "Ủy ban Thường vụ Quốc hội")),
    "nso.gov.vn": Publisher("Cục Thống kê", STATE, "Cục Thống kê", ("Cục Thống kê", "Tổng cục Thống kê")),
    "moh.gov.vn": Publisher("Bộ Y tế", STATE, "Bộ Y tế", ("Bộ Y tế",)),
    "moet.gov.vn": Publisher("Bộ Giáo dục và Đào tạo", STATE, "Bộ Giáo dục và Đào tạo", ("Bộ Giáo dục", "Bộ GD")),
    "mic.gov.vn": Publisher("Bộ Khoa học và Công nghệ", STATE, "Bộ Khoa học và Công nghệ", ("Bộ Thông tin", "Bộ Khoa học")),
    "mst.gov.vn": Publisher("Bộ Khoa học và Công nghệ", STATE, "Bộ Khoa học và Công nghệ", ("Bộ Thông tin", "Bộ Khoa học")),
    "mof.gov.vn": Publisher("Bộ Tài chính", STATE, "Bộ Tài chính", ("Bộ Tài chính",)),
    "moit.gov.vn": Publisher("Bộ Công Thương", STATE, "Bộ Công Thương", ("Bộ Công Thương",)),
    "mofa.gov.vn": Publisher("Bộ Ngoại giao", STATE, "Bộ Ngoại giao", ("Bộ Ngoại giao",)),
    "moha.gov.vn": Publisher("Bộ Nội vụ", STATE, "Bộ Nội vụ", ("Bộ Nội vụ",)),
    "moj.gov.vn": Publisher("Bộ Tư pháp", STATE, "Bộ Tư pháp", ("Bộ Tư pháp",)),
    "bvhttdl.gov.vn": Publisher("Bộ Văn hóa, Thể thao và Du lịch", STATE, "Bộ Văn hóa, Thể thao và Du lịch", ("Bộ Văn hóa",)),
    "bocongan.gov.vn": Publisher("Bộ Công an", STATE, "Bộ Công an", ("Bộ Công an",)),
    "sbv.gov.vn": Publisher("Ngân hàng Nhà nước", STATE, "Ngân hàng Nhà nước", ("Ngân hàng Nhà nước", "NHNN")),
    "nchmf.gov.vn": Publisher("Trung tâm Dự báo khí tượng thủy văn quốc gia", STATE, "Trung tâm Dự báo khí tượng thủy văn quốc gia", ("Trung tâm Dự báo",)),
    "vff.org.vn": Publisher("Liên đoàn Bóng đá Việt Nam", BODY, "Liên đoàn Bóng đá Việt Nam", ("Liên đoàn Bóng đá Việt Nam", "VFF")),
    "vi.wikipedia.org": Publisher("Wikipedia tiếng Việt", OPEN, "Wikipedia"),
}


def publisher(host):
    host = (host or "").lower().removeprefix("www.")
    known = PUBLISHERS.get(host) or next((p for h, p in PUBLISHERS.items() if host.endswith("." + h)), None)
    # Tên miền .gov.vn chỉ cấp cho cơ quan nhà nước. Biết là trang nhà nước nhưng chưa biết phụ trách việc gì nên không thành nguồn gốc.
    return known or (Publisher(host, STATE, host) if host.endswith(".gov.vn") else None)


# Việc mà cơ quan tự làm rồi tự công bố. Không gồm lời khen, dự đoán hay đánh giá về chính mình.
_ACT = (r"(?:ban hành|ký|quyết định|phê duyệt|bổ nhiệm|miễn nhiệm|điều động|bãi nhiệm|phê chuẩn|bầu|thông qua|biểu quyết|công bố|thông báo|ra mắt|khởi tố|truy nã|bắt|tạm giam|triệt phá|"
        r"yêu cầu|chỉ đạo|đề nghị|đề xuất|trình|giao|cấp|thu hồi|đình chỉ|xử phạt|cảnh báo|khuyến cáo|ghi nhận|tổ chức|khai mạc|bế mạc|họp|tiếp|hội đàm|thăm|trao|tặng|thành lập|sáp nhập|"
        r"điều chỉnh|giữ nguyên|sửa đổi|bãi bỏ|áp dụng|cho phép|chấp thuận|hướng dẫn|triển khai|phát sóng|sở hữu|mua|dừng|bổ sung|ký kết|chọn|triệu tập)")
_SELF = {}
# Sau các chữ này là lời kể về việc của bên khác, hoặc cơ quan chỉ là bên chịu tác động.
_TELLS = re.compile(r"(?<!\w)(?:cho biết|cho hay|cho rằng|nói|khẳng định|đánh giá|nhận định|bình luận|dẫn|bị)(?!\w)", re.I)
_UP = UP  # khoảng "À-Ỹ" gồm cả chữ thường, sẽ coi "đã" là tên riêng
_RATE = re.compile(r"^(?:\W*(?:Việt Nam|sẽ|đã|vừa|tiếp tục|quyết định))*\W*(?:tăng|giảm|hạ)(?!\w)", re.I)
# Người giữ chức Thủ tướng, Phó Thủ tướng Việt Nam. Báo cũng viết "Phó Thủ tướng Hà Lập Phong", nên họ người Việt chưa đủ để nhận ra (H-38).
_LEADERS = {re.sub("(?i)oà", "òa", n).lower() for n in (
    "Lê Minh Hưng", "Phạm Minh Chính", "Nguyễn Xuân Phúc", "Nguyễn Tấn Dũng", "Phan Văn Khải", "Võ Văn Kiệt", "Đỗ Mười", "Phạm Hùng", "Phạm Văn Đồng",
    "Phạm Gia Túc", "Lê Tiến Châu", "Nguyễn Văn Thắng", "Phan Văn Giang", "Hồ Quốc Dũng", "Phạm Thị Thanh Trà", "Trần Hồng Hà", "Nguyễn Hòa Bình", "Bùi Thanh Sơn",
    "Lê Thành Long", "Hồ Đức Phớc", "Mai Văn Chính", "Nguyễn Chí Dũng", "Trần Lưu Quang", "Lê Minh Khái", "Lê Văn Thành", "Vũ Đức Đam", "Phạm Bình Minh",
    "Trương Hòa Bình", "Vương Đình Huệ", "Trịnh Đình Dũng")}
# "Bộ Quốc phòng nước này", "Chính phủ lâm thời Syria", "Quốc hội lưỡng viện Colombia".
_FOREIGN = re.compile(r"\s*(?:(?:của )?(?:nước (?:này|đó|bạn|sở tại)|sở tại)|lâm thời|quân sự|lưỡng viện|liên bang|liên minh|hoàng gia|lưu vong|tự xưng)(?!\w)", re.I)
_PEOPLE = {"thủ tướng", "phó thủ tướng"}


def _ours(name, rest):
    """Phần đứng ngay sau tên cơ quan có cho thấy đây là cơ quan của nước khác hay người lạ không. "Bộ Ngoại giao Kazakhstan" thì có."""
    if _FOREIGN.match(rest):
        return False
    after = re.sub(r"^\s*(?:(?:của|nước)\s+)*", "", rest)
    if name.lower() in _PEOPLE:
        after = re.sub(r"^(?:Chính phủ|Thường trực)\s*", "", after)
    proper = re.match(rf"[{_UP}][\w-]*(?:\s+[{_UP}][\w-]*)*", after)
    if not proper or re.match("Việt Nam|Kh[oó][aá] ", proper[0] + " "):
        return True
    return name.lower() in _PEOPLE and re.sub("(?i)oà", "òa", proper[0]).lower().startswith(tuple(_LEADERS))


def authority(who, claim, abroad):
    """Nơi công bố có đang nói về việc do chính cơ quan mình làm không (S04 §16).

    Mệnh đề phải nêu cơ quan đó làm chủ thể, hoặc việc được làm bởi cơ quan đó. "Bộ Y tế Nhật Bản" và "theo VTV" không tính.
    """
    if not who or not who.field:
        return False
    if who.field not in _SELF:
        names = "|".join(re.escape(f) for f in sorted(who.field, key=len, reverse=True))
        _SELF[who.field] = (re.compile(rf"(?<!\w)(?:{names})(?!\w)(?P<rest>[^.;]*)", re.I), re.compile(r"(?:theo|nguồn:?|(?<!\w)tin (?:từ|của)|dẫn lời|dẫn|cựu|nguyên) (?:báo |đài |kênh |phó )?$", re.I))
    subject, cited = _SELF[who.field]
    for m in subject.finditer(normalize("NFC", claim)):
        before = claim[:m.start()]
        said = m[0][:len(m[0]) - len(m["rest"])]
        if cited.search(before) or abroad.match(re.sub(r"^\s*(?:của )?", "", m["rest"])) or not _ours(said, m["rest"]):
            continue
        does = _TELLS.split(" ".join(m["rest"].split()[:14]))[0]
        # "Bộ Ngoại giao và Thương mại Úc thông báo": tên nước nằm trong tên cơ quan, trước động từ.
        head = re.split(rf"(?<!\w){_ACT}(?!\w)", does, maxsplit=1, flags=re.I)[0]
        if said.lower() not in _PEOPLE and abroad.search(head):
            continue
        if re.search(rf"(?<!\w){_ACT}(?!\w)", does, re.I) or _RATE.search(does) or re.search(rf"(?<!\w)(?:do|được|bị) $", before, re.I):
            return True
    return False


# Hãng tin và báo nước ngoài hay được dẫn lại.
AGENCIES = {
    "TTXVN": r"TTXVN|Thông tấn xã Việt Nam", "Reuters": "Reuters", "AFP": "AFP", "AP": r"(?:hãng (?:tin |thông tấn )?)?AP", "Bloomberg": "Bloomberg",
    "BBC": "BBC", "CNN": "CNN", "Tân Hoa xã": r"Tân Hoa [Xx]ã|THX|Xinhua", "TASS": "TASS", "RIA Novosti": "RIA(?: Novosti)?", "Sputnik": "Sputnik",
    "Kyodo": "Kyodo", "Yonhap": "Yonhap", "NHK": "NHK", "Al Jazeera": "Al Jazeera", "New York Times": r"(?:The )?New York Times|NYT",
    "Washington Post": r"(?:The )?Washington Post", "Wall Street Journal": r"(?:The )?Wall Street Journal|WSJ", "Guardian": r"(?:The )?Guardian",
    "Financial Times": "Financial Times", "Sky Sports": r"Sky Sports?(?: News)?", "ESPN": "ESPN", "Marca": "Marca", "L'Equipe": r"L['’][EÉ]quipe",
    "DPA": "DPA", "EFE": "EFE", "Nikkei": "Nikkei(?: Asia)?", "Politico": "Politico", "Axios": "Axios", "NBC": "NBC(?: News)?", "CBS": "CBS(?: News)?",
    "ABC": "ABC(?: News)?", "Fox News": "Fox News", "The Athletic": "The Athletic", "Straits Times": r"(?:The )?Straits Times",
    "Bangkok Post": "Bangkok Post", "Forbes": "Forbes", "Fabrizio Romano": "Fabrizio Romano",
}
_CITE = r"(?:[Tt]heo|[Nn]guồn(?: tin)?:?|[Dd]ẫn (?:lời|nguồn|tin|lại)?)\s+(?:từ |của |nguồn |tin |lời )?(?:hãng (?:tin |thông tấn )?|báo |tờ |kênh |trang (?:tin )?|đài |tạp chí |nhà báo )?"
_SAID = r"\s+(?:đưa tin|dẫn (?:lời|nguồn)|cho hay|cho biết|viết|tiết lộ|xác nhận)"
_RELAY = {name: (re.compile(rf"(?<!\w)(?:{rx})(?!\w)"), re.compile(rf"{_CITE}(?:{rx})(?!\w)|(?<!\w)(?:{rx}){_SAID}|\((?:{rx})\)")) for name, rx in AGENCIES.items()}
_PRESS_NAMES = {owner: "|".join(re.escape(n) for n in sorted({p.name.removeprefix("báo ") for p in PUBLISHERS.values() if p.kind == PRESS and p.owner == owner}
                                                             | ({"Tuổi Trẻ Online"} if owner == "Báo Tuổi Trẻ" else set()), key=len, reverse=True))
                for owner in {p.owner for p in PUBLISHERS.values() if p.kind == PRESS}}
_CREDIT = {owner: (re.compile(names), re.compile(rf"(?:[Tt]heo|[Nn]guồn:?|[Dd]ẫn (?:lời|nguồn|tin|lại))\s+(?:báo |tờ |trang )?(?:{names})(?!\w)")) for owner, names in _PRESS_NAMES.items()}
OWN = re.compile(r"(?<!\w)(?:phóng viên|PV|nhóm phóng viên)(?!\w)|(?:trao đổi|chia sẻ|trả lời|nói) (?:nhanh )?(?:với|cùng) (?:báo |phóng viên |PV )?"
                 r"(?:Tuổi Trẻ|Thanh Niên|VietNamNet|Tiền Phong|Dân trí|VTV|VnExpress|Người Lao Động|Nhân Dân|VietnamPlus|chúng tôi)", re.I)
# Bài thuật lời một người: "ông Lâm Khải Vỹ cho biết", "theo lời ông Lâm Khải Vỹ".
_PERSON = rf"(?:[Ôô]ng|[Bb]à|[Aa]nh|[Cc]hị)\s+([{_UP}]\w*(?:\s+[{_UP}]\w*){{1,4}})"
SPEAKER = re.compile(rf"(?:[Tt]heo|[Ll]ời(?: của)?)\s+{_PERSON}|{_PERSON}(?:,[^.,;]{{1,60}},|\s*\([^)]*\))?\s+(?:vừa |đã |cũng )?(?:cho biết|cho hay|nói|chia sẻ|khẳng định|thông tin|xác nhận)(?!\w)")
_BODY = (r"(?:Bộ|Cục|Tổng cục|Sở|Ủy ban|UBND|HĐND|Công an|Viện|Trung tâm|Ban|Liên đoàn|Cơ quan|Văn phòng|Hội đồng|Quốc hội|Chính phủ|Tòa án|Ngân hàng|Tập đoàn|"
         r"Công ty|Đại sứ quán|FIFA|UEFA|AFC|AFF|WHO|IMF|WB|NATO|LHQ|Liên hợp quốc|Nhà Trắng|Cảnh sát)")
OFFICIAL = re.compile(rf"(?:[Tt]heo|[Tt]hông tin từ|[Bb]áo cáo của|[Tt]hông báo của)\s+(?:thông tin (?:từ|của) |thông báo của |báo cáo của |số liệu (?:của|từ) )?({_BODY}(?: [\w./-]+){{0,4}})")
# "Công ty X cho biết", "Bộ Y tế thông báo": hai bài cùng thuật lời một bên thì chưa phải hai nguồn riêng.
TOLD = re.compile(rf"(?<!\w)((?:{_BODY}|[Hh]ãng)(?: (?!cho|thông|vừa|đã|cũng|phát|viết)[\w./-]+){{1,6}}?),? (?:vừa |đã |cũng )?(?:cho biết|cho hay|thông báo|thông tin|công bố|xác nhận|phát đi|viết)(?!\w)")


@dataclass(frozen=True)
class Origin:
    """Dấu hiệu về nguồn gốc đọc được trong một bài."""
    relays: frozenset = frozenset()     # hãng tin được dẫn
    credits: frozenset = frozenset()    # tòa soạn khác được dẫn
    bodies: frozenset = frozenset()     # cơ quan, tổ chức được dẫn
    speakers: frozenset = frozenset()   # người được thuật lời
    own: bool = False                   # có phóng viên của tòa soạn
    grams: frozenset = frozenset()      # cụm tám chữ, để tìm bài chép lại

    @property
    def named(self):
        return bool(self.relays or self.credits or self.bodies or self.own)


def _named(phrase):
    """Tên cơ quan tới hết phần tên riêng: "Sở Y tế Hà Nội" không rút còn "Sở Y tế"."""
    words = phrase.split()
    return " ".join(words[:max([3, *(i + 1 for i, w in enumerate(words) if w[0].isupper())])]).lower()


def _shared_bodies(a, b):
    """Cùng tên, hoặc một bên viết gọn tên của bên kia: "Công ty Sao Khuê" và "Công ty Cổ phần Sao Khuê"."""
    return {x for x in a for y in b if x == y or min(len(x.split()), len(y.split())) > 1 and (set(x.split()) <= set(y.split()) or set(y.split()) <= set(x.split()))}


def grams(text, size=8):
    words = re.findall(r"\w+", normalize("NFC", text).lower())
    return frozenset(hash(" ".join(words[i:i + size])) for i in range(max(1, len(words) - size + 1))) if words else frozenset()


@lru_cache(maxsize=512)
def origin(text, host=""):
    text = normalize("NFC", text)
    mine = publisher(host)
    owner = mine.owner if mine else None
    relays = {name for name, (bare, rx) in _RELAY.items() if bare.search(text) and rx.search(text)}
    own = bool(OWN.search(text))
    if owner == "Thông tấn xã Việt Nam" and "TTXVN" in relays:  # bài của chính TTXVN
        relays.discard("TTXVN")
        own = True
    return Origin(frozenset(relays), frozenset(o for o, (bare, rx) in _CREDIT.items() if o != owner and bare.search(text) and rx.search(text)),
                  frozenset(_named(m[1]) for rx in (OFFICIAL, TOLD) for m in rx.finditer(text)), frozenset(" ".join((m[1] or m[2]).split()) for m in SPEAKER.finditer(text)), own, grams(text))


COPY = .5      # nửa số cụm tám chữ của bài ngắn hơn có trong bài kia: chép lại
ECHO = .15     # trùng đáng kể nhưng chưa tới mức chép
ARTICLE = 80   # ít nhất chừng này cụm tám chữ thì mới là đã đọc cả bài, so trùng mới có nghĩa


def overlap(a, b):
    return len(a & b) / min(len(a), len(b)) if a and b else 0.


def relation(a, b):
    """(trạng thái, lý do) giữa hai nguồn theo S04 §24. a, b là dict có url, host, passage và _origin nếu đọc được cả bài.

    INDEPENDENCE_SUPPORTED chỉ có nghĩa là có dấu hiệu hai tòa soạn tự lấy tin, chưa phải chứng minh tuyệt đối.
    SEPARATE_REPORTS là hai bài viết riêng theo kết quả so cả bài, nhưng bài không nói lấy tin từ đâu (H-38).
    """
    pa, pb = publisher(a.get("host")), publisher(b.get("host"))
    x, y = a.get("_origin") or Origin(), b.get("_origin") or Origin()
    same = lambda t: " ".join(re.findall(r"\w+", normalize("NFC", t or "").lower()))
    if a["url"] == b["url"]:
        return "DEPENDENT", "Cùng một bài."
    if a["host"] == b["host"] or pa and pb and pa.owner == pb.owner:
        return "DEPENDENT", f"Cùng cơ quan chủ quản{' là ' + pa.owner if pa else ''}."
    if same(a["passage"]) == same(b["passage"]) or overlap(x.grams, y.grams) >= COPY or overlap(grams(a["passage"]), grams(b["passage"])) >= COPY:
        return "DEPENDENT", "Nội dung hai bài trùng nhau phần lớn."
    if pa and pa.owner in y.credits or pb and pb.owner in x.credits:
        return "DEPENDENT", "Một bài dẫn lại bài kia."
    if shared := x.relays & y.relays | x.credits & y.credits:
        return "DEPENDENT", "Cùng dẫn " + ", ".join(sorted(shared)) + "."
    if shared := x.speakers & y.speakers:
        return "LIKELY_DEPENDENT", "Cùng thuật lời của " + ", ".join(sorted(shared)) + "."
    if shared := _shared_bodies(x.bodies, y.bodies):
        return "LIKELY_DEPENDENT", "Cùng dẫn thông tin của " + ", ".join(sorted(shared)) + "."
    if overlap(x.grams, y.grams) >= ECHO:
        return "LIKELY_DEPENDENT", "Nhiều đoạn văn trùng nhau."
    if pa and pb and (x.own or x.relays) and (y.own or y.relays):
        return "INDEPENDENCE_SUPPORTED", "Hai tòa soạn khác nhau, mỗi bên có phóng viên hoặc hãng tin riêng, không trùng bài và không dẫn lại nhau."
    if pa and pb and pa.kind in (PRESS, STATE, BODY) and pb.kind in (PRESS, STATE, BODY) and min(len(x.grams), len(y.grams)) >= ARTICLE:
        return "SEPARATE_REPORTS", "Hai tòa soạn khác chủ quản viết hai bài riêng, đã so cả bài và không thấy chép lại, dẫn lại nhau hay dẫn chung một nguồn."
    return "UNKNOWN", "Chưa thấy dấu hiệu hai bài lấy tin độc lập."


def day_in(url):
    """Ngày đăng nằm trong địa chỉ bài của một số báo. Không chắc thì trả None."""
    from datetime import date
    host, path = (urlsplit(url).hostname or "").removeprefix("www."), urlsplit(url).path
    m = (re.search(r"-10\d(\d\d)(\d\d)(\d\d)\d{6,}\.htm", path) if host == "baochinhphu.vn" else
         re.search(r"-1\d5?(\d\d)(\d\d)(\d\d)\d{6,}\.htm", path) if host == "thanhnien.vn" else
         re.search(r"-20(\d\d)(\d\d)(\d\d)\d{6,}\.htm", path))
    try:
        found = date(2000 + int(m[1]), int(m[2]), int(m[3])) if m else None
    except ValueError:
        return None
    return found.isoformat() if found and date(2010, 1, 1) <= found <= date.today() else None
