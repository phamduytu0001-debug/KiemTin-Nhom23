"""H-29. Kiểm con số và tên riêng giữa mệnh đề và đoạn báo, trước khi nhận kết luận của AI.

Mô hình học trên các cặp cùng một bài nên hay coi sự kiện khác là bác bỏ. Các hàm ở đây không
kết luận đúng sai, chỉ cho biết hai đoạn có đủ dấu hiệu nói về cùng một việc hay không.
"""
from decimal import ROUND_HALF_UP, Decimal
import re
from datetime import date
from unicodedata import combining, normalize as _unicode

from . import so_sanh
from .van_ban import LOW, UP, _own_name

# Hai cách đặt dấu của cùng một âm tiết: "hoá" và "hóa", "thuỷ" và "thủy".
_TONE = {old: new for olds, news in (("oà oá oả oã oạ", "òa óa ỏa õa ọa"), ("oè oé oẻ oẽ oẹ", "òe óe ỏe õe ọe"), ("uỳ uý uỷ uỹ uỵ", "ùy úy ủy ũy ụy"))
         for old, new in zip(olds.split(), news.split())}
_TONED = re.compile(rf"(?<![qQ])(?:{'|'.join(_TONE)})(?!\w)", re.I)


def normalize(form, text):
    """Đưa chữ Việt về một cách mã hóa và một cách đặt dấu, độ dài không đổi so với NFC."""
    def turn(m):
        new = _TONE[m[0].lower()]
        return "".join(n.upper() if o.isupper() else n for o, n in zip(m[0], new))
    return re.sub(r"(?<=\bV)\.(?=League)", "-", _TONED.sub(turn, _unicode(form, text)))


SCALE = {"nghìn": 10**3, "ngàn": 10**3, "triệu": 10**6, "tỷ": 10**9, "tỉ": 10**9}
WORDS = dict(zip("một hai ba bốn năm sáu bảy tám chín mười".split(), range(1, 11)))
DATE = re.compile(r"(?<![\d.,/-])(\d{1,2})\s?[/.-]\s?(\d{1,2})(?:\s?[/.-]\s?((?:19|20)\d\d))?(?![\d/%-]|[.,]\d)")
NUMBER = re.compile(r"(?<![\w.,])(\d{1,3}(?:\.\d{3})+|\d+)(,\d+|\.\d{1,2}(?!\d))?\s*((?:nghìn|ngàn|triệu|tỷ|tỉ)\b(?:\s+(?:tỷ|tỉ)\b)?)?",
                    re.I)
TENS = "hai ba bốn năm sáu bảy tám chín".split()
ONES = {"một": 1, "mốt": 1, "hai": 2, "ba": 3, "bốn": 4, "tư": 4, "năm": 5, "lăm": 5, "sáu": 6, "bảy": 7, "tám": 8, "chín": 9}
SPELLED = re.compile(rf"(?<!\w)(?:({'|'.join(TENS)}) mươi(?: ({'|'.join(ONES)})(?!\w)(?! (?:trăm|nghìn|triệu|tỷ)))?|mười ({'|'.join(ONES)}))(?!\w)", re.I)
# Đơn vị đo khác nhau thì cùng con số cũng không phải cùng một dữ kiện.
MEASURES = {"%": "%", "đồng": "đồng", "vnd": "đồng", "vnđ": "đồng", "usd": "usd", "đô": "usd", "eur": "eur", "euro": "eur", "km": "km", "m": "m",
            "kg": "kg", "tấn": "tấn", "ha": "ha", "tuổi": "tuổi", "giờ": "giờ", "phút": "phút", "hcv": "hcv", "hcb": "hcb", "hcđ": "hcđ"}
# "4 huy chương bạc" không xác nhận "4 huy chương vàng".
MEDAL = re.compile(r"\s*(?:tấm )?(?:huy chương|HC)\s?(vàng|bạc|đồng|[vbđ])(?!\w)", re.I)
HEDGE = re.compile(r"(gần|khoảng|hơn|trên|dưới|xấp xỉ|ít nhất|tối đa|vượt|quá)\s*$", re.I)
UNIT = re.compile(r"\s*(%|[^\W\d_]+)")
TITLES = set("ông bà anh chị theo tại năm ngày tháng sáng chiều tối trưa đêm khi sau trước trong từ với và các những một "
             "hai ba bốn hơn gần khoảng người vụ đề công chính bộ sở phó giám chủ hội đại lãnh đạo đơn cơ".split())
OPPOSITE = [("tăng", "giảm"), ("thắng", "thua"), ("mở cửa", "đóng cửa"), ("cho phép", "cấm"), ("đồng ý", "bác bỏ"),
            ("bắt đầu", "kết thúc"), ("nhập khẩu", "xuất khẩu"), ("cao nhất", "thấp nhất"), ("lớn nhất", "nhỏ nhất")]
NEGATIVE = re.compile(r"\b(?:không|chưa|chẳng|không còn|bác bỏ|phủ nhận)\b", re.I)


DAY_WORDS = re.compile(r"(?<!\w)(?:ngày|sáng|trưa|chiều|tối|đêm)\s+(\d{1,2})\s+tháng\s+(\d{1,2})(?!\d)", re.I)


def dates(text):
    found = {}
    for m in DATE.finditer(text):
        if 1 <= int(m[1]) <= 31 and 1 <= int(m[2]) <= 12:
            found[m.span()] = int(m[1]), int(m[2])
    for m in DAY_WORDS.finditer(text):
        if 1 <= int(m[1]) <= 31 and 1 <= int(m[2]) <= 12:
            found[m.span()] = int(m[1]), int(m[2])
    return found


def digits(text):
    """Số từ mười một đến chín mươi chín viết bằng chữ được đổi sang chữ số: "hai mươi hai" thành "22"."""
    def turn(m):
        if m[3]:
            return str(10 + ONES[m[3].lower()])
        return str(10 * (TENS.index(m[1].lower()) + 2) + (ONES[m[2].lower()] if m[2] else 0))
    return SPELLED.sub(turn, text)


def _value(m):
    """Giá trị của một chỗ khớp NUMBER, đã nhân nghìn, triệu, tỷ."""
    value = Decimal(m[1].replace(".", "") + (m[2] or "").replace(",", "."))
    for word in (m[3] or "").lower().split():
        value *= SCALE[word]
    return value


def numbers(text, timed=True):
    """Danh sách (giá trị, từ rào đón, đơn vị đứng sau). Ngày tháng được tách riêng. timed=False thì bỏ cả tháng và năm."""
    skip = list(dates(text)) + ([] if timed else [(s, e) for s, e, *_ in stamps(text)])
    rows = []
    for m in NUMBER.finditer(text):
        if any(m.start() < e and s < m.end() for s, e in skip):
            continue
        value = _value(m)
        hedge = HEDGE.search(text[max(0, m.start() - 12):m.start()])
        unit, medal = UNIT.match(text, m.end()), MEDAL.match(text, m.end())
        if NTH.search(text[:m.start()]):
            rows.append((value, "", "thứ"))
            continue
        rows.append((value, hedge[1].lower() if hedge else "", "hc" + medal[1][0].lower() if medal else unit[1].lower() if unit else ""))
    return rows


# "Đứng thứ 5" là thứ hạng, "5 đoàn tham dự" là số đếm.
NTH = re.compile(r"(?<!\w)(?:thứ|hạng|top|tốp|vị trí)(?: số)? $", re.I)


def _agree(value, hedge, other, other_hedge):
    if value == other:
        return True
    if not value or not other:
        return False
    ratio = other / value
    if hedge in ("gần", "dưới"):
        return Decimal(".9") <= ratio <= 1
    if hedge in ("hơn", "trên", "vượt", "quá", "ít nhất"):
        return 1 <= ratio <= Decimal("1.1")
    if hedge or other_hedge:
        return Decimal(".95") <= ratio <= Decimal("1.05")
    return False


def unmatched(claim, passage):
    """Các con số của mệnh đề không có trong đoạn. Số viết bằng chữ trong đoạn cũng được tính.

    Ngày, tháng, năm không phải số đếm: "năm 2024" khớp với "4/12/2024" hay ngày đăng là việc của other_day, undated và day_unsaid (H-37).
    """
    claim, passage = digits(claim), digits(passage)
    have = numbers(passage)
    # "năm 2023", "năm nay" là mốc thời gian, không phải số 5.
    words = re.sub(r"(?<!\w)năm(?=\s+(?:\d|nay|ngoái|trước|sau|tới|qua|học|đó|này))", " ", passage.lower())
    spelled = {WORDS[w] for w in re.findall(r"[^\W\d_]+", words) if w in WORDS}
    placed = {WORDS[w] for w in re.findall(r"(?<!\w)(?:thứ|hạng) ([^\W\d_]+)", words) if w in WORDS}
    years = {int(m[0][-4:]) for m in DOC_YEAR.finditer(claim)}  # "Luật Đất đai 2026"
    return [row for row in numbers(claim, timed=False) if row[0] not in years
            and not any(_agree(row[0], row[1], v, h) and _same_measure(row[2], u) for v, h, u in have) and row[0] not in (placed if row[2] == "thứ" else spelled)]


# Không có tỉnh, nước, xã: "hai nước Việt Nam và Lào" thường được báo kể tên thay cho nêu số.
COUNTED = "ngày|tuần|tháng|năm|giờ|phút|lần|người|con|chiếc|bàn|trận|tấm|huy chương|giải|dự án|cầu|tuyến|ca|vụ|suất|phần trăm|điểm"
SPELLED_COUNT = re.compile(rf"(?<!thứ )(?<!tháng )(?<!\w)((?i:hai|ba|bốn|sáu|bảy|tám|chín|mười)(?= (?:{COUNTED})(?!\w))|(?<!mỗi )(?<!hàng )(?<!hằng )(?i:năm)(?= (?:ngày|tuần|giờ|phút|lần)(?!\w)))"
                           rf"(?! năm (?:\d|nay|qua|trước))(?! \w+ (?:chương )?[{UP}])")


OFFICES = r"(?:Phó )?(?:Thủ tướng|Bộ trưởng|Thứ trưởng|Chủ tịch|Giám đốc|Tổng Bí thư)|đồng chí|thành viên|đại biểu|thí sinh|học sinh|cầu thủ|vận động viên"
OFFICE_COUNT = re.compile(rf"(?<!thứ )(?<!tháng )(?<!\w)(hai|ba|bốn|sáu|bảy|tám|chín|mười)(?= (?:{OFFICES})(?!\w))", re.I)


def uncounted(claim, passage):
    """Mệnh đề đếm bằng chữ, "nghỉ ba ngày", còn đoạn không nêu số đó. "Thứ Ba" là tên ngày, không phải số ba."""
    said = {row[0] for row in numbers(digits(passage))}
    said |= {WORDS[w] for w in re.findall(r"(?<!thứ )(?<!tháng )(?<!\w)([^\W\d_]+)", passage.lower()) if w in WORDS}
    return any(WORDS[m[1].lower()] not in said for m in (*SPELLED_COUNT.finditer(digits(claim)), *OFFICE_COUNT.finditer(claim)) if m[1].lower() in WORDS)


THINGS = COUNTED + "|tỉnh|thành phố|huyện|xã|phường|thôn|nước|quốc gia|nhà|ngôi nhà|hộ|học sinh|sinh viên|công nhân|nạn nhân|trường|bệnh viện|doanh nghiệp|công ty"
COUNTS = re.compile(rf"(?<!thứ )(?<!tháng )(?<![\w.,/])(\d+|{'|'.join(WORDS)}) ({THINGS})(?!\w)", re.I)


def other_count(claim, passage):
    """Câu gồm nhiều vế, vế có con số lệch đếm một thứ mà đoạn không hề đếm: "cả nước có 34 tỉnh" không trái với "cả nước có 696 đơn vị cấp huyện"."""
    if not re.search(r",\s", claim):
        return False
    ours, theirs = ({} for _ in "ab")
    for text, rows in ((claim, ours), (passage, theirs)):
        for m in COUNTS.finditer(digits(text)):
            rows.setdefault(m[2].lower(), set()).add(m[1].lower())
    return bool(ours) and bool(unmatched(claim, passage)) and not ours.keys() & theirs.keys()


def vague_count(claim, passage, refuting=False):
    """Mệnh đề nêu số lượng, "ngập ba xã", còn đoạn chỉ nói "nhiều xã": không đủ để xác nhận con số, cũng không trái với nó.

    Số gắn với vật khác, "nhiều nhà, 14 con trâu", không phải số nhà. Khi bác bỏ thì mọi số khác đều không gỡ được chỗ chung chung này.
    """
    claim, passage = digits(claim), digits(passage)
    counted = {m[2].lower() for m in COUNTS.finditer(passage)}
    told = [row[0] for row in numbers(passage)]
    for m in COUNTS.finditer(claim):
        value, thing = int(m[1]) if m[1].isdigit() else WORDS[m[1].lower()], m[2].lower()
        # "Vài", "một số" chỉ hợp với số nhỏ. "Nhiều" trái với "một".
        some = "nhiều|hàng loạt" + ("|vài|mấy|một số|một vài" if value <= 10 else "")
        elsewhere = sum(1 for n in COUNTS.finditer(passage) if n[1] == str(value) and n[2].lower() != thing)
        # Đoạn có chính con số đó, hoặc nói thẳng là không ai, không có, thì không còn chung chung.
        if not refuting and told.count(value) > elsewhere or re.search(rf"(?<!\w)(?:không|chưa)(?: \w+){{0,2}}? (?:ai|{thing})(?!\w)", passage, re.I):
            continue
        if value > 1 and thing not in counted and re.search(rf"(?<!\w)(?<!không )(?:{some}) {thing}(?!\w)", passage, re.I):
            return True
    return False


def _same_measure(a, b):
    if "thứ" in (a, b):
        return a == b or not (a and b)
    a, b = MEASURES.get(a), MEASURES.get(b)
    return not a or not b or a == b


def bounds(text):
    """Các quan hệ số trong câu như "hơn 5 cơ sở", "không quá 10%". Bỏ số chỉ ngày tháng và số nêu chính xác."""
    skip, found = dates(text), []
    rows = [m for m in NUMBER.finditer(text) if not any(m.start() < e and s < m.end() for s, e in skip)]
    for i, m in enumerate(rows):
        (value, _, unit), = numbers(text[m.start():m.end()] + _after(text, m.end()))[:1] or [(None, "", "")]
        if value is None:
            continue
        cue = so_sanh.cue_before(text[:m.start()])
        ranged = re.search(r"(?<!\w)từ\s+$", text[:m.start()], re.I)
        following = rows[i + 1] if i + 1 < len(rows) else None
        if ranged and following and re.fullmatch(r"\s*[^\W\d_%]*%?\s*(?:đến|tới|-|–)\s*", text[m.end():following.start()]):
            (high, _, unit2), = numbers(text[following.start():following.end()] + _after(text, following.end()))[:1]
            if high > value and unit2:
                word = (following[3] or "").lower()
                if word and not m[3]:  # "từ 5 đến 7 triệu"
                    for w in word.split():
                        value *= SCALE[w]
                found.append(so_sanh.Bound("range", value, high, unit2, ranged.start(), following.end(), text[ranged.start():following.end()], "từ"))
            continue
        if cue:
            found.append(so_sanh.Bound(cue[0], value, None, unit, cue[1], m.end(), text[cue[1]:m.end()].strip(), cue[2]))
        elif unit and (after := re.match(r"(?:\s*[^\W\d_]+){0,3}?\s+(trở lên|trở xuống)(?!\w)", text[m.end():], re.I)):
            found.append(so_sanh.Bound("ge" if after[1].lower() == "trở lên" else "le", value, None, unit, m.start(), m.end(),
                                       text[m.start():m.end()] + after[0], after[1].lower()))
    return found


def _after(text, end):
    return text[end:end + 20]


def readings(bound, claim, passage):
    """Các con số cùng đơn vị trong đoạn, kèm câu đã thay "hơn 5" bằng số đó và kết quả so bằng phép toán."""
    found = {}
    passage = re.sub(r"(?<!\w)(hai|ba|bốn|sáu|bảy|tám|chín|mười)(?=\s+[" + LOW + r"])", lambda m: str(WORDS[m[1].lower()]), digits(passage), flags=re.I)
    skip = dates(passage)
    for m in NUMBER.finditer(passage):
        if any(m.start() < e and s < m.end() for s, e in skip):
            continue
        (value, _, unit), = numbers(passage[m.start():m.end()] + _after(passage, m.end()))[:1] or [(None, "", "")]
        if value is None or not unit or unit != bound.unit:
            continue
        cue = so_sanh.cue_before(passage[:m.start()])
        said = passage[cue[1] if cue else m.start():m.end()].strip()
        tail = re.sub(r"^((?:\s*[^\W\d_]+){0,3}?)\s+(?:trở lên|trở xuống)(?!\w)", r"\1", claim[bound.end:], flags=re.I)
        tail = tail.lstrip()
        text = f"{claim[:bound.start]}{said}{'' if tail[:1] == '%' else ' '}{tail}"
        found.setdefault(said.lower(), (text[:1].upper() + text[1:], said, so_sanh.meets(bound.relation, bound.low, value, cue[0] if cue else "", bound.high)))
    return list(found.values())


def satisfied(bound, passage):
    """Có con số nào trong đoạn, dù khác đơn vị, có thể thỏa quan hệ trong câu hay không."""
    return any(so_sanh.meets(bound.relation, bound.low, v, "", bound.high) is not False
               for v, _, u in numbers(passage) if not (not u and 1900 <= v <= 2100))


def undated(claim, passage, title="", day=""):
    """Năm nêu trong mệnh đề không có trong đoạn, tựa bài hay ngày đăng. Bài đăng quý đầu năm sau vẫn nói về năm trước."""
    have = months(passage + " " + title)[1]
    if re.fullmatch(r"\d{4}-\d\d.*", day or ""):
        have = have | {day[:4]} | ({str(int(day[:4]) - 1)} if day[5:7] <= "03" else set())
    return bool(months(claim)[1] - have)


MAYBE = re.compile(r"(?<!\w)(?:có thể|nhiều khả năng|có khả năng|được cho là|có lẽ|dường như|hình như)(?!\w)", re.I)


def unsure(claim, passage):
    """Mệnh đề chỉ nói có khả năng, còn đoạn thuật việc khác mức chắc chắn."""
    return bool(MAYBE.search(claim)) and not MAYBE.search(passage)


CAUSE = re.compile(r"(?<!\w)(?:vì|do|bởi vì|bởi)(?!\w)", re.I)


def reversed_cause(claim, passage):
    """Mệnh đề đảo nguyên nhân với kết quả: "B vì A" trong khi đoạn viết "A vì B"."""
    def sides(text):
        m = CAUSE.search(text)
        return m and [set(re.findall(r"\w{2,}", part.lower())) for part in (text[:m.start()], text[m.end():])]
    ours = sides(claim)
    if not ours or not all(ours):
        return False
    share = lambda a, b: len(a & b) / len(a)
    for sentence in re.split(r"(?<=[.!?…])\s+", passage):
        theirs = sides(sentence)
        if theirs and share(ours[0], theirs[1]) > share(ours[0], theirs[0]) and share(ours[1], theirs[0]) > share(ours[1], theirs[1]):
            return True
    return False


DENIED = re.compile(r"(?<!\w)(?:tin giả|tin sai|thông tin sai|sai sự thật|không đúng sự thật|không chính xác|bịa đặt|tin đồn)(?!\w)", re.I)


def denied(claim, passage):
    """Một bên nói chuyện này là tin giả, bên kia thì không."""
    return bool(DENIED.search(claim)) != bool(DENIED.search(passage))

def conflict(claim, passage):
    """Có con số khác nhau cho cùng đơn vị, hoặc từ trái nghĩa, hoặc một bên phủ định."""
    have = numbers(passage)
    for value, hedge, unit in unmatched(claim, passage):
        if unit and any(u == unit for _, _, u in have):
            return True
    a, b = claim.lower(), passage.lower()
    for x, y in OPPOSITE:
        for left, right in ((x, y), (y, x)):
            if re.search(rf"\b{left}\b", a) and not re.search(rf"\b{right}\b", a) \
                    and re.search(rf"\b{right}\b", b) and not re.search(rf"\b{left}\b", b):
                return True
    return bool(NEGATIVE.search(a)) != bool(NEGATIVE.search(b))


def names(text):
    """Cụm viết hoa, bỏ từ thường đứng đầu câu."""
    found = []
    for m in re.finditer(r"[^\W\d_]+\d*(?!\w)(?:[ ][^\W\d_]+\d*(?!\w))*", normalize("NFC", text)):
        run = []
        for word in m[0].split() + [""]:
            if word[:1].isupper():
                run.append(word)
                continue
            while run and run[0].lower() in TITLES:
                run.pop(0)
            # "Facebook ra mắt", "Nga rút quân": một từ đứng đầu câu vẫn là tên khi không phải âm tiết tiếng Việt thường (H-35).
            if run and (len(run) > 1 or run[0].isupper() and len(run[0]) > 1 or m.start() > 0 or _own_name(run[0], ())):
                found.append(" ".join(run))
            run = []
    return found


class Anchor(tuple):
    """Tên ở các câu trước. head là tên đứng làm chủ thể của câu có tên gần nhất, như "Vành đai 4".

    season là năm của giải ở câu trước, cho câu chỉ gọi "đội tuyển".
    """
    head, season = (), None


# Câu mở đầu bằng một mặt của việc đã nói ở câu trước, đứng riêng thì không biết nói về cái gì.
ASPECT = re.compile(r"^(?:Quy mô|Tổng (?:mức đầu tư|vốn|chi phí|chiều dài|diện tích)|Vốn đầu tư|Mức đầu tư|Công suất|Chiều dài|Chiều rộng|Kinh phí|Số tiền|"
                    r"(?:Dự án|Công trình|Tuyến(?: đường)?|Cây cầu|Nhà máy|Sân bay|Con số|Mức)(?: này| đó)?(?= (?:có|dài|rộng|được|đã|sẽ|gồm|là|cao|đạt|chia)))(?!\w)")
SQUAD = re.compile(rf"^(?:Đội(?: tuyển| bóng| chủ nhà| khách)?|Thầy trò|CLB|Câu lạc bộ) (?=[{LOW}])")


def _head(sentence):
    """Tên riêng và tên kèm số trong phần đứng trước động từ đầu tiên."""
    from .tach_y import VERB  # tach_y dùng van_ban, nạp muộn để không vòng
    verb = VERB.search(sentence)
    part = re.sub(r"^(?:Theo|Tại|Ở|Trong|Ngày|Sáng|Chiều|Tối)\s[^,]*,\s*", "", sentence[:verb.start()] if verb else "")
    numbered = [m[0] for m in re.finditer(rf"[{UP}]\w*(?: [{LOW}]+)? \d{{1,3}}(?![\w/.,-]*\d)", part)]
    return tuple(numbered or [n for n in names(part) if " " in n or _own_name(n, ())])


def anchors(sentences):
    """Tên riêng của tối đa ba câu gần nhất đứng trước, cho từng câu không tự nêu tên nào."""
    # Ký hiệu như "F88", "E10" có số nên không đủ nói câu thuộc về việc nào.
    raw = [[n for n in names(s) if not any(c.isdigit() for c in n)] + re.findall(rf"(?<!\w)[{LOW}]+ ([{UP}][^\W\d_]+)(?! [{UP}])", normalize("NFC", s)) for s in sentences]
    # "Bộ Xây dựng", "Quốc hội": chữ hoa đầu của tên cơ quan không phải tên riêng, bài nào cũng có (H-35).
    named = [[n for n in names(s) if " " in n or n.isupper() or _own_name(n, ())]
             + re.findall(rf"(?<!\w)(?:ông|bà|anh|chị|cô|em|cậu|tỉnh|huyện|xã|phường|làng|đảo|sông|bão|ở|tại) ([{UP}][^\W\d_]+)(?!\w)(?! [{UP}])", normalize("NFC", s))
             for s in sentences]
    found = {}
    for i, text in enumerate(sentences):
        if not raw[i]:
            found[text] = Anchor(dict.fromkeys(n for near in named[max(0, i - 3):i] for n in near))
            found[text].head = next((h for s in reversed(sentences[max(0, i - 3):i]) if (h := _head(normalize("NFC", s)))), ())
        if SQUAD.match(normalize("NFC", text)) and not months(text)[1]:
            years = next((y for s in reversed(sentences[max(0, i - 3):i]) if (CUP.search(s) or CUP_NAME.search(s)) and len(y := months(s)[1]) == 1), ())
            found.setdefault(text, Anchor()).season = min(years, default=None)
    return found


def strayed(anchor, *texts, strict=False, claim="", day=""):
    """Câu sau trong một đoạn văn không nêu tên, mà bài tìm được không nhắc tên nào của các câu trước.

    strict dùng cho câu chỉ có con số: đoạn phải nhắc đúng chủ thể của câu trước, vì số giống nhau có ở rất nhiều bài.
    Không biết chủ thể mà câu lại chỉ nêu "quy mô", "tổng vốn" thì không đối chiếu được.
    """
    where = normalize("NFC", " ".join(texts))
    seen = {n.lower() for n in anchor if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", where)
            or " " in n and re.search(rf"(?<!\w){re.escape(n.lower())}(?!\w)", where.lower())}
    head, season = getattr(anchor, "head", ()), getattr(anchor, "season", None)
    if season:
        seen_years = months(where)[1]
        if seen_years and season not in seen_years or not seen_years and day and day[:4] != str(season):
            return True
    if strict and (anchor or head or ASPECT.match(normalize("NFC", claim))):
        return not head or not all(re.search(rf"(?<!\w){re.escape(n.lower())}(?!\w)", where.lower()) for n in head)
    return bool(anchor) and not seen


CALLING = (r"nhà (?:văn|thơ|báo|khoa học|nghiên cứu|soạn nhạc|biên kịch|vật lý|hóa học)|văn sĩ|thi sĩ|tác giả|nhạc sĩ|ca sĩ|nghệ sĩ|diễn viên|đạo diễn|"
           r"cầu thủ|tiền đạo|tiền vệ|hậu vệ|thủ môn|trung vệ|chân sút|tay vợt|vận động viên|kình ngư|doanh nhân|tỷ phú|chuyên gia|giáo sư|tiến sĩ|luật sư")
_CALLED = re.compile(rf"(?<!\w)(?<!hội )(?:{CALLING})(?: (?-i:[{LOW}]+))? (?=(?-i:[{UP}]))", re.I)


def uncalled(claim):
    """Bỏ danh xưng nghề nghiệp đứng trước tên người: "Nhà văn Lê A đoạt giải" thành "Lê A đoạt giải"."""
    return re.sub(r"\s+", " ", _CALLED.sub("", claim)).strip()


SYNONYMS = (("văn học", "văn chương"), ("máy bay", "phi cơ"), ("tàu hỏa", "xe lửa"), ("sân bay", "phi trường"), ("Mỹ", "Hoa Kỳ"), ("quán quân", "vô địch"))


def same_words(claim, passage):
    """Đổi từ đồng nghĩa trong mệnh đề sang cách viết của đoạn. Mô hình từng coi "Nobel Văn học" trái với "Nobel Văn chương"."""
    for pair in SYNONYMS:
        for ours, theirs in (pair, pair[::-1]):
            has = lambda word, text: re.search(rf"(?<!\w){word}(?!\w)", text, 0 if word[0].isupper() else re.I)
            if (m := has(ours, claim)) and has(theirs, passage) and not has(ours, passage) and not has(theirs, claim):
                claim = claim[:m.start()] + (theirs[0].upper() + theirs[1:] if m[0][0].isupper() else theirs) + claim[m.end():]
    # Đồng nhất cách ghi hạng khi chính đoạn cho biết cả hạng và tổng số.
    if rank_agrees(claim, passage) and not old_rank(claim, passage) and not other_index(claim, passage):
        source, target = RANK.search(passage), RANK.search(claim)
        if "/" in source[0] and "/" not in target[0] and not missing_names(claim, passage):
            claim = claim[:target.start()] + source[0] + claim[target.end():]
    return claim


def missing_names(claim, passage):
    """Phần tên riêng của mệnh đề không có trong đoạn, từ 0 đến 1."""
    have = set(re.findall(r"\w+", normalize("NFC", passage).lower()))
    tokens = [w.lower() for name in names(claim) for w in name.split()]
    return sum(w not in have for w in tokens) / len(tokens) if tokens else 0.


KIND_OF_NAME = re.compile(r"^(?:(?:tỉnh|thành phố|tp|quận|huyện|thị xã|xã|phường|ông|bà|anh|chị|đội tuyển|tuyển|công ty|tập đoàn|trường|bệnh viện|đại học|sân bay|cầu|cảng)\s+)+", re.I)


ABROAD = re.compile(r"(?<!\w)(?:Mỹ|Hoa Kỳ|Trung Quốc|Nga|Nhật Bản|Nhật|Hàn Quốc|Triều Tiên|Ấn Độ|Thái Lan|Lào|Campuchia|Myanmar|Malaysia|Indonesia|Singapore|Philippines|Brunei|Timor|"
                    r"Úc|Australia|New Zealand|Anh|Pháp|Đức|Italy|Ý|Tây Ban Nha|Bồ Đào Nha|Hà Lan|Bỉ|Thụy Sĩ|Thụy Điển|Na Uy|Đan Mạch|Phần Lan|Ba Lan|Ukraine|Thổ Nhĩ Kỳ|Hy Lạp|Áo|Hungary|"
                    r"Israel|Iran|Iraq|Syria|Lebanon|Palestine|Ả Rập|Saudi|Qatar|UAE|Ai Cập|Nam Phi|Nigeria|Canada|Mexico|Brazil|Argentina|Chile|Cuba|Venezuela|Pakistan|Bangladesh|"
                    r"châu Âu|châu Á|châu Phi|châu Mỹ|ASEAN|EU|thế giới|toàn cầu|quốc tế)(?!\w)")
LOCAL = re.compile(r"(?<!\w)(?:[Tt]ỉnh|[Tt]hành phố|TP\.?|[Hh]uyện|[Qq]uận|[Xx]ã|[Pp]hường|UBND|HĐND)\s+(?=[" + UP + r"])|(?<!\w)(?:Hà Nội|TPHCM|Đà Nẵng|Hải Phòng|Cần Thơ|Huế|Sài Gòn)(?!\w)")


def at_home(claim, passage):
    """Bỏ "Việt Nam" khỏi mệnh đề khi đoạn không nhắc nước nào và cũng không nói riêng một địa phương.

    Báo trong nước viết "Quốc hội thông qua", "cả nước còn 34 tỉnh" mà không ghi "Việt Nam". Thiếu chữ đó không phải thiếu chủ thể.
    """
    claim, passage = normalize("NFC", claim), normalize("NFC", passage)
    if "Việt Nam" not in claim or re.search(r"(?<!\w)Việt(?!\w)", passage) or ABROAD.search(passage) or ABROAD.search(claim) or LOCAL.search(passage):
        return claim
    rest = re.sub(r"\s*(?:(?:của|ở|tại) )?Việt Nam(?!\w)", "", claim).strip(" ,")
    return rest[:1].upper() + rest[1:] if len(rest.split()) >= 4 else claim


def lookalike(claim, passage):
    """Đoạn nêu một tên gần giống thay cho tên trong mệnh đề: Quảng Ninh thay Quảng Nam, Nguyễn Mạnh Hùng thay Nguyễn Văn Hùng.

    Từng tiếng của tên có thể rải rác trong đoạn nên missing_names không thấy thiếu.
    """
    bare = lambda name: re.sub(rf"^(?:[{UP}]{{2,}}\s+)+(?=\S)", "", KIND_OF_NAME.sub("", name)).lower().split()
    text = " ".join(re.findall(r"\w+", normalize("NFC", passage).lower()))
    theirs = [n for n in map(bare, names(passage)) if n]
    # Báo trong nước thường không nhắc "Việt Nam", vắng tên nước không phải là nói về nơi khác.
    for ours in (n for n in map(bare, names(claim)) if 1 < len(n) < 5 and n != ["việt", "nam"]):
        if any(set(ours) <= set(n) for n in theirs) or re.search(rf"(?<!\w){re.escape(' '.join(ours))}(?!\w)", text):
            continue
        # Cùng số tiếng, chỉ khác đúng một tiếng, và đoạn không gọi tắt tên trong mệnh đề.
        like = [n for n in theirs if len(n) == len(ours) and sum(a != b for a, b in zip(ours, n)) == 1]
        if like and not any(set(n) < set(ours) and not any(set(n) <= set(o) for o in like) for n in theirs):
            return True
    return False


ROUNDS = tuple(re.compile(rf"(?<!\w)(?:{p})(?!\w)", re.I) for p in (
    "(?<!bán )(?<!tứ )(?<!vào )(?<!vé )chung kết|trận cuối|vô địch|đăng quang|lên ngôi|á quân", "bán kết", "tứ kết", "vòng bảng", "vòng loại", "(?:trận )?ra quân|trận mở màn|trận khai mạc"))


def other_round(claim, passage):
    """Câu nêu kết quả ở một vòng đấu, đoạn không nhắc vòng đó: thắng trận ra quân không phải là thắng chung kết."""
    if not re.search(rf"(?<!\w)(?:{BEAT}|thắng|thua|hòa|hoà|thất bại|vượt qua)(?!\w)", claim, re.I):
        return False
    asked = [r for r in ROUNDS if r.search(claim)]
    return bool(asked) and not any(r.search(passage) for r in asked)


# "Tháng Tám" viết bằng chữ, như trong báo cáo của Cục Thống kê. "Tháng năm 2026" và "mỗi tháng ba lần" thì không phải tên tháng.
_MONTHS = {w: str(n) for n, w in enumerate("một hai ba tư năm sáu bảy tám chín mười".split(), 1)} | {"mười một": "11", "mười hai": "12"}
MONTH_WORD = re.compile(r"(?<!\w)(?P<lead>(?:[^\W_]+ )?)(?P<t>[Tt]háng) (?P<w>[Mm]ười (?:Một|một(?! (?:số|loạt|phần|nửa|vài)(?!\w)))|[Mm]ười [Hh]ai|[Mm]ột|[Hh]ai|[Bb]a|[Tt]ư|Năm|[Ss]áu|[Bb]ảy|[Tt]ám|[Cc]hín|[Mm]ười)"
                        r"(?!\w)")
_MONTH_ENDS = re.compile(r"\s*(?:$|[,.;:/)]|(?:năm|và|so|tăng|giảm|đạt|ước)(?!\w))")


def month_digits(text):
    """Tên tháng viết bằng chữ đổi sang số, giữ nguyên độ dài câu để vị trí không lệch (H-38)."""
    def turn(m):
        lead = m["lead"].strip().lower()
        counted = (lead.isdigit() or lead in WORDS) and not text[:m.start()].lower().rstrip().endswith("ngày")
        if counted or lead in ("mỗi", "mấy", "vài") or not m["w"][0].isupper() and not _MONTH_ENDS.match(text, m.end()):
            return m[0]
        return f'{m["lead"]}{m["t"]} {_MONTHS[m["w"].lower()].ljust(len(m["w"]))}'
    return MONTH_WORD.sub(turn, text)


def months(text):
    """Tháng và năm được nêu, kể cả trong ngày đầy đủ."""
    text = month_digits(text)
    found = {m for _, m in dates(text).values()}
    found |= {int(m[1]) for m in re.finditer(r"\btháng (\d{1,2})(?!\d)", text, re.I) if 1 <= int(m[1]) <= 12}
    return found, set(re.findall(r"(?<!\d)((?:19|20)\d\d)(?![\d.,]\d)", text))


# Năm trong tên văn bản không phải năm xảy ra sự việc: "phiên họp Công ước 2003 diễn ra tại Rabat ngày 29/11".
DOC_YEAR = re.compile(r"(?<!\w)(?:Công ước|Bộ luật|Luật|Hiến pháp|Nghị định|Nghị quyết|Nghị định thư|Thông tư|Hiệp định|Hiệp ước|Quy hoạch|Chiến lược|Chương trình)"
                      r"(?: [^\W\d_]+){0,6}(?: số [\w/.-]+)? (?:năm )?(?:19|20)\d\d(?![\w/-]|[.,]\d)")


def same_day(claim, passage):
    """Đoạn nêu đúng ngày, tháng của mệnh đề và không gắn ngày đó với năm khác. Các mốc còn lại trong đoạn là chuyện phụ."""
    ours = [(d, m, y) for _, _, d, m, y in stamps(claim) if d and m]
    return any(d == a and m == b and (y is None or c is None or y == c) for _, _, d, m, y in stamps(passage) for a, b, c in ours)


PARTS = {"sáng": 0, "trưa": 1, "chiều": 2, "tối": 3, "đêm": 4}
PART_OF_DAY = re.compile(rf"(?<!\w)({'|'.join(PARTS)})(?= (?:ngày |nay|qua|\d))", re.I)


def near_hour(claim, passage):
    """Cùng ngày, chỉ lệch một buổi liền kề: báo viết "chiều 25/8", câu viết "tối 25/8". Chưa đủ để coi là trái nhau."""
    ours, theirs = ({PARTS[m[1].lower()] for m in PART_OF_DAY.finditer(t)} for t in (claim, _nearest(claim, passage)))
    return len(ours) == 1 and bool(theirs) and not ours & theirs and min(abs(a - b) for a in ours for b in theirs) == 1 and same_day(claim, passage)


TODAY = re.compile(r"(?<!\w)(?:hôm nay|(?:sáng|trưa|chiều|tối|đêm|ngày) nay|vừa xong)(?!\w)", re.I)
YESTERDAY = re.compile(r"(?<!\w)(?:hôm qua|(?:sáng|trưa|chiều|tối|đêm|ngày) qua)(?!\w)", re.I)


def told_today(ours, passage, day):
    """Đoạn viết "sáng nay", "hôm qua" và ngày đăng cho biết đó chính là ngày trong mệnh đề."""
    try:
        out = date.fromisoformat((day or "")[:10])
        gaps = {(out - date(y or out.year, m, d)).days for d, m, y in ours}
    except ValueError:
        return False
    return 0 in gaps and bool(TODAY.search(passage)) or 1 in gaps and bool(YESTERDAY.search(passage))


def day_unsaid(claim, passage, day=""):
    """Mệnh đề nêu một ngày mà đoạn không nêu. "Tháng 12" chưa xác nhận "ngày 18/12", và bài đăng ngày 5 thường kể việc của ngày 4."""
    ours = [(d, m, y) for _, _, d, m, y in stamps(claim) if d and m]
    return bool(ours) and not same_day(claim, passage) and not told_today(ours, passage, day)


def month_unsaid(claim, passage, title="", day=""):
    """Mệnh đề ghi "tháng 2/2023" mà đoạn, tựa bài và tháng đăng bài đều không cho biết tháng đó."""
    ours = {(m, y) for _, _, d, m, y in stamps(claim) if m and not d}
    told = {m for text in (passage, title) for _, _, _, m, _ in stamps(text) if m}
    return any(m not in told and (day or "")[:7] != f"{y or (day or '')[:4]}-{m:02}" for m, y in ours)


def other_day(claim, passage):
    """Hai bên cùng nêu ngày, tháng hoặc năm nhưng không mốc nào trùng."""
    if same_day(claim, passage):
        return False
    if not DOC_YEAR.search(claim):
        passage = DOC_YEAR.sub(" ", passage)
    pairs = [(set(dates(claim).values()), set(dates(passage).values())), *zip(months(claim), months(passage))]
    return any(a and b and not a & b for a, b in pairs)


SEASON = re.compile(r"(?<!\d)((?:19|20)\d\d)\s?[/–-]\s?((?:19|20)?\d\d)(?![\d/-])")


def other_season(claim, passage):
    """Mùa 2025/26 và mùa 2024 - 2025 là hai mùa khác nhau dù cùng có chữ 2025."""
    ours, theirs = ({int(a) for a, b in SEASON.findall(t) if int(b[-2:]) == (int(a) + 1) % 100} for t in (claim, passage))
    return bool(ours and theirs) and not ours & theirs


TERM = re.compile(r"(?<!\w)(Quốc hội|Trung ương|Hội đồng nhân dân|HĐND|Đại hội)(?: [^\W\d_]+){0,3}? khóa ([IVXLC]+|\d+)(?!\w)")


def other_term(claim, passage):
    """Cùng một cơ quan nhưng khác khóa: Quốc hội khóa XV bầu ai không cho biết khóa XVI bầu ai."""
    ours, theirs = ({(body, term) for body, term in TERM.findall(normalize("NFC", t))} for t in (claim, passage))
    return any(theirs_of and term not in theirs_of for body, term in ours for theirs_of in [{t for b, t in theirs if b == body}])


SEAT = re.compile(rf"(?P<who>[{UP}][\w-]*(?: [{UP}][\w-]*)+)(?: (?!và|còn|không|chưa)[{LOW}]+){{0,3}}? (?:giữ chức(?: vụ)?|giữ cương vị|đảm nhiệm|nhậm chức|làm) "
                  rf"(?P<seat>[^,;.]+?)(?=[,;.]|$| (?:và|còn) (?:(?:ông|bà|đồng chí) )?[{UP}]| (?:vào|từ|trong|ngày|tháng|năm|nhiệm kỳ|khóa|sáng|chiều|tối|thay)(?!\w))")
SWAPPED = re.compile(r"(?<!\w)(?:thay|thế chỗ|kế nhiệm|tiền nhiệm|nguyên|cựu|rời|thôi|miễn nhiệm|nghỉ hưu|bàn giao)(?!\w)", re.I)


def other_seat(claim, passage):
    """Đoạn kể việc bổ nhiệm người khác vào chức khác: "bầu ông B làm Chủ tịch Quốc hội" không trái với "bầu ông A làm Chủ tịch nước".

    Muốn trái thì đoạn phải nhắc đúng người hoặc đúng chức nêu trong mệnh đề. Câu có hai người thì xét từng cặp người và chức.
    """
    if NEGATIVE.search(claim.lower()) or NEGATIVE.search(passage.lower()):
        return False
    pairs = [(missing_names(m["who"], passage) == 0, m["seat"].lower() in passage.lower()) for m in SEAT.finditer(normalize("NFC", claim))]
    if not pairs:
        return False
    # Đủ cả người lẫn chức chỉ được coi là khớp khi còn cặp khác để xét và đoạn không nói về việc thay người.
    return all(not who and not seat or who and seat and len(pairs) > 1 and not SWAPPED.search(passage) for who, seat in pairs)


_CORE = re.compile(r"(?<!\w)(?:tp|tỉnh|nước|quận|huyện|xã|phường|nhiệm kỳ|khóa|cộng hòa|chính phủ|việt nam)(?!\w).*$")


def _seat(text):
    """(chức vụ đã thống nhất cách viết, tên nơi): "Chủ tịch Ủy ban nhân dân thành phố Hà Nội" thành ("chủ tịch ubnd", {"hà nội"})."""
    where = {re.sub(r"^(?:TP|Thành phố)[. ]*", "", n).lower() for n in re.findall(rf"(?:TP|[Tt]hành phố|tỉnh|quận|huyện|xã|phường)[. ]*((?:[{UP}][\w]*)(?: [{UP}][\w]*)*)", text)}
    text = re.sub(r"ủy ban nhân dân|uỷ ban nhân dân", "ubnd", text.lower())
    text = re.sub(r"(?<!\w)(?:tp\.? ?|thành phố )", "tp ", re.sub(r"hội đồng nhân dân", "hđnd", text) + " ")
    return " ".join(_CORE.sub("", text).split()), where - {""}


def same_seat(claim, passage):
    """Đoạn kể chính người đó được bầu, bổ nhiệm vào chính chức đó, kể cả "tiếp tục giữ chức": không trái với mệnh đề."""
    ours = list(SEAT.finditer(normalize("NFC", claim)))
    if len(ours) != 1 or NEGATIVE.search(claim.lower()) or other_day(claim, passage):
        return False
    (seat, where), who = _seat(ours[0]["seat"]), re.escape(ours[0]["who"])
    # "Trước khi được bổ nhiệm Thứ trưởng, ông A trải qua…" đã thừa nhận việc bổ nhiệm.
    for m in re.finditer(rf"(?:trước|sau|từ|kể từ) khi (?:được )?(?:bầu|bổ nhiệm|phê chuẩn|nhậm chức)(?: làm| giữ chức(?: vụ)?)? (?P<seat>[^,;.]+), (?:(?:tân )?(?:ông|bà|đồng chí) )?{who}(?!\w)", normalize("NFC", passage), re.I):
        theirs, there = _seat(m["seat"])
        if theirs == seat and not (where and there and not where & there):
            return True
    for sentence in re.split(r"(?<=[!?…;])\s+|(?<=[^\W\d]{3}\.)\s+", normalize("NFC", passage)):
        for m in re.finditer(rf"(?<!\w){who}(?!\w)(?P<gap>.{{0,170}}?)(?<!\w)(?:giữ chức vụ|giữ chức|giữ cương vị|đảm nhiệm|nhậm chức|làm) (?P<seat>[^,;]+?)(?=[,;]|\.?$|\.\s| (?:và|còn|thay|sau) )", sentence):
            theirs, there = _seat(m["seat"])
            if (theirs == seat and not (where and there and not where & there) and not DENY.search(m["gap"])
                    and not re.search(rf"(?<!\w)(?:thôi|miễn nhiệm|rời|nghỉ hưu|(?:ông|bà|đồng chí) [{UP}])", m["gap"])):
                return True
    return False


# Chức danh có nhiều người cùng giữ. Người này giữ chức không loại trừ người kia (H-38).
SHARED_POST = re.compile(r"(?<!\w)(?P<post>thứ trưởng|phó (?:thủ tướng|chủ tịch|chủ nhiệm|tổng (?:giám đốc|biên tập|thanh tra|cục trưởng|thư ký)|giám đốc|cục trưởng|vụ trưởng|viện trưởng|chánh án|trưởng ban|bí thư|hiệu trưởng|tư lệnh|đại sứ)|ủy viên|uỷ viên|đại biểu|trợ lý|thành viên)\s+(?P<body>[^,;.]+?)"
                         r"(?=[,;.]|$| (?:vào|từ|trong|ngày|tháng|năm|nhiệm kỳ|khóa|sáng|chiều|tối|thay|và)(?!\w))", re.I)


REPLACED = re.compile(r"(?<!\w)(?:thay|thay thế|kế nhiệm|bàn giao|thôi giữ|miễn nhiệm|cách chức|nghỉ hưu|từ chức)(?!\w)", re.I)


def shared_post(claim, passage):
    """Đoạn nêu người khác giữ đúng chức danh nhiều người giữ, hoặc kể danh sách những người giữ: không trái với mệnh đề."""
    ours = list(SHARED_POST.finditer(normalize("NFC", claim)))
    if len(ours) != 1 or NEGATIVE.search(claim) or DENY.search(_nearest(claim, passage)):
        return False
    flat = lambda t: " ".join(t.lower().replace("uỷ", "ủy").split())
    post, body, text = flat(ours[0]["post"]), flat(ours[0]["body"]), flat(normalize("NFC", passage))
    if REPLACED.search(text) and any(flat(n) in text for n in names(claim)):
        return False
    return f"{post} {body}" in text or body in text and bool(re.search(rf"(?<!\w)(?:gồm|các|cùng|\d+|hai|ba|bốn|năm|sáu) (?:\w+ ){{0,3}}?{re.escape(post)}(?!\w)", text))


# Đạt hay không đạt chỉ tiêu: đoạn phải nói kết quả so với chỉ tiêu, không chỉ nhắc chỉ tiêu hoặc thành tích.
GOAL_MET = re.compile(r"(?<!\w)(?:đạt|hoàn thành|vượt|chạm|lỡ|hụt|dưới|kém|bằng|thấp hơn|cao hơn|hơn)(?: (?:[^\W\d_]+|[\d.,]+ ?%)){0,4}? (?:chỉ tiêu|mục tiêu|kế hoạch)(?!\w)|(?:chỉ tiêu|mục tiêu|kế hoạch)(?: [\w,]+){0,8}? (?:không|chưa|đã|bất) (?:được )?(?:đạt|hoàn thành|thành|vượt)(?!\w)", re.I)
SET_GOAL = re.compile(r"(?<!\w)(?:đặt|đề ra|xác định|giao|đăng ký|hướng tới|phấn đấu|quyết tâm|nhằm|để|sẽ|cần|muốn)(?: [\w%.,]+){0,5}? (?:chỉ tiêu|mục tiêu|kế hoạch)(?!\w)", re.I)


SHORT_OF = re.compile(r"(?<!\w)(?:không|chưa|chẳng|ít hơn|thấp hơn|kém|hụt|lỡ|dưới|bất thành)(?!\w)", re.I)


def goal_side(text):
    """True khi câu nói đã đạt chỉ tiêu, False khi nói không đạt, None khi không nói hoặc nói cả hai."""
    sides = set()
    for s in re.split(r"(?<=[.!?…;])\s+", text):
        for m in GOAL_MET.finditer(s):
            told = s[max(0, m.start() - 12, s.rfind(",", 0, m.start()) + 1):m.end()]
            # "Mới đạt 72% chỉ tiêu" là chưa đạt. "Đạt 8,5%, vượt kế hoạch" thì 8,5% không phải tỷ lệ của kế hoạch.
            share = re.search(r"(?<!\w)(?:bằng|đạt|hoàn thành)(?: (?!vượt)[^\W\d_]+){0,2}? (\d+)(?:[.,]\d+)? ?%(?: (?!vượt|cao|thấp|hơn|không|chưa|đạt|hoàn|dưới|kém)[^\W\d_]+){0,2}? (?:chỉ tiêu|mục tiêu|kế hoạch)", told, re.I)
            sides.add(int(share[1]) >= 100 if share else not SHORT_OF.search(told))
    return sides.pop() if len(sides) == 1 else None


def goal_agrees(claim, passage):
    """True khi hai bên cùng nói đạt hoặc cùng nói không đạt chỉ tiêu, False khi ngược nhau, None khi không rõ."""
    ours, theirs = goal_side(claim), goal_side(passage)
    return None if ours is None or theirs is None else ours == theirs


def goal_only(claim, passage):
    """Mệnh đề nói đã đạt hoặc không đạt chỉ tiêu, còn đoạn chỉ nêu chỉ tiêu hoặc thành tích đang có."""
    if not GOAL_MET.search(claim) or SET_GOAL.search(claim):
        return False
    return not any(GOAL_MET.search(s) and not SET_GOAL.search(s) for s in re.split(r"(?<=[.!?…;])\s+", passage))


AGGREGATE = re.compile(r"(?<!\w)(?:tổng tỷ số|tổng tỉ số|chung cuộc)(?!\w)(?:[^.\d]{0,30}?)(\d{1,2})\s?-\s?(\d{1,2})(?!\d)", re.I)


def leg_only(claim, passage):
    """Mệnh đề nói tổng tỷ số hai lượt: đoạn chỉ nêu tỷ số một lượt, hoặc nêu đúng tổng đó, thì không trái."""
    ours = {frozenset(m) for m in AGGREGATE.findall(claim)}
    theirs = {frozenset(m) for m in AGGREGATE.findall(passage)}
    if not ours or theirs and not ours & theirs:
        return False
    won = {m[1].lower() for m in _AGGREGATE_WON.finditer(passage)}
    # Đúng tổng tỷ số nhưng của đội kia thì vẫn trái với mệnh đề.
    # Thua lượt về vẫn có thể thắng chung cuộc, nên kết quả một lượt không cho biết ai thắng tổng tỷ số.
    one_leg = bool(re.search(r"(?<!\w)lượt (?:đi|về)(?!\w)", passage, re.I))
    return not theirs or (one_leg or same_result(claim, passage) is not False) and not any(set(w.split()) & set(lose.split()) and not set(w.split()) & set(win.split()) for w in won for win, lose in results(claim))


GROUPED = re.compile(r"(?<!\w)(?:cùng|chung) bảng(?!\w)", re.I)


def same_group(claim, passage):
    """Mệnh đề nói các đội cùng bảng, đoạn kể đủ các đội đó gặp nhau hoặc cùng ở một bảng: không trái."""
    if len(set(re.findall(r"(?<!\w)[Bb]ảng ([A-Z])(?!\w)", passage))) > 1:
        return False  # đoạn kể nhiều bảng thì các đội có thể ở hai bảng khác nhau
    return (bool(GROUPED.search(claim)) and not NEGATIVE.search(claim.lower()) and not NEGATIVE.search(passage.lower()) and missing_names(claim, passage) == 0
            and bool(re.search(r"(?<!\w)(?:bảng [A-Z]|(?:cùng|chung) bảng|chạm trán|đối đầu|đối mặt|cùng với)(?!\w)", passage)))


def other_period(claim, passage):
    """Đoạn gắn với một năm cụ thể, còn mệnh đề không nói năm mà lệch con số. Có thể khác kỳ số liệu."""
    dated = re.search(r"(?:năm|quý\s+[ivx\d]+|tháng\s+\d+|/)\s*[/-]?\s*(?:19|20)\d\d", passage, re.I)
    return bool(dated and not re.search(r"\b(?:19|20)\d\d\b", claim) and unmatched(claim, passage))


def assumed(claim, passage):
    """Một bên chỉ nêu giả định, bên kia khẳng định."""
    word = re.compile(r"\b(?:nếu|giả sử|giả như|trong trường hợp)\b", re.I)
    if word.match(claim):
        return not word.search(passage)
    return bool(word.search(passage)) and not word.search(claim)


def aim(claim, passage):
    """Câu gần mệnh đề nhất trong đoạn chỉ nói về mục tiêu hay mức thưởng nếu đạt, chưa nói kết quả."""
    word = re.compile(r"(?<!\w)(?:mục tiêu|chỉ tiêu|tham vọng|kỳ vọng|hy vọng|dự đoán|thưởng(?=.*(?<!\w)(?:khi|nếu)(?!\w)))(?!\w)", re.I)
    near = re.sub(r"(?<!\w)(?:vượt|đạt|hoàn thành|vượt xa|cao hơn|thấp hơn|không đạt)(?: [\w%.,]+){0,2} (?:mục tiêu|chỉ tiêu|kỳ vọng|dự đoán)(?!\w)", " ", _nearest(claim, passage), flags=re.I)
    return not word.search(claim) and bool(word.search(near))


def _nearest(claim, passage):
    """Câu trong đoạn có nhiều chữ chung với mệnh đề nhất."""
    wanted = set(re.findall(r"\w+", claim.lower()))
    return max(re.split(r"(?<=[.!?…])\s+", passage), key=lambda s: len(wanted & set(re.findall(r"\w+", s.lower()))))


# Đề cử, đề xuất, mong muốn, khả năng: việc nằm sau các từ này chưa xảy ra. Nhóm sau chỉ nói việc sắp tới.
WISH = re.compile(r"(?<!\w)(?:đề cử|ứng cử|ứng viên(?! (?-i:[" + UP + r"]))|đề xuất|kiến nghị|đề nghị|ủng hộ|kêu gọi|vận động|mong muốn|mong|muốn|ước(?! (?:tính|tăng|giảm|đạt|khoảng|chừng|có|gần|hơn|trên|đến|lên|\d))|hy vọng|kỳ vọng|"
                  r"cân nhắc|xem xét|có thể|có lẽ|dường như|hình như|khả năng|nguy cơ|nghi do|nghi là|nghi ngờ|được cho là|tham vọng|mục tiêu|dự thảo|"
                  r"đàm phán|dự đoán|cơ hội|hứa|cam kết|đe dọa|dọa|cáo buộc|sẵn sàng|để ngỏ|ý định|thảo luận|bàn bạc|bàn về|bàn việc|nghiên cứu việc|"
                  r"tính đến việc|(?:lên|có) kế hoạch|tuyên bố (?:sẽ|giúp)|tìm cách|nỗ lực|cố gắng|(?<!thắng )(?<!thắng lợi )(?<!đầy )(?<!rất )(?<!cách )(?<!sức )thuyết phục(?! (?:trước|và|nhưng)(?!\w))|quan tâm|chào mua|tin đồn|đồn đoán|giả danh|giả mạo|mạo danh)(?!\w)", re.I)
# Hai từ này đứng trước hay sau nội dung đều có nghĩa là chưa xác nhận.
GUESS = re.compile(r"(?<!\w)(?:giả thiết|giả thuyết|giả định|nghi vấn|chưa (?:chính thức )?(?:được )?(?:rõ|xác định|xác nhận|kiểm chứng|xác thực|công bố))(?!\w)", re.I)
# Lời không có ai chịu trách nhiệm, dù báo có thuật lại.
NOBODY = re.compile(r"(?<!\w)(?:tài khoản (?:ẩn danh|lạ|mạng|facebook|tiktok|zalo|telegram|youtube)|(?:nguồn tin|người|bài đăng|bài viết) (?:ẩn danh|không rõ nguồn gốc|vô danh)|"
                    r"mạng xã hội (?:lan truyền|đồn|xôn xao|rộ lên)|(?:lan truyền|đồn thổi|lan tràn|rộ lên)(?: \w+){0,4}? (?:trên )?(?:mạng|facebook|tiktok|zalo)|truyền miệng|nghe đồn)(?!\w)", re.I)
SOON = re.compile(r"(?<!\w)(?:sẽ|(?<!tổng )sắp(?! (?:xếp|hạng|đặt)(?!\w))|dự kiến|dự định|lên kế hoạch|có kế hoạch|chuẩn bị|hướng tới|tiến tới)(?!\w)", re.I)
DONE = re.compile(r"(?<!\w)(?:đã|vừa)(?!\w)", re.I)
SETTLED = re.compile(r"(?<!\w)(?:đã|vừa|chính thức)(?: \w+){0,6} (?:thông qua|phê duyệt|chấp thuận|ban hành|có hiệu lực|đồng ý)(?!\w)", re.I)
REHEARSAL = re.compile(r"(?<!\w)(?:tổng duyệt|sơ duyệt|hợp luyện|tổng hợp luyện|diễn tập|chạy thử|tập luyện)(?!\w)", re.I)


def _own_clause(claim, tail, wanted):
    """Sau từ mong muốn còn một vế riêng nói trọn việc này: "Sau nhiều lần đề xuất, Quốc hội thông qua luật"."""
    total = len(wanted & set(re.findall(r"[^\W\d_]+", tail.lower())))
    for m in re.finditer(r",\s+|\s+(?:và|nhưng|rồi)\s+(?=[" + UP + r"])", tail):
        if total and len(wanted & set(re.findall(r"[^\W\d_]+", tail[m.end():].lower()))) == total:
            return True
    return False


SIDE = re.compile(r"(?<!\w)(?:nữ(?= (?-i:[" + UP + r"]))|(?<=đội )nữ|(?<=tuyển )nữ|(?<=bóng đá )nữ|(?<=đội )trẻ|(?<=tuyển )trẻ|futsal|(?<=đội )olympic|(?<=tuyển )olympic|olympic(?= việt nam)|u[.\s]?\d\d)(?!\w)", re.I)
TEAM = re.compile(r"(?<!\w)(?:đội|cầu thủ|bóng đá|sea games|cúp|cup|giải|huy chương|thắng|thua|hòa|vô địch|chung kết|bán kết)(?!\w)", re.I)


def other_side(claim, passage):
    """Đội nữ, đội U23 và đội tuyển quốc gia là các đội khác nhau."""
    if not TEAM.search(claim):
        return False
    a, b = ({re.sub(r"[.\s]", "", m.lower()) for m in SIDE.findall(t)} for t in (claim, _nearest(claim, passage)))
    return a != b and bool(a ^ b)


BEAT = r"thắng|đánh bại|hạ gục|hạ|vượt qua|(?<![Vv]òng )loại|quật ngã|khuất phục|[“'\"]?nhấn chìm[”'\"]?|đè bẹp|vùi dập|hủy diệt"
_WHO = rf"(?:U\.\d\d|[{UP}][\w-]*)(?: [{UP}][\w-]*)*"
_AGGREGATE_WON = re.compile(rf"({_WHO}) (?:[{LOW}]+ ){{0,3}}?(?:thắng|chiến thắng) (?:[{LOW}]+ ){{0,2}}?(?:tổng tỷ số|tổng tỉ số|chung cuộc)")
_ACTIVE = re.compile(rf"(?P<win>{_WHO})(?: (?!bị|để|không|chưa)[{LOW}]+){{0,2}} (?:{BEAT})(?: (?!bởi)[{LOW}]+){{0,3}} (?P<lose>{_WHO})")
_LOST = re.compile(rf"(?P<lose>{_WHO})(?: (?!không|chưa)[{LOW}]+){{0,2}} (?:thua|(?:thất bại|thúc thủ)(?: \d+\s?-\s?\d+)? trước)(?: (?!ở|tại|trong)[{LOW}]+){{0,3}} (?P<win>{_WHO})")
_FELL = re.compile(rf"[Tt]hất bại của (?:[{LOW}]+ ){{0,2}}(?P<lose>{_WHO}) trước (?:[{LOW}]+ ){{0,2}}(?P<win>{_WHO})")
_PASSIVE = re.compile(rf"(?P<lose>{_WHO})(?: [{LOW}]+){{0,2}} bị (?P<win>{_WHO}) (?:{BEAT})")


_BOARD = re.compile(rf"(?P<a>{_WHO})\s*[-–]\s*(?P<b>{_WHO})\s*:?\s+(?P<x>\d{{1,2}})\s?[-–]\s?(?P<y>\d{{1,2}})(?![-–/.\d])|"
                    rf"(?P<c>{_WHO})\s+(?P<u>\d{{1,2}})\s?[-–]\s?(?P<v>\d{{1,2}})\s+(?P<d>{_WHO})")


def scoreboard(text):
    """Cặp (thắng, thua) đọc từ bảng tỷ số không có động từ: "Tây Ban Nha - Argentina 1-0", "Tây Ban Nha 1-0 Argentina"."""
    found = set()
    for m in _BOARD.finditer(normalize("NFC", text)):
        a, b, x, y = (m["a"], m["b"], m["x"], m["y"]) if m["a"] else (m["c"], m["d"], m["u"], m["v"])
        if int(x) != int(y):
            found.add((a.lower(), b.lower()) if int(x) > int(y) else (b.lower(), a.lower()))
    return found


def results(text):
    """Các cặp (bên thắng, bên thua) nêu bằng tên riêng, đọc cả câu chủ động, bị động, "thua" và bảng tỷ số."""
    found = scoreboard(text)
    for sentence in re.split(r"(?<=[.!?…;])\s+", normalize("NFC", text)):
        for word in (_FELL, _PASSIVE, _LOST, _ACTIVE):
            hits = {(m["win"].lower(), m["lose"].lower()) for m in word.finditer(sentence)}
            if hits:
                found |= hits
                break
    return found


def same_result(claim, passage):
    """True khi hai bên nêu cùng bên thắng và bên thua, False khi ngược nhau, None khi không đọc được."""
    ours, theirs = results(claim), results(passage)
    like = lambda a, b: bool(set(a.split()) & set(b.split()))
    for w, l in ours:
        for x, y in theirs:
            if like(w, x) and like(l, y) and not (like(w, y) or like(l, x)):
                return True
            if like(w, y) and like(l, x) and not (like(w, x) or like(l, y)):
                return False
    return None


OUTCOME = re.compile(rf"(?<!\w)(?:{BEAT}|thua|thất bại|hòa|hoà|tỷ số|tỉ số|đắc cử|đăng quang|vô địch|lên ngôi|dừng bước|bị loại|\d{{1,2}}\s?-\s?\d{{1,2}}(?![-/.\d]))(?!\w)", re.I)
COMING = re.compile(r"(?<!\w)(?:sẽ|(?<!tổng )sắp(?! (?:xếp|hạng|đặt)(?!\w))|buộc phải|cần|muốn|quyết|trước (?:trận|giờ)|hướng đến|hướng tới|cơ hội)(?!\w)[^.!?]*", re.I)


TO_FINAL = re.compile(r"(?<!\w)(?:(?:tiến|lọt|giành (?:vé|quyền)|đi|bước|ghi tên|góp mặt)(?: [\w-]+){0,2}? (?:chung kết|trận cuối)|chạm trán|sẽ gặp)(?!\w)", re.I)


def no_outcome(claim, passage):
    """Câu nói ai thắng ai, còn đoạn viết trước trận, hoặc chỉ kể chính bên thua trong câu đã thất bại. Cả hai đều không trái với câu."""
    ours = results(claim)
    if not ours or NEGATIVE.search(claim.lower()) or same_result(claim, passage) is False:
        return False
    # "hôm nay 21-3" là ngày, không phải tỷ số.
    # "Đánh bại Đức, Tây Ban Nha tiến vào chung kết gặp Anh": đoạn kể vòng trước, chưa biết kết quả chung kết.
    if TO_FINAL.search(passage) and "chung kết" in claim.lower() and not any(set(pair) == set(o) for pair in results(passage) for o in ours):
        return True
    told = COMING.sub(" ", re.sub(r"(?<!\w)(?:ngày|nay|mai|qua|sáng|chiều|tối|\() ?\d{1,2}\s?-\s?\d{1,2}(?!\d)", " ", passage))
    if not OUTCOME.search(told):
        return True
    beaten = re.search(r"(?<!\w)(?:thua|thất bại)(?!\w)", told, re.I) and not re.search(rf"(?<!\w)(?:{BEAT}|hòa|hoà)(?!\w)", told, re.I)
    return bool(beaten) and not results(passage) and any(re.search(rf"(?<!\w){re.escape(l)}(?!\w)", passage.lower()) for _, l in ours)


END = re.compile(r"(?<!\w)(?:chung kết|vô địch|đăng quang|á quân|hoàn thành|khánh thành|đi vào (?:hoạt động|khai thác|vận hành)|thông xe)(?!\w)", re.I)
MIDWAY = re.compile(r"(?<!\w)(?:bán kết|tứ kết|vòng bảng|vòng loại|lượt đi|đụng độ|chạm trán|đối đầu|đại chiến|sẽ gặp|vào chung kết|(?:thẳng tiến|tiến) (?:vào )?chung kết|"
                    r"góp mặt|trước (?:trận )?chung kết|khởi công|động thổ|thi công|đang (?:được )?xây|phần móng|giải phóng mặt bằng|chuẩn bị)(?!\w)", re.I)
CUP = re.compile(r"(?<!\w)(?:vô địch|đăng quang|á quân|về nhì|huy chương|vua phá lưới|chung kết)(?!\w)", re.I)
# "Ứng viên vô địch", "giải vô địch châu Á", "đương kim vô địch" không cho biết giải này ai thắng.
HOPED = re.compile(r"(?<!\w)(?:(?:ứng (?:viên|cử viên)|ngôi|chức|giải(?: đấu)?|mục tiêu|cơ hội|khả năng|hy vọng|đương kim|cựu|từng|đường đua|cuộc đua|tham vọng|"
                   r"giấc mơ|muốn|sẽ|có thể|để|hướng tới|nhắm|bảo vệ|chạm tay vào|tranh|đua)(?: [\w-]+){0,3}?|kế hoạch(?: [\w-]+){0,5}?) (?:vô địch|đăng quang)(?!\w)|"
                   r"(?<!\w)(?:cuộc đua|đường đua|danh sách|cạnh tranh|bảng xếp hạng|BXH|tới|đến|gần|cơ hội|tranh|đua)(?: [\w-]+){0,3}? vua phá lưới(?!\w)", re.I)
WON = re.compile(r"(?<!\w)(?:với|bảo vệ thành công|giành|đoạt|đạt(?: được)?|lên|bước lên|có|nhận|mang về|sở hữu|thâu tóm)(?: [\w-]+){0,3}? (?:ngôi|chức|danh hiệu|cúp|huy chương|HCV|HCB|HCĐ)(?!\w)", re.I)
OUT = re.compile(r"(?<!\w)(?:vô địch|vua phá lưới|đăng quang|á quân|về nhì|lên ngôi|đoạt cúp|nâng cúp|bị loại|dừng bước|thua(?= [^.]*chung kết))(?!\w)", re.I)


# "Thắng Argentina 1-0, để trở thành nhà vô địch": đã có tỷ số thì "để" nối kết quả, không phải ước muốn.
THEREBY = re.compile(r"((?<!\w)(?:thắng|đánh bại|hạ|vượt qua)(?!\w)[^.!?]*?\d\s?-\s?\d[^.!?]*?),? để (?=(?:trở thành|lên|đăng quang|giành|đoạt|vô địch)(?!\w))", re.I)
NEEDED = re.compile(r"(?<!\w)(?:cần|phải|nếu|sẽ|muốn|dự đoán|có thể)(?!\w)", re.I)
# Chung kết mới có hai đội, chưa đá.
FINALISTS = re.compile(r"(?<!\w)(?:(?:giành|đoạt|có|lấy) (?:được )?(?:vé|quyền|suất) (?:vào |dự |đá )?(?:trận )?chung kết|(?:trận|cặp) (?:đấu )?chung kết[^.!?]{0,40} (?:đã )?được xác định)(?!\w)", re.I)


def undecided(claim, passage):
    """Câu nói ai vô địch, còn đoạn viết trước khi giải ngã ngũ nên không nêu kết quả. Đoạn đó không bác bỏ được."""
    # "Vòng chung kết giải vô địch U17 diễn ra tại Gia Lai" chỉ nêu tên giải, không nói ai thắng (H-38).
    if not CUP.search(re.sub(r"(?<!\w)vòng chung kết(?!\w)", " ", HOPED.sub(" ", claim), flags=re.I)) or NEGATIVE.search(claim.lower()):
        return False
    if re.search(rf"(?<!\w)(?:{BEAT})(?!\w)", claim, re.I) and re.search(rf"(?<!\w)(?:{BEAT}|thua|thất bại|tỷ số|tỉ số)(?!\w)", passage, re.I):
        return False
    if final_winner(passage):
        return False
    passage = " ".join(s if NEEDED.search(s) else THEREBY.sub(r"\1, ", s) for s in re.split(r"(?<=[.!?…])\s+", passage))
    if FINALISTS.search(passage):
        return not OUT.search(HOPED.sub(" ", HOLDER.sub(" ", passage)))
    return not (WON.search(passage) or OUT.search(HOPED.sub(" ", passage)))


TITLE = re.compile(r"(?<!\w)(?:vô địch|đăng quang|lên ngôi|đoạt cúp|nâng cúp|vương miện|ngôi vương|quán quân|HCV|huy chương vàng|danh hiệu)(?!\w)", re.I)
# "Giữ kỷ lục 7 lần vô địch", "nhà vô địch 2018" hay "cuộc đua vô địch" kể thành tích cũ hoặc tham vọng.
OLD_TITLE = re.compile(r"(?<!\w)(?:(?:\d+|một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười|nhiều) lần|từng|cựu|đương kim|cuộc đua|đường đua|tranh|ứng viên|cơ hội|hy vọng|mục tiêu|tham vọng|giấc mơ)"
                       r"(?: (?:chức|nhà|đã|từng|ngôi|giành))*(?: (?:vô địch|đăng quang|danh hiệu))(?: thế giới)?(?!\w)", re.I)


def no_title(claim, passage):
    """Câu nói ai vô địch mùa này, còn đoạn chỉ nhắc số lần vô địch trước đây hoặc một chặng thắng (H-35)."""
    if not TITLE.search(OLD_TITLE.sub(" ", claim)) or NEGATIVE.search(claim.lower()):
        return False
    return not TITLE.search(OLD_TITLE.sub(" ", passage)) and not final_winner(passage) and not WON.search(passage) and not FINAL.search(passage)


FINAL = re.compile(r"(?<!bán )(?<!tứ )(?<!vào )(?<!trước )(?<!trước trận )(?<!vé )(?<!suất )chung kết(?!\w)", re.I)
CHAMPION = re.compile(rf"(?P<who>{_WHO})(?: [{LOW}]+){{0,3}}? (?:vô địch|đăng quang|lên ngôi|đoạt cúp|nâng cúp)(?!\w)")


def final_winner(passage):
    """Cặp (thắng, thua) của trận chung kết khi đoạn nêu rõ: "Việt Nam thua Philippines 5-6 ở trận chung kết"."""
    return results(passage) if FINAL.search(passage) and not re.search(r"(?<!\w)(?:bán kết|tứ kết|vòng bảng)(?!\w)", passage, re.I) else set()


def champion(claim, passage):
    """True khi đoạn kể đội trong câu thắng trận chung kết, False khi đội đó thua, None khi đoạn không cho biết (H-35)."""
    m = CHAMPION.search(normalize("NFC", claim))
    if not m or NEGATIVE.search(claim.lower()):
        return None
    who = set(m["who"].lower().split())
    for win, lose in final_winner(passage):
        a, b = bool(who & set(win.split())), bool(who & set(lose.split()))
        if a != b:
            return a
    return None


MANY_TITLES = re.compile(r"(?<!\w)(?:Wimbledon|Roland Garros|Grand Slam|US Open|Australian Open|[Mm]ở rộng|quần vợt|cầu lông|bóng bàn|SEA Games|ASIAD|Asiad|Olympic|Paralympic)(?!\w)")
FIELD = re.compile(r"(?<!\w)(?:đơn|đôi) (?:nam nữ|nam|nữ)(?!\w)", re.I)


def another_title(claim, passage):
    """Giải có nhiều nội dung nên nhiều người cùng vô địch: "Alcaraz vô địch US Open" không trái với "Sabalenka vô địch US Open"."""
    m = CHAMPION.search(normalize("NFC", claim))
    if not m or not MANY_TITLES.search(claim):
        return False
    if missing_names(m["who"], passage) == 0:
        return False
    ours, theirs = ({f.lower() for f in FIELD.findall(t)} for t in (claim, passage))
    return not ours or bool(theirs) and not ours & theirs


# Việc nêu trong câu và các cách nói cùng nghĩa. Muốn ủng hộ thì đoạn phải nêu chính việc đó, không chỉ nhắc chuyện quanh nó.
ACTS = tuple((re.compile(rf"(?<!\w)(?:{a})(?!\w)", re.I), re.compile(rf"(?<!\w)(?:{b})(?!\w)", re.I)) for a, b in (
    ("đổ bộ", "đổ bộ|vào đất liền|vào bờ|cập bờ|tâm bão|quét qua|càn quét|đi vào|tràn vào|tấn công"),
    ("từ chức", "từ chức|rời ghế|rời chức|thôi (?:giữ )?chức|xin thôi|nghỉ chức"),
    ("qua đời", "qua đời|chết|mất|từ trần|thiệt mạng|tử vong|tạ thế|băng hà|tang lễ|quốc tang|di nguyện"),
    ("phá sản", "phá sản|vỡ nợ|giải thể"),
    ("ly hôn", "ly hôn|ly dị|chia tay|đường ai nấy đi"),
    ("kết hôn|cưới", "kết hôn|cưới|hôn lễ|thành hôn|vợ chồng|về chung một nhà"),
    ("đính hôn", "đính hôn|cầu hôn|hôn thê|hôn phu|vị hôn"),
    ("động đất", "động đất|địa chấn|rung chấn|rung lắc"),
    ("khởi công", "khởi công|động thổ|xây dựng|thi công|triển khai (?:thi công|xây)"),
    ("bị hủy|bị hoãn|hủy bỏ", "hủy|huỷ|hoãn|dừng|lùi|dời|không diễn ra|không tổ chức"),
    ("bị bắt|bắt giữ", "bắt|bắt giữ|tạm giam|tạm giữ|còng tay|sa lưới|dẫn giải|áp giải"),
))


# Công trình đã dùng được. "Khởi công", "dự kiến khai thác năm 2030" chưa phải là đã dùng.
OPENED = re.compile(r"(?<!\w)(?:(?:đưa|đi) vào (?:khai thác|vận hành|hoạt động|sử dụng)|(?:bắt đầu|chính thức) (?:khai thác|vận hành|hoạt động|phục vụ|chạy|thu phí)|khánh thành|thông xe|thông (?:toàn )?tuyến|"
                    r"(?:đón|chở|phục vụ)(?: [\w-]+){0,3}? (?:hành khách|khách|chuyến bay|chuyến tàu)|lăn bánh)(?!\w)", re.I)
IN_USE = re.compile(OPENED.pattern + r"|(?<!\w)(?:(?:đã|đang|được|sau khi|từ khi|trong quá trình) (?:khai thác|vận hành|phục vụ|hoạt động)|(?:khai thác|vận hành|hoạt động) (?:từ|ổn định|thương mại|chính thức|toàn tuyến)|khai trương|mở cửa|khởi hành|lượt (?:hành )?khách)(?!\w)", re.I)
PLANNED = re.compile(r"(?<!\w)(?:sẽ|(?<!tổng )sắp(?! (?:xếp|hạng|đặt)(?!\w))|dự kiến|dự định|mục tiêu|phấn đấu|quyết tâm|kế hoạch|sẵn sàng|chuẩn bị|hướng tới|yêu cầu|trước ngày|nhằm|để|nhu cầu)(?!\w)[^.!?]*", re.I)
PART = re.compile(r"(?<!\w)(?:đoạn|giai đoạn|thành phần|nhánh|gói thầu|hạng mục|mở rộng|kéo dài|nút giao|nhà ga)(?!\w)", re.I)


def not_open(claim, passage):
    """Câu nói công trình đã dùng được, còn đoạn mới nói khởi công, vốn hay ngày dự kiến."""
    # "Ngày 19.8 tới, cầu sẽ thông xe" hẹn đúng ngày nêu trong câu.
    if not DELAYED.search(passage) and set(dates(claim).values()) & set(dates(passage).values()):
        return False
    return bool(OPENED.search(claim)) and not PLANNED.search(claim) and not IN_USE.search(PLANNED.sub(" ", passage))


def still_ahead(claim, passage, day):
    """Câu nói công trình đã dùng được từ năm Y, còn bài đăng trong hoặc sau năm Y vẫn hẹn một năm muộn hơn."""
    (_, ours) = months(claim)
    if not not_open(claim, passage) or len(ours) != 1 or not day or day[:4] < min(ours) or PART.search(passage) and not PART.search(claim):
        return False
    due = [months(m[0])[1] for m in PLANNED.finditer(passage) if OPENED.search(m[0])]
    return any(due) and all(y > min(ours) for years in due for y in years)


EDITION = re.compile(rf"(?<!\w)((?:SEA Games|ASIAD|World Cup|Euro|Olympic|Olympiad|Asian Cup|Para Games|[{UP}][\w-]*(?: [{UP}][\w-]*)*) \d{{1,3}})(?![\w.,/-]\d|\w)")
HAPPENED = re.compile(r"(?<!\w)(?:khai mạc|bế mạc|diễn ra|tổ chức|kết thúc)(?!\w)", re.I)


def edition_ahead(claim, passage, day):
    """Câu nói "SEA Games 34 đã khai mạc tháng 9/2026", bài đăng sau tháng đó vẫn hẹn đúng kỳ này vào một mốc muộn hơn."""
    ours, when = set(EDITION.findall(normalize("NFC", claim))), [(y, m or 12) for *_, m, y in stamps(claim) if y]
    if not ours or len(when) != 1 or not HAPPENED.search(claim) or PLANNED.search(claim) or NEGATIVE.search(claim.lower()) or not day or day[:7] < "%d-%02d" % when[0]:
        return False
    # Năm nay thì bài chỉ viết "tháng 9", nên mốc phải có đủ năm mới so.
    for s in re.split(r"(?<=[.!?…])\s+", normalize("NFC", passage)):
        due = [(y, m or 1) for *_, m, y in stamps(s) if y]
        if ours & set(EDITION.findall(s)) and HAPPENED.search(s) and (PLANNED.search(s) or len(due) == 1) and due and min(due) > when[0]:
            return True
    return False


DELAYED = re.compile(r"(?<!\w)(?:chưa|chậm|lùi|hoãn|dời|lỡ hẹn|đình trệ|đắp chiếu|không kịp|đóng cửa|ngừng|tạm dừng)(?!\w)", re.I)


def may_be_open(claim, passage, day):
    """Bài viết trước ngày khánh thành, hay kể đúng việc khánh thành, đều không trái với câu nói công trình đã mở."""
    if not OPENED.search(claim) or PLANNED.search(claim) or NEGATIVE.search(claim) or DELAYED.search(passage):
        return False
    ours = months(claim)[1]
    told = [months(x)[1] or {(day or "")[:4]} for x in re.split(r"(?<=[.!?…;])\s+", PLANNED.sub(" ", passage)) if IN_USE.search(x)]
    return not (ours and told and all(not ours & years for years in told))


LEAGUE = re.compile(r"(?<!\w)(?:thế giới|toàn cầu|châu (?:Á|Âu|Phi|Mỹ)|châu lục|khu vực|Đông Nam Á|cả nước|toàn quốc|bảng [A-L])(?!\w)")
CITY = r"(?:thành phố|TP\.?|thủ đô)"
HELD = re.compile(rf"(?<!\w)(?:tổ chức|diễn ra|đăng cai)(?!\w)[^.!?;]{{0,45}}?(?<!\w)(?:tại|ở) {CITY} ([{UP}][\w-]*(?: [{UP}][\w-]*)*)")
PLACED = re.compile(r"(?<!\w)(?:vị trí|hạng|xếp|đứng)(?: thứ)? (\d[\d.]*)(?!\w|[.,]\d)", re.I)
FIRST = re.compile(r"(?<!\w)(?:đứng đầu|dẫn đầu|đứng (?:thứ )?nhất|xếp (?:thứ|hạng) nhất|số (?:một|1))(?!\w)", re.I)


def lower_place(claim, passage):
    """Câu nói đứng đầu một bảng xếp hạng, đoạn về đúng bảng và đúng năm đó ghi thứ hạng khác."""
    if not FIRST.search(claim) or not re.search(r"(?<!\w)xếp hạng(?!\w)", claim, re.I) or missing_names(claim, passage) or months(claim)[1] - months(passage)[1]:
        return False
    ranks = {m[1] for m in PLACED.finditer(passage)}
    return len(ranks) == 1 and "1" not in ranks and not FIRST.search(passage)


def other_placing(claim, passage):
    """Cùng chủ thể, cùng năm, mỗi bên nêu đúng một thứ hạng và hai hạng khác nhau. Bảng xếp hạng khác phạm vi thì không so."""
    claim, passage = re.sub(r"^(?:Đoàn|Đội tuyển|Đội|Tuyển|Trường|Nước) (?=[" + UP + "])", "", normalize("NFC", claim)), normalize("NFC", passage)
    ours, theirs = ({m[1] for m in PLACED.finditer(t)} for t in (claim, passage))
    # Thứ hạng phải của chính chủ thể trong câu: tên riêng gần nhất đứng trước nó.
    who, whose = ([n for n in names(t[:PLACED.search(t).start()]) if t is claim or n not in names(claim)[1:]] if PLACED.search(t) else [] for t in (claim, passage))
    if not who or not whose or missing_names(who[-1], whose[-1]):
        return False
    return len(ours) == len(theirs) == 1 and ours != theirs and not missing_names(claim, passage) and not other_day(claim, passage) \
        and {m.lower() for m in LEAGUE.findall(claim)} == {m.lower() for m in LEAGUE.findall(passage)} and not re.search(r"(?<!\w)đồng hạng(?!\w)", passage, re.I)


def other_city(claim, passage):
    """Cùng một kỳ của sự kiện, câu nói tổ chức ở thành phố này, đoạn nói ở thành phố khác và không nhắc thành phố trong câu.

    Trả câu đã bỏ tên thành phố để đo đoạn có sát sự kiện hay không, vì tên nói sai thì không thể có trong đoạn đúng. Trả rỗng khi không phải.
    """
    claim, passage = normalize("NFC", claim), normalize("NFC", passage)
    ours = HELD.search(claim)
    theirs = {m[1] for m in HELD.finditer(passage)}
    if not ours or len(theirs) != 1 or not missing_names(ours[1], passage) or not months(claim)[1] <= months(passage)[1]:
        return ""
    event = claim[:ours.start(1)] + claim[ours.end(1):]
    return event if names(event) and not missing_names(event, passage) and not other_day(claim, passage) else ""


def without_amount(claim, passage):
    """Câu bỏ đi con số lệch, khi đoạn nêu một con số khác cùng đơn vị. Con số nói sai không thể có trong đoạn đúng,
    nên đo đoạn có sát sự việc hay không thì phải bỏ nó ra: "GDP năm 2024 tăng 8,09%" và "GDP năm 2024 tăng 7,09%". Trả rỗng khi không phải."""
    claim, passage = normalize("NFC", claim), normalize("NFC", passage)
    off = [row for row in unmatched(claim, passage) if MEASURES.get(row[2])]
    if len(off) != 1 or missing_names(at_home(claim, passage), passage) or other_day(claim, passage) or not months(claim)[1] <= months(passage)[1]:
        return ""
    if len({v for v, _, u in numbers(passage) if MEASURES.get(u) == MEASURES.get(off[0][2])}) != 1:
        return ""
    for m in NUMBER.finditer(claim):
        if numbers(claim[m.start():m.end() + 12])[:1] and numbers(claim[m.start():m.end() + 12])[0][0] == off[0][0]:
            unit = UNIT.match(claim, m.end())
            return claim[:m.start()] + claim[unit.end() if unit else m.end():]
    return ""


def contradicts(claim, passage):
    """Đoạn trái với câu ở điều đọc được trực tiếp: ai thắng ai, thứ hạng, hoặc thành phố tổ chức."""
    return other_placing(claim, passage) or bool(other_city(claim, passage)) or lower_place(claim, passage) or same_result(claim, passage) is False and not missing_names(claim, passage)


HOSTS = re.compile(r"(?<!\w)(?:đăng cai|(?:là |làm |nước |đội |vai trò )chủ nhà)(?!\w)", re.I)


def not_host(claim, passage):
    """Cử đội tham dự không phải là đăng cai. Đoạn phải gọi bên đó là chủ nhà, hoặc nói việc được tổ chức ở đó."""
    m = HOSTS.search(claim)
    if not m or re.search(r"(?<!\w)(?:đăng cai|chủ nhà|(?:nơi|địa điểm|quyền|nước) tổ chức)(?!\w)", passage, re.I):
        return False
    who = names(claim[:m.start()])
    return not any(re.search(rf"(?<!\w)(?:tại|ở) [^.!?]{{0,60}}{re.escape(w)}(?!\w)|{re.escape(w)}(?: [\w-]+){{0,3}} tổ chức(?!\w)", passage) for w in who)


def act_missing(claim, passage):
    """ "Hà Nội ứng phó siêu bão" không cho biết bão đã đổ bộ vào Hà Nội."""
    return not_open(claim, passage) or not_host(claim, passage) or any(ours.search(claim) and not theirs.search(passage) for ours, theirs in ACTS)


SUCCEEDS = r"(?:kế vị|kế nhiệm|thay thế|lên thay|thay cho|thay)"
_TITLE = r"(?: (?:cho|vị trí của|ghế của|người tiền nhiệm|cố|cựu|ông|bà|[Tt]ổng thống|[Tt]hủ tướng|[Gg]iáo hoàng|[Cc]hủ tịch|[Bb]ộ trưởng|HLV))*"
_PERSON = rf"((?:[{UP}][\w-]*)(?: [{UP}][\w-]*)*)"
FOLLOWS = re.compile(rf"(?<!\w){SUCCEEDS}{_TITLE} {_PERSON}")
FORMER = re.compile(rf"{_PERSON},? (?:là )?(?:người )?tiền nhiệm|(?<!\w)tiền nhiệm(?: của (?:ông|bà|mình))?(?:,| là){_TITLE} {_PERSON}")


def same_successor(claim, passage):
    """ "Bà S thay ông Z làm Thủ tướng": đoạn gọi ông Z là người tiền nhiệm thì hợp với câu, đoạn không nhắc người tiền nhiệm thì không trái (H-35)."""
    found = FOLLOWS.search(claim)
    who = found and (names(claim[:found.start()]) or re.findall(rf"(?<!\w)(?:[Ôô]ng|[Bb]à) ([{UP}][\w-]*)", claim[:found.start()]))
    if not who or not all(w in passage.split() or w in re.findall(r"[\w-]+", passage) for w in who[0].split()[-1:]):
        return False
    before = [m[1] for m in FOLLOWS.finditer(passage) if not m[1].startswith("Thánh")] + [m[1] or m[2] for m in FORMER.finditer(passage)]
    before += re.findall(rf"(?<!\w)tiền nhiệm(?: của (?:ông|bà|mình))?(?:,| là){_TITLE} {_PERSON}", passage)
    ours = set(found[1].lower().split())
    if before:
        return any(ours & set(b.lower().split()) for b in before)
    return missing_names(found[1], passage) == 1


KNOCKED_OUT = re.compile(r"(?<!\w)(?:dừng bước|bị loại|dừng chân|thua|thất bại)(?!\w)", re.I)


def won_instead(claim, passage):
    """Câu nói một đội dừng bước, còn đoạn kể chính đội đó thắng trận này."""
    out = KNOCKED_OUT.search(claim)
    return bool(out) and any(win in claim[:out.start()].lower() and not KNOCKED_OUT.search(passage) for win, _ in results(passage))


HOUSES = ("hạ viện", "thượng viện")


def other_house(claim, passage):
    """Dự luật qua cả hai viện: "Thượng viện thông qua" không trái với "Hạ viện thông qua"."""
    ours = [h for h in HOUSES if h in claim.lower()]
    if len(ours) != 1:
        return False
    other = HOUSES[ours[0] == HOUSES[0]]
    against = r"(?:bác|không thông qua|chặn|phản đối|hoãn|thất bại)"
    if re.search(rf"(?<!\w){against}(?!\w)", claim, re.I):
        against = r"(?<!không )(?:thông qua|tán thành|phê chuẩn)"
    return other in passage.lower() and not re.search(rf"{ours[0]}(?: \w+){{0,4}}? {against}(?!\w)|(?:thất bại|bị bác|bị chặn)(?: \w+){{0,2}}? {ours[0]}", passage, re.I)


def other_doer(claim, passage):
    """Đoạn chỉ kể người khác, đội khác làm việc mà nhiều bên cùng làm được: "Ghana giành vé" không trái với "Haiti giành vé"."""
    from .tach_y import VERB
    if one_answer(claim):
        return False
    verb = VERB.search(normalize("NFC", claim))
    who = names(claim[:verb.start()]) if verb else []
    tail = re.findall(rf"(?<=[{LOW}] )[{UP}]\w*(?= *$)", claim[:verb.start()]) if verb else []
    who = [n for n in who or tail if n != "Việt Nam"]  # báo trong nước thường không nhắc tên nước mình
    return bool(who) and all(missing_names(n, passage) == 1 if names(n) else not re.search(rf"(?<!\w){re.escape(n)}(?!\w)", passage) for n in who)


EXPECTED = re.compile(r"(?<!\w)(?:dự kiến|dự báo|dự đoán|dự tính)(?!\w)", re.I)


def only_expected(claim, passage):
    """Dự báo trước khi việc xảy ra không bác bỏ được điều đã xảy ra: "dự kiến bão đổ bộ Hải Nam"."""
    return not EXPECTED.search(claim) and not SOON.search(claim) and bool(EXPECTED.search(_nearest(claim, passage)))


ONE_OF = re.compile(r"(?<!\w)(?:một|hai|ba|bốn|năm|\d+) trong (?:những|các|số|\d+|tốp|top)(?!\w)|(?<!\w)(?:nằm trong|lọt|thuộc|vào) (?:top|tốp|nhóm)(?!\w)", re.I)


def one_of_many(claim, passage):
    """ "Một trong những trường hàng đầu" không có nghĩa là đứng đầu."""
    if ONE_OF.search(claim) or not (MOST.search(claim) or TOP.search(claim)):
        return False
    ours = {m.lower() for m in MOST.findall(claim)}
    ranked = lambda text: TOP.search(text) or ours & {m.lower() for m in MOST.findall(text)}
    # Bỏ cụm "một trong những … hàng đầu" rồi xem còn chỗ nào nói đứng đầu không.
    rest = re.sub("(?:" + ONE_OF.pattern + r")(?: [\w-]+){0,10}? (?:hàng đầu|dẫn đầu|đứng đầu|\w+ nhất)(?!\w)", " ", passage, flags=re.I)
    return rest != passage and not ranked(rest)


INITIALS = re.compile(rf"(?<!\w)(?:[{UP}]\.){{1,3}}[{UP}]?(?!\w)")


def other_initials(claim, passage):
    """Người chỉ nêu bằng chữ viết tắt: T.Đ.T và Đ.T.T là hai người."""
    a, b = ({m.strip(".") for m in INITIALS.findall(t)} - {"TP", "Q", "P"} for t in (claim, passage))
    return bool(a and b) and not a & b


SAYS = re.compile(r"(?<!\w)(?:cho biết|cho rằng|cho hay|nói rằng|khẳng định|tuyên bố|nhận định|chia sẻ|xác nhận|thông báo)(?!\w)", re.I)
# Danh xưng trống, không cho biết ai nói.
_PLAIN = set("theo ông bà anh chị em cô vị người của và tại ở đã sẽ cũng thì vừa mới này đó là các những một".split())


def other_speaker(claim, passage):
    """Câu gán lời cho người này, đoạn gán cho người khác: "Chủ tịch hội nghị" và "một quan chức"."""
    m = SAYS.search(claim)
    if not m or not SAYS.search(passage) or len(claim[:m.start()].split()) > 14:
        return False
    who = [w for w in re.findall(r"\w+", claim[:m.start()].lower()) if w not in _PLAIN]
    pairs = [" ".join(w) for w in zip(who, who[1:])] or who
    where = " ".join(re.findall(r"\w+", passage.lower()))
    return bool(pairs) and sum(w not in where for w in pairs) / len(pairs) >= .5


HEARSAY = re.compile(r"(?<!\w)(?:cho rằng|tin rằng|cáo buộc|nghi ngờ|phỏng đoán|suy đoán)(?!\w)", re.I)


UNCONFIRMED = re.compile(r"(?<!\w)(?:chưa|không|từ chối) (?:\w+ ){0,2}?(?:bình luận|xác nhận|kiểm chứng|có bằng chứng|đưa ra bằng chứng)(?!\w)", re.I)


def opinion_only(claim, passage):
    """Đoạn thuật lời suy đoán mà các bên chưa xác nhận, còn câu nói như sự thật."""
    if not UNCONFIRMED.search(passage):
        return False
    return not SAYS.search(claim) and not HEARSAY.search(claim) and not re.search(r"(?<!\w)theo(?!\w)", claim, re.I) and bool(HEARSAY.search(_nearest(claim, passage)))


ONLY_WHEN = re.compile(r"(?<!\w)chỉ (?:(?!một|hai|sau|trước|ngay|vài|ít)[^\W\d]+ ){0,4}?(?:khi|nếu)(?!\w)", re.I)


def conditional(claim, passage):
    """ "Lương chỉ cải thiện khi hoàn tất thủ tục" là điều kiện, chưa cho biết thủ tục đã xong."""
    found = ONLY_WHEN.search(near := _nearest(claim, passage))
    ours = set(re.findall(r"\w+", claim.lower()))
    # Phần trước chữ "chỉ" đã nói trọn câu thì điều kiện thuộc về việc khác.
    return bool(found) and len(ours & set(re.findall(r"\w+", near[:found.start()].lower()))) < .8 * len(ours) and not re.search(r"(?<!\w)(?:khi|nếu)(?!\w)", claim, re.I)


# Động từ chung, có trong đoạn cũng không cho biết là cùng một việc.
_BARE = set("là có được bị đã sẽ đang không chưa phải hết nằm gồm thuộc nhận về".split())
# Việc loại trừ nhau: đoạn nêu việc bên phải thì có cớ để bác bỏ câu nêu việc bên trái.
AGAINST = tuple((re.compile(rf"(?<!\w)(?:{a})(?!\w)", re.I), re.compile(rf"(?<!\w)(?:{b})(?!\w)", re.I)) for a, b in (
    ("vô địch|đăng quang|về nhất|giành|đoạt|lọt vào|vào chung kết|thắng|đánh bại|hạ gục|vượt qua", r"thua|thất bại|hụt|để tuột|bị loại|dừng bước|á quân|về nhì|mất vé|hòa|hoà|vô địch|đăng quang|lên ngôi|đánh bại|thắng|giành|đoạt|đắc cử|nhà vô địch|chức vô địch|tân vương|đội vương miện"),
    ("thua|bị loại|á quân|về nhì", "thắng|vô địch|đăng quang|đánh bại|đi tiếp|giành"),
    ("đắc cử|tái đắc cử|thắng cử|trúng cử", "đắc cử|thắng cử|thất cử|thất bại|thua|kế nhiệm|từ chức|rút lui|bãi nhiệm|phế truất|lật đổ|cựu"),
    ("giữ chức|tại vị|đương chức|nắm quyền|cầm quyền", "từ chức|lật đổ|phế truất|bãi nhiệm|cách chức|qua đời|kế nhiệm|cựu|rời ghế|thôi chức"),
    ("từ chức|phế truất|bãi nhiệm|cách chức", "tại vị|tiếp tục|vẫn|điều hành|phục chức|giữ nguyên|không từ chức|bác bỏ"),
    ("bác bỏ|bác", "thông qua|tán thành|phê duyệt|đồng ý"), ("thông qua|phê duyệt", "bác|không thông qua|hoãn|rút"),
    ("dẫn đầu|đứng đầu", "ngôi đầu|đầu bảng|đứng đầu|dẫn đầu|số một|xếp thứ|đứng thứ"),
    ("trắng án|vô tội|được tha", "có tội|tuyên phạt|kết án|án tù|năm tù|phạt tù|tuyên án"),
    ("qua đời|chết", "xuất viện|hồi phục|còn sống|khỏe mạnh|sống sót"),
    ("còn sống|sống sót", "qua đời|chết|thiệt mạng|tử vong"),
    ("mở cửa|hoạt động|khai trương|tái mở|thông xe", "đóng cửa|dừng|ngừng|hoãn|hủy|lùi"),
    ("đóng cửa|dừng|bỏ|bãi bỏ|chấm dứt|hủy|cấm", "khai mạc|bế mạc|khép lại|diễn ra|lượt khách|mở|tiếp tục|duy trì|giữ|áp dụng|gia hạn|cho phép|hoạt động"),
    ("tăng", "giảm|sụt|đi ngang"), ("giảm", "tăng|đi ngang"),
    ("rút|rời", "ở lại|gia nhập|tiếp tục|gia hạn"),
    ("mua|thâu tóm|bán", "từ chối|bác|không bán|bán|mua"),
))


MORE_ACTS = re.compile(r"(?<!\w)(?:phế truất|bãi nhiệm|cách chức|luận tội|truy nã|ám sát|trục xuất|phong tỏa|trừng phạt|đình chỉ|kế nhiệm|thay thế|hồi phục|xuất viện|xác nhận|bác bỏ)(?!\w)", re.I)


def no_grounds(claim, passage):
    """Đoạn kể một việc khác của cùng nhân vật: "bị truy tố" không trái với "bị phế truất" (H-35).

    Muốn bác bỏ thì đoạn phải nêu chính việc trong câu, việc loại trừ nó, con số hoặc mốc khác, lời phủ định, hoặc câu chỉ có một đáp án.
    """
    from .tach_y import VERB
    # "Tổng thống Venezuela Maduro": chức danh đứng trước tên chỉ để gọi người, không phải điều câu khẳng định.
    said = re.sub(rf"(?<!\w)(?:[Tt]ổng thống|[Tt]hủ tướng|[Cc]hủ tịch|[Bb]í thư)(?= (?:[\w]+ ){{0,3}}?[{UP}])", " ", claim) if not ONLY_ONE.search(claim) else claim
    place = re.search(r"(?<!\w)(?:diễn ra|tổ chức|đăng cai|thuộc|nằm|trụ sở|thủ đô)(?!\w)", claim, re.I)
    if one_answer(said) and (missing_names(claim, passage) or place) or conflict(claim, passage) or contradicts(claim, passage):
        return False
    acts = {m.lower() for word in (VERB, MORE_ACTS) for m in word.findall(claim)} - _BARE
    where = passage.lower()
    if not acts or any(re.search(rf"(?<!\w){re.escape(a)}(?!\w)", where) for a in acts):
        return False
    return not any(ours.search(claim) and theirs.search(passage) for ours, theirs in AGAINST)


# Việc một bên làm được nhiều lần, nên lần này không loại trừ lần kia.
REPEAT = re.compile(r"(?<!\w)(?:(?:đồng )?tổ chức|mở(?! cửa| lại)|ra mắt|ký kết|ký|trao(?! đổi)|tặng|hỗ trợ|xây dựng|khởi công|ban hành|cấp phép|tuyển(?! thủ| chọn)|triển khai|phát động|"
                    r"giới thiệu|thăm|gặp(?! nạn| khó| sự cố)|tiếp đón|phối hợp|đầu tư|sản xuất|bán|mua|cung cấp|đào tạo|kiểm tra|xử phạt|bắt giữ|bắt|khởi tố|phát hiện)(?!\w)", re.I)
DENY = re.compile(r"(?<!\w)(?:không|chưa|chẳng|bác bỏ|phủ nhận|hủy|hoãn|dừng|từ chối|chỉ|duy nhất|thay vì|chứ)(?!\w)", re.I)


def another_time(claim, passage):
    """Hai lần làm cùng một loại việc: hội nghị cho giáo viên không trái với hội nghị cho học sinh (H-36).

    Chỉ áp dụng khi hai câu không có dấu hiệu nói về cùng một lần, như tên riêng của sự việc hoặc số lượng trùng nhau,
    và đoạn không có lời phủ định, con số khác hay việc loại trừ.
    """
    near, act = _nearest(claim, passage), REPEAT.search(claim)
    if not act or not re.search(rf"(?<!\w){re.escape(act[0])}(?!\w)", near, re.I) or one_answer(claim) or conflict(claim, passage) or unmatched(claim, passage):
        return False
    if DENY.search(claim) or DENY.search(near) or any(a.search(claim) and b.search(near) for a, b in AGAINST):
        return False
    tail = re.sub(rf"(?<!\w)(?:tại|ở)(?: [{LOW}]+){{0,2}}(?: [{UP}][\w.]*)+", " ", claim[act.end():])
    years = {float(y) for y in months(claim)[1]}
    if any(missing_names(n, near) == 0 for n in names(tail)) or any(n[0] not in years for n in numbers(tail)):
        return False
    return _other_words(claim[act.end():], near)


LINKS = frozenset("và với cho của tại ở vào trong ngoài trên dưới từ đến về theo các những một mỗi mọi này đó là đã được bị do để khi sau trước cùng ngày tháng năm".split())


def _other_words(text, passage):
    """Phần chữ có từ mà đoạn không có. Tiếng Việt viết rời từng tiếng nên "sinh" trong "sinh viên" không phải là "học sinh"."""
    theirs = re.findall(r"\w+", passage.lower())
    have, pairs = set(theirs), set(zip(theirs, theirs[1:]))
    ours = re.findall(r"\w+", text.lower())
    for n, w in enumerate(ours):
        beside = [p for p in ((ours[n - 1], w) if n else None, (w, ours[n + 1]) if n + 1 < len(ours) else None) if p and not LINKS & set(p)]
        if w not in have or w not in LINKS and beside and not any(p in pairs for p in beside):
            return True
    return False


def nobody_says(claim, passage):
    """Câu gần mệnh đề nhất dẫn lời tài khoản ẩn danh hoặc tin lan truyền trên mạng, còn mệnh đề nói như sự thật."""
    return not NOBODY.search(claim) and not re.search(r"(?<!\w)(?:mạng xã hội|tài khoản|tin đồn)(?!\w)", claim, re.I) and bool(NOBODY.search(_nearest(claim, passage)))


HOLDER = re.compile(r"(?<!\w)(?:nhà|đương kim|tân|cựu) (?:tân )?vô địch(?!\w)(?P<rest>[^.!?;,]*)", re.I)


def unnamed_winner(claim, passage):
    """Đoạn nhắc "nhà vô địch World Cup 2022" mà không nêu là ai thì không trái với câu nêu tên đội vô địch."""
    near, act = _nearest(claim, passage), CROWN.search(claim)
    if not act or not HOLDER.search(near) or CROWN.search(HOLDER.sub(" ", near)):
        return False
    cups = {w.lower() for m in CUP_NAME.finditer(claim) for w in m[0].split()}
    told = [n for m in HOLDER.finditer(near) for n in names(m["rest"]) if not {w.lower() for w in n.split()} <= cups]
    return not told


def long_ago(claim, passage):
    """Đoạn kể việc "từng" có trước đây, mệnh đề nói về việc khác thời kỳ."""
    word = r"(?<!\w)(?:đã )?từng (?:được|bị|là|có|thuộc|sáp nhập|tách|mang tên)(?!\w)"
    return bool(re.search(word, _nearest(claim, passage), re.I)) and not re.search(r"(?<!\w)từng(?!\w)", claim, re.I)


def about_to(claim, passage):
    """Đoạn viết khi việc trong câu còn sắp xảy ra, như "người gần như chắc chắn trở thành thủ tướng"."""
    m = re.search(r"(?<!\w)(?:gần như chắc chắn|nhiều khả năng|(?<!tổng )(?<!sắp )sắp(?! (?:xếp|hạng|đặt|huy chương))|chuẩn bị)(?: sẽ)? (?P<act>[^\W\d]+ [^\W\d]+)", _nearest(claim, passage), re.I)
    return bool(m) and m["act"].lower() in claim.lower()


CROWN = re.compile(r"(?<!\w)(?:vô địch|đăng quang|lên ngôi|huy chương|đoạt (?:giải|cúp)|giành (?:giải|cúp|chức)|nâng cúp)(?!\w)", re.I)


def other_edition(claim, passage):
    """Cùng người hoặc đội thắng ở một lần khác, nơi khác: vô địch chặng Porto không trái với vô địch chặng Bogota năm 2024.

    Mệnh đề có thể không còn năm, vì năm trùng ngày đăng bài đã được bỏ trước khi đọc.
    """
    near, act, years = _nearest(claim, passage), CROWN.search(claim), months(claim)[1]
    if not act or not CROWN.search(near) or years & months(near)[1] or DENY.search(near):
        return False
    who = names(claim[:act.start()])
    where = re.findall(rf"(?<!\w)(?:tại|ở)(?: [{LOW}]+){{0,2}}((?: [{UP}][\w.]*)+)", claim)
    return bool(who) and all(missing_names(n, near) == 0 for n in who) and any(p.strip(" .").lower() not in near.lower() for p in where)


BELONGS = re.compile(r"(?<!\w)(?:thuộc về|được trao cho|về tay)(?!\w)", re.I)


def same_owner(claim, passage):
    """Cả hai cùng viết danh hiệu, giải thưởng "thuộc về" một người ở cùng sự kiện: đoạn không trái với mệnh đề."""
    ours = BELONGS.search(claim)
    who = names(claim[ours.end():])[:1] if ours else []
    if not who or NEGATIVE.search(claim.lower()):
        return False
    what = [n for n in names(claim[:ours.start()]) if not re.search(rf"(?:tại|ở)(?: [{LOW}]+){{0,2}} {re.escape(n)}(?!\w)", claim)]
    for sentence in re.split(r"(?<=[.!?…;])\s+", passage):
        theirs = BELONGS.search(sentence)
        told = names(sentence[theirs.end():])[:1] if theirs else []
        if told and told[0].lower() == who[0].lower() and not NEGATIVE.search(sentence.lower()) and not DENIED.search(sentence):
            return bool(what) and not any(missing_names(n, sentence) for n in what) and months(claim)[1] <= months(sentence)[1] and not other_rank(claim, sentence)
    return False


def all_told(claim, passage):
    """Đoạn gọi người trong mệnh đề bằng chính chức vụ mà mệnh đề nêu và có đủ các cụm từ còn lại: "nhậm chức cùng Phó Tổng thống Gibran".

    Đủ chữ chưa phải là đúng vai: "nhận bàn giao từ trưởng ban A" nói về người khác nhậm chức. Vì vậy chức vụ và tên phải
    mở đầu câu hoặc đi sau "cùng", "và", và câu không nói về người thay thế.
    """
    if NEGATIVE.search(claim.lower()) or numbers(claim) or re.search(rf"(?<!\w)(?:{BEAT}|thắng|thua|hơn|kém|nhất)(?!\w)", claim, re.I):
        return False
    who = [n for n in names(claim) if len(n.split()) > 1]
    if len(who) != 1 or len(re.findall(r"\w+", claim)) < 6:
        return False
    said = re.sub(r"^(?:ông|bà|anh|chị)\s+", "", claim, flags=re.I)
    tail = re.escape(" ".join(re.findall(r"\w+", re.sub(r"\s+(?:từ |vào |trong )?(?:ngày|tháng|năm) \d.*$", "", said))[-2:]))
    own = "|".join(map(re.escape, set(re.findall(r"\w+", said)) - {"từ", "của", "cho"}))
    called = re.compile(rf"(?:^\W*|(?<!\w)(?:cùng|cùng với|và) )(?:(?:tân|{own}) ){{0,4}}?{tail} (?:ông |bà )?{re.escape(who[0])}(?!\w)", re.I)
    swap = re.compile(r"(?<!\w)(?:thay|thế chỗ|kế nhiệm|tiền nhiệm|nguyên|cựu|rời|thôi|miễn nhiệm|nghỉ hưu)(?!\w)", re.I)
    return any(called.search(s) and not swap.search(s) and not _other_words(said, s) and not NEGATIVE.search(s.lower()) and not DENY.search(s) and not DENIED.search(s)
               and months(claim)[1] <= (months(s)[1] or months(claim)[1]) for s in re.split(r"(?<=[.!?…;])\s+", passage))


def same_crown(claim, passage):
    """Một câu của đoạn nêu đúng người, giải, nơi và năm trong mệnh đề rồi nói người đó vô địch: AI bác bỏ là đọc nhầm."""
    claim, passage = _one_name(normalize("NFC", claim)), _one_name(normalize("NFC", passage))
    act = CROWN.search(claim)
    who = names(claim[:act.start()]) if act else []
    if len(who) != 1 or NEGATIVE.search(claim.lower()) or not names(claim[act.end():]):
        return False
    for sentence in re.split(r"(?<=[!?…;])\s+|(?<=\.)\s+(?=[A-ZÀ-Ỹ])", passage):
        if NEGATIVE.search(sentence.lower()) or DENIED.search(sentence) or RUNNER_UP.search(sentence) or results(sentence):
            continue
        if any(missing_names(n, sentence) for n in names(claim)) or not months(claim)[1] <= months(sentence)[1] or unmatched(claim, sentence):
            continue
        # Tên đứng ngay trước chữ vô địch phải là người trong mệnh đề.
        if any((told := names(sentence[:m.start()])) and told[-1].lower() == who[0].lower() for m in CROWN.finditer(sentence)):
            return True
    return False


NOW = re.compile(r"(?<!\w)(?:hiện(?: nay| tại| giờ)?|đang|đương nhiệm)(?: vẫn)?(?: còn)? (?:là|giữ|làm|đứng đầu|đảm nhiệm|nắm)(?!\w)|(?<!\w)đương (?:kim|nhiệm)(?!\w)", re.I)


def outdated(claim, day, today=None):
    """Câu nói ai hiện giữ chức gì, còn bài đã đăng trên một năm: người đó có thể đã thôi giữ chức."""
    if not NOW.search(claim) or not re.fullmatch(r"\d{4}-\d\d-\d\d.*", day or ""):
        return False
    return ((today or date.today()) - date.fromisoformat(day[:10])).days > 365


def other_flow(claim, passage):
    """Xuất khẩu và nhập khẩu là hai chiều khác nhau, nước này nhập nhiều nhất không nói gì về nước xuất."""
    a, b = ({w for w in ("xuất khẩu", "nhập khẩu") if w in t.lower()} for t in (claim, passage))
    return len(a) == 1 and len(b) == 1 and a != b


GOODS = re.compile(rf"(?<!\w)(?:xuất khẩu|nhập khẩu|sản xuất|trồng) ((?:[{LOW}]+ ){{0,5}}?)(?=(?:lớn|nhiều|đứng|hàng đầu|số|của|sang|từ|đạt|năm|tháng|trong|tại|ở|và)(?!\w))", re.I)


RANKED = re.compile(r"(?<!\w)(?:(?:lớn|nhiều|cao|nhỏ|đứng|hạng|vị trí) thứ|top \d+)(?!\w)", re.I)


def other_goods(claim, passage):
    """Đứng đầu về một mặt hàng khác: "top 3 nước xuất khẩu gạo" không nói gì về hồ tiêu."""
    if not (MOST.search(claim) or TOP.search(claim) or RANKED.search(claim)) or not (m := GOODS.search(claim)):
        return False
    goods, where = m[1].lower().split(), passage.lower()
    if not goods or goods[0] in ("hàng", "nông", "thủy", "hải"):
        return False
    # Đoạn xếp hạng robusta hay cà phê hòa tan thì chưa nói về cà phê nói chung.
    ranked = [g for m in GOODS.finditer(passage) if (g := m[1].lower().split()) and re.match(r"(?:lớn|nhiều|đứng|hàng đầu|số)(?!\w)", passage[m.end():].lower())]
    if ranked and not any(goods[:len(g)] == g or len(g) == 1 and g == goods[-1:] for g in ranked):
        return True
    has = lambda words: re.search(rf"(?<!\w){re.escape(' '.join(words))}(?!\w)", where)
    # "hồ tiêu" còn viết là "tiêu", "hạt điều" là "điều": chữ cuối đứng ngay sau từ chỉ việc buôn bán.
    short = rf"(?<!\w)(?:xuất khẩu|nhập khẩu|sản xuất|trồng|ngành|hạt|cây|giá) {re.escape(goods[-1])}(?!\w)"
    return not (has(goods) or len(goods) > 2 and has(goods[:2]) or len(goods) > 1 and re.search(short, where))


BUYING = re.compile(r"(?<!\w)(?:mua lại|thâu tóm|mua đứt|sáp nhập|thôn tính)(?!\w)", re.I)
STAKE = re.compile(r"(?<!\w)(?:cổ phần|cổ phiếu|cổ đông|rót|góp vốn|đầu tư)(?!\w)", re.I)
WHOLE_FIRM = re.compile(r"(?<!\w)(?:toàn bộ|100%|chi phối|kiểm soát|đa số|thâu tóm|mua đứt|thôn tính)(?!\w)", re.I)


def stake_only(claim, passage):
    """Mua một phần cổ phần không phải là mua lại cả công ty."""
    return bool(BUYING.search(claim)) and not STAKE.search(claim) and bool(STAKE.search(passage)) and not WHOLE_FIRM.search(passage)


MOST = re.compile(r"(?<!\w)(?!(?:thống|hợp|ít|thứ|duy|đồng|hạng|giải|ngày|bậc|mới|vị trí|nhất) )(\w+) nhất(?! (?:định|trí|quán|thời|là|thể))(?!\w)", re.I)
TOP = re.compile(r"(?<!\w)(?:hàng đầu|dẫn đầu|đứng đầu|số (?:một|1)|đầu bảng|quán quân)(?!\w)", re.I)
BY = re.compile(r"(?<!\w)(?:vốn hóa|vốn hoá|giá trị|đắt giá|doanh thu|lợi nhuận|thị phần|doanh số|sản lượng|diện tích|dân số)(?!\w)", re.I)


def other_rank(claim, passage):
    """Hơn nhất về mặt khác: "có giá trị nhất", "vốn hóa lớn nhất" không cho biết là hãng sản xuất lớn nhất."""
    ours = {m.lower() for m in MOST.findall(claim)}
    if not ours:
        return False
    said = [x for x in re.split(r"(?<=[.!?…;])\s+", passage) if ours & {m.lower() for m in MOST.findall(x)}]
    if not said:
        return not TOP.search(passage)
    near = _nearest(claim, " ".join(said))
    return bool({b.lower() for b in BY.findall(near)} - {b.lower() for b in BY.findall(claim)}) and not BY.search(claim)


PAGEANT = re.compile(r"(?<!\w)(?:Hoa hậu|Hoa khôi|Miss|Nam vương|Quán quân|Á hậu)(?!\w)[^.]*(?<!\w)(?:là|đăng quang)(?!\w)")
CROWNED = re.compile(r"(?<!\w)(?:đăng quang|đội vương miện|giành vương miện|trở thành|chiến thắng|giành (?:ngôi|danh hiệu)|tân (?:hoa|á) hậu|lên ngôi|quán quân)(?!\w)", re.I)
SENTENCE = re.compile(r"(?<!\w)(?:tuyên (?:phạt|án|y án|trắng án|vô tội)|(?:bị|lĩnh|lãnh|nhận|y) án|kết án|trắng án|vô tội|(?:bị )?phạt \d+ (?:năm|tháng)|\d+ (?:năm|tháng) tù|tù chung thân|tử hình|(?<=tuyên )\d+ năm tù)(?!\w)", re.I)
BEFORE_SENTENCE = re.compile(r"(?<!\w)(?:trước (?:khi|lúc|giờ)|chờ|chuẩn bị|(?<!tổng )sắp(?! (?:xếp|hạng|đặt)(?!\w))|sẽ|đề nghị|đối mặt)(?: [\w-]+){0,5}? (?:tuyên|án|phạt|tù)(?: án)?(?!\w)", re.I)


def before_outcome(claim, passage):
    """Câu nói kết quả cuộc thi hoặc bản án, còn đoạn viết khi chưa có kết quả nên không bác bỏ được."""
    if PAGEANT.search(claim) and not CROWNED.search(HOPED.sub(" ", passage)):
        return True
    return bool(SENTENCE.search(claim)) and not SENTENCE.search(BEFORE_SENTENCE.sub(" ", passage))


CUP_NAME = re.compile(rf"(?:[{UP}][\w-]*\s+)*(?:Cup|League|Open|Slam|Games|Finals|[Mm]ở rộng)(?!\w)|(?<!\w)(?:Wimbledon|Roland Garros|Olympic|EURO|Euro|La Liga|Serie A|Bundesliga|Ligue 1|"
                      r"Ngoại hạng Anh|Quả bóng vàng|Giro d'Italia|Tour de France)(?!\w)")


SAME_CUP = (("asean cup", "AFF Cup"), ("mỹ mở rộng", "US Open"), ("(?:úc|australia) mở rộng", "Australian Open"), ("pháp mở rộng", "Roland Garros"))


def _one_name(text):
    """Đưa các tên gọi khác nhau của cùng một giải về một tên."""
    for a, b in SAME_CUP:
        text = re.sub(a, b, text, flags=re.I)
    return text


def other_cup(claim, passage):
    """Vô địch giải khác không trái với vô địch giải nêu trong câu."""
    def cups(text):
        return {m[0].lower() for m in CUP_NAME.finditer(_one_name(text))}
    ours, theirs = cups(claim), cups(passage)
    return bool(ours and theirs) and not any(a in b or b in a for a in ours for b in theirs)


PAGEANTS = tuple(re.compile(rf"(?<!\w)(?:{p})(?!\w)", re.I) for p in (
    "Miss Universe(?! Vietnam| Việt Nam)|Hoa hậu Hoàn vũ(?! Việt Nam)", "Miss World(?! Vietnam| Việt Nam)|Hoa hậu Thế giới(?! Việt Nam)", "Miss Grand(?: International)?(?! Vietnam)|Hoa hậu Hòa bình",
    "Miss International|Hoa hậu Quốc tế", "Miss Earth|Hoa hậu Trái [đĐ]ất", "Miss Supranational|Hoa hậu Siêu quốc gia", "Miss Cosmo|Hoa hậu Hoàn vũ Quốc tế", "(?:Hoa hậu|Miss)(?: [\\w]+){0,2} Vi(?:ệt Nam|etnam)"))


SUBJECT = re.compile(r"(?<!\w)(?:Olympic|Olympiad)(?: (?:môn|quốc tế|khu vực))? (toán|vật l[íý]|hóa|sinh|tin|thiên văn|địa l[íý]|ngôn ngữ|khoa học|trí tuệ nhân tạo|AI)(?!\w)", re.I)


def other_pageant(claim, passage):
    """Đăng quang Miss World không cho biết gì về Miss Universe, huy chương Olympic Vật lí không cho biết gì về Olympic Hóa học."""
    ours, theirs = ({re.sub("lý", "lí", m.lower()) for m in SUBJECT.findall(normalize("NFC", t))} for t in (claim, passage))
    if ours and theirs and not ours & theirs:
        return True
    seen = lambda t: {n for n, p in enumerate(PAGEANTS) if p.search(normalize("NFC", t))}
    ours, theirs = seen(claim), seen(passage)
    # "Sân chơi được quan tâm cùng với Miss Universe, Miss World, Miss International" chỉ liệt kê, không nói ai đăng quang ở đó.
    told = [s for s in map(seen, re.split(r"(?<=[.!?…])\s+", passage)) if len(s) < 3]
    return bool(ours and theirs) and not any(ours & s for s in told)


def elsewhen(claim, passage, day):
    """Câu nêu mốc thời gian, đoạn không nêu mốc nào, còn bài đăng lúc khác hẳn: bài nói về lần khác của cùng loại việc."""
    (month, year), (seen_month, seen_year) = months(claim), months(passage)
    if not day or len(year) != 1 or seen_year or seen_month:
        return False
    y, first = int(min(year)), min(month) if len(month) == 1 else None
    gap = (int(day[:4]) - y) * 12 + int(day[5:7]) - (first or 1)
    # Mùa giải năm sau đã khác, còn việc thường thì báo có thể nhắc lại vào đầu năm sau.
    return not (0 <= gap <= 2) if first else not (0 <= gap <= (11 if CUP.search(claim) else 13))


RUMOUR = re.compile(r"(?<!\w)(?:bác (?:bỏ )?(?:tin|thông tin)|phủ nhận (?:tin|thông tin))(?!\w)", re.I)


def other_rumour(claim, passage):
    """Đoạn bác một tin đồn có con số khác: "bác tin sáp nhập 34 tỉnh còn 16" không trái với "còn 34 tỉnh"."""
    return bool(RUMOUR.search(passage)) and bool({v for v, _, _ in numbers(passage)} - {v for v, _, _ in numbers(claim)})


RESULT = re.compile(r"(?<!\w)(?:vô địch|đăng quang|á quân|đã hoàn thành|đã khánh thành|đoạt cúp|nâng cúp|chính thức (?:đi vào|khai thác))(?!\w)", re.I)


QUALIFYING = re.compile(r"(?<!\w)(?:vòng (?:sơ )?loại|play-off)(?!\w)", re.I)


def earlier_stage(claim, passage):
    """Đoạn viết lúc việc còn dở: vòng trong, trước trận, đang xây. Không bác bỏ được câu nói kết quả cuối."""
    near = _nearest(claim, passage)
    if QUALIFYING.search(near) and not QUALIFYING.search(claim):
        return True  # vòng loại đá ở nơi khác không trái với nơi tổ chức giải
    return bool(END.search(claim) and not RESULT.search(near)
                and {m.lower() for m in MIDWAY.findall(near)} - {m.lower() for m in MIDWAY.findall(claim)})


NOT_BY = re.compile(r"(?<!\w)chưa(?! từng(?!\w)| bao giờ| (?:đến|đầy|tới) \d)(?!\w)", re.I)


def not_by_then(claim, passage, day):
    """ "Chưa thể vô địch" chỉ đúng đến lúc bài đăng. Việc trong câu có thể xảy ra sau đó, trừ khi câu nêu mốc đã qua khi bài đăng."""
    if NEGATIVE.search(claim.lower()) or not NOT_BY.search(_nearest(claim, passage)):
        return False
    ends = [f"{y}-{m or 12:02}-{d or 28:02}" for _, _, d, m, y in stamps(claim) if y]
    return not ends or not day or max(ends) >= day


LEADS = re.compile(r"(?<!\w)(?:khiến|dẫn đến|dẫn tới|gây ra|là nguyên nhân)(?!\w)", re.I)
LINKED = re.compile(r"(?<!\w)(?:khiến|dẫn đến|dẫn tới|gây|làm|do|vì|bởi|nguyên nhân|hậu quả|hệ quả|kéo theo|nên|nhờ|tác động|ảnh hưởng|sau khi|trước (?:thông tin|việc))(?!\w)", re.I)


def no_link(claim, passage):
    """Mệnh đề nói việc này gây ra việc kia, còn đoạn chỉ kể hai việc."""
    return bool(LEADS.search(claim)) and not LINKED.search(passage)


ALL = re.compile(r"(?<!\w)(?:toàn bộ|tất cả|mọi|cả nước|toàn quốc|toàn thành phố|toàn tỉnh|trên cả nước)(?!\w)", re.I)


def overreach(claim, passage):
    """Mệnh đề nói toàn bộ, đoạn không nói vậy."""
    return bool(ALL.search(claim)) and not ALL.search(passage)


REOPENED = re.compile(r"(?<!\w)(?:mở cửa|hoạt động|khai thác|lưu thông|mở|cho phép)(?: \w+){0,2} trở lại(?!\w)", re.I)
STOPPED = re.compile(r"(?<!\w)(?:đóng cửa|ngừng|dừng|tạm dừng|cấm)(?!\w)", re.I)


def reopened(claim, passage):
    """Đoạn nói đã mở lại, còn mệnh đề nói đang đóng."""
    return bool(STOPPED.search(claim) and REOPENED.search(passage) and not REOPENED.search(claim))


def not_yet(claim, passage):
    """Đoạn chỉ nói ai đó đề cử, đề xuất, mong muốn hay sắp làm việc này, hoặc đang tập cho việc này, còn mệnh đề nói như đã có (H-32)."""
    if REHEARSAL.search(passage) and not REHEARSAL.search(claim):
        return True
    if WISH.search(claim):
        return False
    known = {w.lower() for name in names(claim) for w in name.split()}
    wanted = {w for w in re.findall(r"[^\W\d_]+", claim.lower())}
    wanted = (wanted - known) or wanted
    share = lambda text: len(wanted & set(re.findall(r"[^\W\d_]+", text.lower())))
    said = re.split(r"(?<=[.!?…;])\s+", passage)
    if not GUESS.search(claim) and any(GUESS.search(s) and share(s) >= min(2, len(wanted)) for s in said):
        return True
    best = max(map(share, said))
    def pending(sentence):
        cues = [m for word in ((WISH, SOON) if DONE.search(claim) else (WISH,)) for m in word.finditer(sentence)]
        # Từ chỉ mong muốn đứng trước phần lớn nội dung của mệnh đề, và câu không nói việc đã được thông qua.
        return (any(share(sentence[m.end():]) * 2 > share(sentence) and not _own_clause(claim, sentence[m.end():], wanted) for m in cues)
                and not SETTLED.search(sentence))
    near = [s for s in said if share(s) >= max(1, .7 * best)]
    return bool(near) and all(map(pending, near))


FORECAST = re.compile(r"(?<!\w)(?:dự báo|dự kiến|dự đoán|dự phóng|dự tính|có thể (?:tăng|giảm|đạt|lên|vượt))(?!\w)", re.I)


def other_forecast(claim, passage):
    """Một nơi dự báo nhiều lần, mỗi lần một số. Số dự báo khác không làm sai lần dự báo nêu trong câu."""
    return bool(FORECAST.search(claim) and unmatched(claim, passage))


AHEAD = re.compile(r"(?<!\w)(?:sẽ|ước tính|ước đạt)(?!\w)", re.I)
_COUNT = r"\d+|một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười(?: một)?"
PART_YEAR = re.compile(rf"(?<!\w)(?<!sau )(?<!mỗi )(?:(?:{_COUNT}) tháng(?! (?:tuổi|tù|sau|nữa|tới))|quý (?:[ivx]+|\d|một|hai|ba|bốn|tư)|"
                       r"(?:nửa|nửa đầu|nửa cuối) năm|(?:tính )?đến (?:hết |cuối |giữa )?tháng|tháng \d{1,2})(?!\w)", re.I)


def other_basis(claim, passage):
    """Con số trong đoạn là số dự báo, hoặc số của vài tháng, còn mệnh đề nói kết quả hay số cả năm (H-32)."""
    rows = numbers(YEARLY.sub(" ", claim))
    if not rows:
        return False
    # Xét mọi câu có con số cùng đơn vị, vì đó là con số được đem so. Có câu nêu đúng con số thì chỉ xét câu đó.
    said = [(s, numbers(YEARLY.sub(" ", s))) for s in re.split(r"(?<=[.!?…])\s+", passage)]
    units = {u for _, _, u in rows if u}
    values = {v for v, _, _ in rows}
    near = ([s for s, have in said if any(v in values and u in units for v, _, u in have)]
            or [s for s, have in said if any(u in units for _, _, u in have)] or [_nearest(claim, passage)])
    forecast = not (FORECAST.search(claim) or AHEAD.search(claim))
    whole = bool(YEARLY.search(claim)) and not PART_YEAR.search(claim) and not re.search(r"(?<!\w)tháng(?!\w)", claim, re.I)
    # "Họp báo quý IV: CPI bình quân cả năm tăng 3,31%": con số được đem so ghi rõ là của cả năm.
    if whole and (ours := figures(claim)) and all(r[5] and any(x[2] == ("y", 0) and x[5] == r[5] and _alike(r, x, claim) for x in figures(passage)) for r in ours):
        whole = False
    return any(forecast and FORECAST.search(s) or whole and PART_YEAR.search(s) for s in near)


_QUARTER = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "một": 1, "hai": 2, "ba": 3, "bốn": 4, "tư": 4, **{str(n): n for n in range(1, 5)}}
SPAN = re.compile(rf"(?<!\w)(?:quý (?P<q>{'|'.join(sorted(_QUARTER, key=len, reverse=True))})|(?P<n>{_COUNT}) tháng(?! (?:tuổi|tù|sau|nữa|tới))|(?P<y>cả năm)|tháng (?P<t>\d{{1,2}}))(?!\w)", re.I)


def spans(text):
    """Các kỳ số liệu nêu trong câu: quý 3, chín tháng, tháng 11, cả năm."""
    return {("q", _QUARTER[m["q"].lower()]) if m["q"] else ("n", int(WORDS.get(m["n"].lower(), 11 if " " in m["n"] else m["n"]))) if m["n"] else ("t", int(m["t"])) if m["t"] else ("y", 0) for m in SPAN.finditer(month_digits(text))}


YEARLY = re.compile(r"(?<![\w/.,-])(?:năm )?(?:19|20)\d\d(?![\w/-]|[.,]\d)", re.I)
ROLE = re.compile(r"^(?:(?:ông|bà)\s+)?(?P<who>[^\W\d_]+(?:\s+[^\W\d_]+){1,4}?)\s+(?:hiện |đang |hiện đang )?là\s+(?P<role>[^\W\d_]+(?:\s+[^\W\d_]+){1,3})", re.I)


def named_so(claim, passage):
    """Câu "X là <chức danh>" mà đoạn gọi đúng chức danh đó liền trước tên X, như "trợ lý của Tổng Bí thư X"."""
    m = ROLE.match(normalize("NFC", claim))
    if not m or not all(w[:1].isupper() for w in m["who"].split()):
        return False
    words, who = m["role"].split(), re.escape(" ".join(m["who"].split()))
    text = " ".join(normalize("NFC", passage).split())
    # "Tổng Bí thư Tô Lâm", hoặc tên nằm trong danh sách: "các Phó Thủ tướng: Lê Văn Thành, Trần Hồng Hà".
    between = r"(?:(?:,? \w+){0,4},? |[^:.;!?]{0,40}: (?:(?:(?:và|ông|bà|[" + UP + r"]\w*),? )*))"
    if any(re.search(rf"(?<!\w)(?i:{re.escape(' '.join(words[:n]))}){between}{who}(?!\w)", text) for n in range(len(words), 1, -1)):
        return True
    # Nêu tên trước rồi mới nêu danh hiệu, và danh hiệu không gắn với tên khác: "trao cho Xuân Son… Vua phá lưới và Cầu thủ xuất sắc nhất" (H-35).
    return bool(len(words) > 2 and re.search(rf"(?<!\w){who}(?!\w).{{1,250}}(?<!\w)(?i:{re.escape(' '.join(words))})(?! (?:là )?[{UP}])(?!\w)", text)
                and not NEGATIVE.search(text.lower()))


RUNNER_UP = re.compile(r"(?<!\w)(?:á quân|về nhì|hạng nhì|đứng thứ hai|ngôi nhì)(?!\w)", re.I)


def beaten_finalist(claim, passage):
    """Đoạn chỉ nói ai vô địch. AI hay coi "hạ đội này, đội kia vô địch" là trái với "đội này á quân"."""
    return bool(RUNNER_UP.search(claim)) and not RUNNER_UP.search(passage)


def stated(claim, passage):
    """Đoạn viết gần nguyên văn mệnh đề trong một câu không phủ định, nên AI bác bỏ là đọc nhầm."""
    claim, passage = (_one_name(normalize("NFC", t)) for t in (claim, passage))
    # "Đội tuyển Việt Nam", "tuyển Việt Nam", "Việt Nam" là một đội.
    wanted = re.findall(r"\w+", re.sub(r"^(?:đội tuyển|đội|tuyển|ông|bà)\s+", "", claim.lower()))
    if len(wanted) < 4:
        return False
    for sentence in re.split(r"(?<=[.!?…;])\s+", passage.lower()):
        if bool(NEGATIVE.search(sentence)) != bool(NEGATIVE.search(claim.lower())) or DENIED.search(sentence):
            continue
        have = re.findall(r"\w+", sentence)
        for start in (i for i, w in enumerate(have) if w == wanted[0]):
            left = iter(have[start:start + len(wanted) + 2])
            if all(w in left for w in wanted):
                return True
    return False


def question(passage):
    """Câu hỏi hoặc lời ngờ vực không khẳng định điều gì."""
    return bool(re.search(r"\?[!?”\"’'\s]*$", passage))


STAMP = re.compile(r"\s*,?\s*(?:(?:vào|trong|từ|hồi|kể từ)\s+)?(?:tháng\s+(\d{1,2})\s*(?:/|năm|-)\s*((?:19|20)\d\d)|năm\s+((?:19|20)\d\d))(?![\w/-]|[.,]\d)", re.I)


def timeless(claim, passage, day):
    """Bỏ mốc "tháng 11/2024", "năm 2025" khỏi câu đưa cho AI khi ngày đăng của bài đã khớp mốc đó.

    Tin viết trong ngày thường không nhắc lại năm. Chỉ bỏ khi đoạn không nêu năm nào và câu có đúng một mốc.
    """
    found = list(STAMP.finditer(claim))
    if not day or len(found) != 1 or months(passage)[1]:
        return claim
    m = found[0]
    # "Ngày 4 tháng 12 năm 2024" bỏ cả cụm và chỉ khi đoạn viết "sáng nay", "hôm qua". Bỏ riêng tháng năm sẽ còn lại "ngày 4".
    if full := re.search(r"\s*,?\s*(?:(?:vào|trong|từ|hồi|kể từ)\s+)?(?:(?:sáng|trưa|chiều|tối|đêm)\s+)?ngày\s+(\d{1,2})$", claim[:m.start()], re.I):
        if not m[1] or not told_today([(int(full[1]), int(m[1]), int(m[2]))], passage, day):
            return claim
        rest = (claim[:full.start()] + claim[m.end():]).strip(" ,")
        return rest[0].upper() + rest[1:] if len(rest.split()) >= 4 else claim
    year, month = int(m[2] or m[3]), int(m[1]) if m[1] else None
    if int(day[:4]) != year or month and int(day[5:7]) != month or month and months(passage)[0] - {month}:
        return claim
    rest = (claim[:m.start()] + claim[m.end():]).strip(" ,")
    return rest[0].upper() + rest[1:] if len(rest.split()) >= 4 else claim


def headline(item):
    """Đoạn trích chỉ là tựa bài. Tựa có thể rút gọn hoặc trích lời người khác nên thân bài phải được đọc cùng (S04 §8)."""
    title = plain_place(item.get("title") or "")
    return bool(title) and plain_place(item["passage"]) == title


def misspelt(claim, sources):
    """Câu đã sửa một chữ có thể gõ nhầm, hoặc None. sources là [(tên báo, đoạn)] (H-37).

    Chỉ nêu khi cặp chữ trong câu không báo nào viết, còn cặp khác đúng một chữ cái hoặc dấu thì ít nhất hai báo viết.
    Đây là gợi ý để người dùng tự chọn. "Bị bắn" và "bị bắt" cũng khác nhau một chữ, nên không bao giờ tự sửa mệnh đề.
    """
    plain = lambda w: "".join(c for c in normalize("NFD", w.replace("đ", "d")) if not combining(c))
    near = lambda a, b: a != b and (plain(a) == plain(b) or len(plain(a)) == len(plain(b)) > 2 and sum(x != y for x, y in zip(plain(a), plain(b))) == 1)
    seen = {}
    for host, passage in sources:
        words = re.findall(r"[^\W\d_]+", normalize("NFC", passage).lower())
        for pair in zip(words, words[1:]):
            seen.setdefault(pair, set()).add(host)
    claim = normalize("NFC", claim)
    marks = list(re.finditer(r"[^\W\d_]+", claim))
    for i, m in enumerate(marks):
        word = m[0]
        if not word.islower() or len(word) < 2:
            continue
        left, right = (marks[j][0].lower() if 0 <= j < len(marks) else None for j in (i - 1, i + 1))
        if (left, word) in seen or (word, right) in seen:
            continue
        found = {b for (a, b), hosts in seen.items() if a == left and len(hosts) > 1 and near(word, b)}
        found |= {a for (a, b), hosts in seen.items() if b == right and len(hosts) > 1 and near(word, a)}
        if len(found) == 1:
            return claim[:m.start()] + found.pop() + claim[m.end():]
    return None


# Việc chỉ xảy ra một lần cho mỗi đối tượng, nên hai nguồn nêu hai ngày khác nhau là trái nhau. Khai mạc, mở cửa trở lại, nhậm chức,
# sáp nhập, đi vào hoạt động theo từng giai đoạn đều có thể lặp lại, kể cả trong một năm, nên hai ngày khác nhau có thể cùng đúng.
ONCE = re.compile(r"(?<!\w)(?:có hiệu lực|khánh thành|khởi công|động thổ|thông xe|(?:vận hành|khai thác) thương mại|ghi danh|thành lập|qua đời|từ trần|trở thành (?:thành phố|tỉnh|thành viên))(?!\w)", re.I)
# "Thông xe trở lại sau sạt lở": việc vốn một lần nhưng câu đang nói về lần khác. Công trình nhiều giai đoạn thì hai bên phải nói cùng giai đoạn.
STAGE = re.compile(r"(?<!\w)(?:giai đoạn|đợt|gói thầu|đoạn|nhánh) (\w+)", re.I)
AGAIN = re.compile(r"(?<!\w)(?:trở lại|lại|tái|tạm|tạm thời|một phần|(?<!họp )(?<!hội )lần(?! đầu)|sau (?:khi |thời gian |đợt |trận |vụ )?(?:sạt lở|sự cố|sửa chữa|bảo trì|nâng cấp|cải tạo|khắc phục|ngập|mưa|lũ|bão|tai nạn))(?!\w)", re.I)
# "Kỷ niệm 50 năm ngày thành lập" là việc khác với lễ thành lập. "05-12-2024 06:25" là giờ in đầu trang.
MARKED = re.compile(r"(?<!\w)(?:kỷ niệm|kỉ niệm|nhân dịp|đón nhận|đón bằng)(?!\w)[^,.;]{0,40}?(?<!\w)(?:có hiệu lực|khánh thành|khởi công|động thổ|thông xe|ghi danh|thành lập|qua đời|trở thành)(?!\w)", re.I)
# "Hồ sơ đang được thẩm định để xem xét ghi danh": việc chưa xảy ra.
PENDING = re.compile(r"(?<!\w)(?:hồ sơ|thẩm định|xem xét|đề cử|đề nghị|đề xuất|trình|chờ|kỳ vọng)(?!\w)", re.I)
CLOCK = re.compile(r"(?<!\d)\d{1,2}[-/.]\d{1,2}[-/.]\d{4},? \d{1,2}:\d\d(?!\d)")
_WHEN = re.compile(r"(?:(?<![\d.,/-])(?P<d>\d{1,2})\s?[/.-]\s?(?P<m>\d{1,2})(?:\s?[/.-]\s?(?P<y>(?:19|20)\d\d))?(?![\d/%-]|[.,]\d)|"
                   r"(?<!\w)(?:ngày\s+(?P<d2>\d{1,2})\s+)?tháng\s+(?P<m2>\d{1,2})(?:\s*(?:/|-|năm)?\s*(?P<y2>(?:19|20)\d\d))?(?![\w/-]|[.,]\d)|(?<!\w)năm\s+(?P<y3>(?:19|20)\d\d)(?![\w/-]|[.,]\d))", re.I)


def stamps(text):
    """Các mốc (đầu, cuối, ngày, tháng, năm). Thành phần không nêu là None."""
    pick = lambda m, *keys: next((int(m[k]) for k in keys if m[k]), None)
    rows = [(m.start(), m.end(), pick(m, "d", "d2"), pick(m, "m", "m2"), pick(m, "y", "y2", "y3")) for m in _WHEN.finditer(month_digits(normalize("NFC", text)))]
    return [r for r in rows if (r[2] is None or 1 <= r[2] <= 31) and (r[3] is None or 1 <= r[3] <= 12)]


def undate(text):
    """Bỏ ngày, tháng, năm để chỉ còn các con số đếm hoặc đo."""
    text = normalize("NFC", text)
    for start, end, *_ in reversed(stamps(text)):
        text = text[:start] + " " + text[end:]
    return re.sub(r"(?<![\d.,])(?:19|20)\d\d(?:\s?[-–/]\s?(?:19|20)?\d\d)?(?![\d%]|[.,]\d)(?!\s*(?:người|tỷ|triệu|đồng|USD|ca|km|m|ha)(?!\w))", " ", text)


# Ngày khởi công không trái với ngày khánh thành. Hai bên phải nói cùng một việc.
_ALSO = {"khởi công": "động thổ", "động thổ": "khởi công", "qua đời": "từ trần", "từ trần": "qua đời"}
_TO_WHEN = re.compile(r"(?:\s+(?:thi hành|chính thức|đưa vào (?:sử dụng|khai thác|vận hành)|kể|từ|vào|ngày|sáng|trưa|chiều|tối))*\s*", re.I)


def _event(text, word=""):
    """Mốc thời gian gắn với việc chỉ xảy ra một lần trong câu. "Thông qua ngày 21/6/2024 và có hiệu lực từ ngày 1/7/2025" thì mốc của hiệu lực là 1/7/2025.

    Năm trong tên văn bản như "Luật Lưu trữ năm 2024" không phải mốc. Không xác định được đúng một mốc thì trả None.
    """
    for m in reversed(list(DOC_YEAR.finditer(text))):
        at = m.end() - len(re.search(r"(?:năm )?\d{4}$", m[0], re.I)[0])
        text = text[:at] + " " * (m.end() - at) + text[m.end():]
    rows = stamps(text)
    if len(rows) > 1:
        spots = [m.end() for m in ONCE.finditer(text) if not word or m[0].lower() == word]
        near = [r for r in rows if any(r[0] >= e and _TO_WHEN.fullmatch(text[e:r[0]]) for e in spots)]
        # Tin thường mở đầu bằng ngày xảy ra: "Sáng 30/8, thành phố khánh thành…, chào mừng Quốc khánh 2/9".
        first = rows[:1] if rows[0][2] and re.fullmatch(r"\W*(?:(?:kể )?từ )?(?:ngày|sáng|trưa|chiều|tối|đêm|sáng ngày|chiều ngày|tối ngày)?\s*", text[:rows[0][0]], re.I) else []
        rows = near or first
    return rows[0] if len(rows) == 1 else None


def _stages(text, other):
    """Giai đoạn, đợt, đoạn tuyến có đánh số hoặc có tên mà bên kia không nhắc. "Giai đoạn 2017-2020" là tên kế hoạch, không phải giai đoạn của công trình."""
    found = {w for w in STAGE.findall(text) if w.isdigit() and len(w) < 4 or w[:1].isupper() or w.lower() in WORDS}
    return {w.lower() for w in found if not (w[:1].isupper() and not re.fullmatch(r"[IVX]+", w) and re.search(rf"(?<!\w){re.escape(w)}(?!\w)", other))}


def same_mark(claim, passage):
    """Đoạn ghi đúng ngày của đúng sự việc một lần trong mệnh đề nên không thể bác bỏ."""
    claim, passage = normalize("NFC", claim), normalize("NFC", passage)
    if not (event := ONCE.search(claim)) or NEGATIVE.search(claim.lower()):
        return False
    subject = DOC_YEAR.sub(lambda m: re.sub(r"\s*(?:năm )?\d{4}$", "", m[0], flags=re.I), claim[:event.start()]).strip(" ,").lower()
    for sentence in re.split(r"(?<=[.!?…])\s+", passage):
        if subject and subject in sentence.lower() and event[0].lower() in sentence.lower() and not NEGATIVE.search(sentence.lower()):
            ours, theirs = _event(claim, event[0].lower()), _event(sentence, event[0].lower())
            if ours and theirs and ours[2] and ours[2:4] == theirs[2:4] and theirs[4] in (None, ours[4]):
                return True
    return False


def redated(claim, passage, day):
    """(câu đã thay mốc của đoạn vào, mốc của đoạn) khi hai bên nêu hai mốc trái nhau cho một việc chỉ xảy ra một lần, ngược lại None.

    Đoạn không nêu năm thì lấy năm đăng bài. Đoạn viết trước khi việc xảy ra chỉ là lịch dự kiến nên không dùng, trừ ngày hiệu lực đã ghi trong văn bản.
    """
    claim = normalize("NFC", claim)
    event = ONCE.search(claim)
    ours = _event(claim, event[0].lower()) if event else None
    if not ours or not day or AGAIN.search(claim) or NEGATIVE.search(claim.lower()):
        return None
    start, end, *mine = ours
    near = _nearest(claim[:start] + claim[end:], CLOCK.sub(" ", normalize("NFC", passage)))
    if MARKED.search(near) or PENDING.search(near) and not PENDING.search(claim):
        return None
    said = _event(near, event[0].lower())
    if _stages(claim, near) != _stages(near, claim):
        return None
    if not said or event[0].lower() not in {_ALSO.get(w.lower(), w.lower()) for w in ONCE.findall(near)} | {w.lower() for w in ONCE.findall(near)} or AGAIN.search(near) or NEGATIVE.search(near.lower()):
        return None
    d, m, y = said[2:]
    y = y or int(day[:4])
    if mine[2] is None or m is None and mine[1] is not None or not any(a is not None and b is not None and a != b for a, b in zip(mine, (d, m, y))):
        return None
    when = f"{y}-{m or 12:02}-{d or 28:02}"
    # "Sẽ có hiệu lực từ 1/7" là điều văn bản đã ghi, khác với lịch khánh thành dự kiến.
    if when > day and (event[0].lower() != "có hiệu lực" or re.search(r"(?<!\w)(?:dự kiến|dự định|dự thảo|đề nghị|đề xuất)(?!\w)", near, re.I)):
        return None
    text = f"ngày {d}/{m}/{y}" if d else f"tháng {m}/{y}" if m else f"năm {y}"
    lead = re.sub(r"(?:ngày|tháng|năm)\s+$", "", claim[:start], flags=re.I)
    out = lead + text + claim[end:]
    return out[:1].upper() + out[1:], text


def other_place(claim, passage, title=""):
    """Tiêu đề dạng "Gia Lai: Lật xe khách..." mà cả đoạn và tựa bài đều không nhắc nơi đó."""
    lead = re.match(r"([A-ZĐ][^:.,?!]{1,40}):\s", normalize("NFC", claim))
    # Chỉ xét tên riêng viết hoa mọi chữ. "Infographic:", "Vụ cháy ở Hà Nội:" không phải nơi xảy ra.
    if not lead or not all(w[:1].isupper() for w in lead[1].split()) or re.search(r"\d", lead[1]) or len(lead[1].split()) == 1 and not lead[1].isupper():
        return False
    word = re.sub(r"^(?:tỉnh|thành phố|tp) ", "", plain_place(lead[1]))
    return word not in plain_place(passage + " " + title)


def plain_place(text):
    text = " ".join(re.findall(r"\w+", normalize("NFC", text).lower()))
    return re.sub(r"\b(?:thành phố hồ chí minh|tp hồ chí minh|tp hcm|sài gòn)\b", "tphcm", text)


UNIQUE = re.compile(r"(?<!\w)(?:vô địch|đăng quang|á quân|đắc cử|thủ đô|thủ tướng|tổng thống|chủ tịch|bí thư|đăng cai|nơi tổ chức|"
                    r"được tổ chức tại|diễn ra tại|vua phá lưới|đoạt giải|huy chương vàng|lớn nhất|nhỏ nhất|cao nhất|thấp nhất|"
                    r"đầu tiên|duy nhất|là người|sáp nhập)(?!\w)", re.I)


def exclusive(claim):
    """Việc chỉ có một chủ thể: nơi khác, người khác làm được thì mệnh đề mới bị bác bỏ."""
    return bool(UNIQUE.search(claim))


# Vai trò, vị trí, nơi tổ chức: mỗi chủ thể chỉ có một. "Bão đổ bộ", "giành huy chương" thì có thể nhiều nơi, nhiều người.
ONLY_ONE = re.compile(r"(?<!\w)(?:là|thuộc|nằm (?:ở|tại|trên)|diễn ra|trụ sở|được bổ nhiệm|trở thành|dẫn dắt|làm)(?!\w)", re.I)


def one_answer(claim):
    return exclusive(claim) or bool(ONLY_ONE.search(claim))


TOLL = re.compile(r"(\d[\d.]*)\s+(?:người|nạn nhân)\s+(?:đã |bị )?(chết|thiệt mạng|tử vong|mất tích|thương)(?!\w)", re.I)
DEAD = {"thiệt mạng": "chết", "tử vong": "chết"}


def early_toll(claim, passage):
    """Số thương vong tăng dần theo ngày. Bài đăng sớm nêu số nhỏ hơn không trái với con số trong câu (H-35)."""
    ours, theirs = ([(DEAD.get(m[2].lower(), m[2].lower()), int(re.sub(r"\D", "", m[1]))) for m in TOLL.finditer(t)] for t in (claim, passage))
    return any(kind in dict(theirs) and all(n > x for k, x in theirs if k == kind) for kind, n in ours)


def grown(claim, passage):
    """Đoạn nêu mức tối thiểu và mệnh đề nêu số lớn hơn, như "ít nhất 19 người" rồi "25 người"."""
    low = [(v, u) for v, h, u in numbers(passage) if h in ("ít nhất", "hơn", "trên")]
    off = unmatched(claim, passage)
    return bool(off) and all(any(v > x and (not u or not y or u == y) for x, y in low) for v, _, u in off)


def told_elsewhere(claim, passage, others):
    """Con số lệch với đoạn này lại có trong đoạn của nguồn khác."""
    off = unmatched(claim, passage)
    return bool(off) and any(not any(row in off for row in unmatched(claim, other)) for other in others)



AIM_WORDS = re.compile(r"(?<!\w)(?:dự báo|dự kiến|mục tiêu|kế hoạch|kịch bản|phấn đấu|sẽ|kỳ vọng)(?!\w)", re.I)
# Chỉ tiêu có thể đứng cạnh nhau trong một bản tin mà con số không thay cho nhau được. Tên dài đứng trước tên ngắn.
INDICATOR = re.compile(r"(?<!\w)(?:(?P<core>lạm phát cơ bản)|(?P<cpi>cpi|chỉ số giá tiêu dùng|lạm phát)|(?P<head>(?:gdp|tổng sản phẩm trong nước|thu nhập) bình quân(?: đầu người)?)|"
                       r"(?P<gdp>gdp|tổng sản phẩm trong nước|tăng trưởng kinh tế)|(?P<iip>iip|chỉ số sản xuất(?: công nghiệp)?|sản xuất công nghiệp)|"
                       r"(?P<both>(?:tổng (?:kim ngạch|trị giá) )?xuất(?:,| -|-)? nhập khẩu)|(?P<out>xuất khẩu)|(?P<into>nhập khẩu)|(?P<under>thiếu việc làm)|(?P<jobless>thất nghiệp)|"
                       r"(?P<pledged>vốn (?:fdi |đầu tư (?:trực tiếp )?nước ngoài )?đăng ký|fdi đăng ký)|(?P<spent>vốn (?:fdi |đầu tư (?:trực tiếp )?nước ngoài )?(?:thực hiện|giải ngân)|fdi thực hiện)|"
                       r"(?P<retail>bán lẻ)|(?P<guest>khách (?:du lịch )?quốc tế)|(?P<home>khách (?:du lịch )?nội địa)|(?P<income>thu ngân sách)|(?P<spend>chi ngân sách)|"
                       r"khu vực (?P<sector>dịch vụ|công nghiệp|nông(?! thôn)))(?!\w)", re.I)
# Gốc so sánh: cùng kỳ năm trước, kỳ liền trước, hay tháng 12 năm trước.
BASE = re.compile(r"(?<!\w)(?:(?P<dec>so (?:với )?tháng (?:12|mười hai)(?: năm (?:trước|ngoái|\d{4})|/\d{4}))|"
                  r"(?P<year>(?:so (?:với )?)?(?:bình quân )?cùng (?:kỳ|kì|tháng|quý)(?: (?:năm )?(?:trước|ngoái|\d{4}))?|so (?:với )?(?:năm )?(?:trước|ngoái|(?:19|20)\d\d)|theo năm)|"
                  r"(?P<last>so (?:với )?(?:tháng|quý) (?:liền )?(?:trước|kề|\d{1,2}(?:[/-]\d{4})?|[ivx]+(?:[/-]\d{4})?)|theo tháng|theo quý))(?!\w)", re.I)
IN_YEAR = re.compile(r"(?<![\w.,-])(?:\d{1,2}/)?((?:19|20)\d\d)(?![\w/-]|[.,]\d)")
GROWTH = re.compile(r"(?<!\w)(?:tăng|giảm)(?!\w)", re.I)


def figures(text):
    return [row[:6] for row in _figures(text)]


# Chữ không thu hẹp phạm vi của một con số thống kê. "Của khu vực trong nước", "nhóm lương thực", "điện thoại" thì có.
NEUTRAL = frozenset("""của cả nước việt nam ta trong đó toàn quốc tiêu dùng ước tính ước đạt là được có mức chỉ số lệ tổng tính chung bình quân kim ngạch trị quy
mô nền kinh tế tăng giảm trưởng lên xuống khoảng với so và thì đã theo số liệu cục thống kê tổng cục công bố thông tin tháng quý năm kỳ này qua nay hết tương đương
cho biết tại thời điểm tốc độ mức cao thấp nhất lượt khách người lượng đón nước ta một hai ba bốn sáu bảy tám chín mười mốt mươi iv iii ii i cộng dồn sơ bộ hiện hành theo doanh thu usd eur vnd đồng tỷ triệu nghìn""".split())


# Chữ quen đi kèm mà không đổi đại lượng: "trị giá xuất khẩu", "theo giá hiện hành", "9 tháng đầu năm", "thất nghiệp trong độ tuổi lao động".
PADDING = re.compile(r"(?<!\w)(?:trị giá|kể cả dầu thô|giá trị|(?:tính )?theo giá hiện hành|trong độ tuổi lao động|(?<=\d tháng )đầu(?= năm))(?!\w)", re.I)
SIBLING = re.compile(r"(?<!\w)(?:khu vực|nhóm|ngành|riêng)(?!\w)", re.I)
# Hết phần nói về con số vừa nêu.
CUT = re.compile(r"[,;(–—]| - |(?<!\w)(?:và|còn|trong đó|trong khi|nhưng|chiếm)(?!\w)", re.I)


# Vế đứng sau dấu phẩy, gạch ngang mà vẫn giới hạn con số vừa nêu: "tăng 3,95%, tính riêng khu vực thành thị", "đạt 7,1%, theo Ngân hàng Thế giới".
AFTER = re.compile(r"\s*(?:(?:đây |con số này |số này )?(?:chỉ |mới )?(?:là |tính |xét |gồm )?(?:riêng|phần|(?:cho |của |ở |tại |trong )?(?:khu vực|khối|nhóm|ngành|vùng|tỉnh|thị trường))(?!\w)|(?:chỉ|mới) (?:tính|xét|gồm)(?!\w)|"
                   r"theo (?:(?:ước tính|đánh giá|dự báo|báo cáo|số liệu|tính toán|nhận định)(?: mới nhất)?(?: của)? )?(?:Ngân hàng|Quỹ|IMF|ADB|WB|OECD|HSBC|UOB|Standard|Fitch|Moody|S&P|World Bank)(?!\w))")


def _behind(text, more):
    """Chữ thu hẹp phạm vi đứng sau con số. more: sau đó còn con số khác trong câu, nên vế cuối thuộc con số kia."""
    text = INDICATOR.split(text)[0] if not re.match(r"[^,;–—]*\(", text) else text
    first = CUT.split(text)[0]
    found = _narrow(first)
    # Ngoặc đơn ngay sau con số giải thích chính con số đó.
    for m in re.finditer(r"\(([^()\d]*)\)", text):
        found |= _narrow(m[1])
    pieces = re.split(r"[,;–—]\s|\s-\s", text)
    for piece in pieces[1:len(pieces) - 1 if more else None]:
        if AFTER.match(piece):
            found |= _narrow(re.sub(r"^\s*(?:đây |con số này |số này )?(?:chỉ |mới )?(?:là |tính |xét |gồm )?(?:phần )?", "", piece))
    return found


def _narrow(text):
    """Chữ thu hẹp phạm vi còn lại sau khi bỏ chỉ tiêu, kỳ, năm và các chữ trung tính."""
    for rx in (INDICATOR, PADDING, SPAN, IN_YEAR):
        text = rx.sub(lambda m: " " * len(m[0]), text)
    return frozenset(w for w in re.findall(r"[^\W\d_]+", text.lower()) if w not in NEUTRAL)


def _scope(what, limits):
    """(loại đại lượng, phạm vi). Hàng hóa, dịch vụ và chỉ số giá là ba đại lượng khác nhau của cùng một chữ "xuất khẩu"."""
    goods, services = ("hàng" in limits and bool(limits & {"hóa", "hoá"})), {"dịch", "vụ"} <= limits
    kind = {k for k, on in (("goods", goods), ("services", services), ("price", "giá" in limits)) if on}
    # Báo viết "kim ngạch xuất khẩu" không kèm gì là nói hàng hóa.
    if what in ("out", "into", "both") and not kind:
        kind = {"goods"}
    return frozenset(kind), limits - ({"hàng", "hóa", "hoá"} if goods else set()) - ({"dịch", "vụ"} if services else set()) - {"giá"}


def _figures(text):
    """Mỗi con số có đơn vị đo kèm (giá trị, đơn vị, kỳ, năm, gốc so sánh, chỉ tiêu) đọc được quanh nó. Điều không đọc được để None.

    "Tháng 6 tăng 0,48% so với tháng trước, sáu tháng tăng 3,27% so với cùng kỳ" có hai con số không so với nhau được (H-37).
    """
    text = digits(month_digits(normalize("NFC", text)))
    bases = [(m.start(), m.end(), m.lastgroup) for m in BASE.finditer(text)]
    for start, end, _ in bases:
        text = text[:start] + " " * (end - start) + text[end:]
    skip = dates(text)
    marks = [m for m in NUMBER.finditer(text) if (unit := UNIT.match(text, m.end())) and MEASURES.get(unit[1].lower())
             and not any(m.start() < e and s < m.end() for s, e in skip)]
    rows, span, year, what, limits, whole, way = [], None, None, None, frozenset(), frozenset(), None
    for n, m in enumerate(marks):
        begin, after = marks[n - 1].end() if n else 0, marks[n + 1].start() if n + 1 < len(marks) else len(text)
        stop = re.search(r"[;.!?…]\s|\n", text[m.end():after])
        until = m.end() + stop.start() if stop else after
        before, behind = text[begin:m.start()], text[m.end():until]
        # Kỳ, năm và chỉ tiêu đứng trước con số thì thuộc về nó, và còn hiệu lực cho các số sau tới khi có kỳ khác.
        if found := list(SPAN.finditer(before)):
            span = min(spans(found[-1][0]))
        elif not span and (found := list(SPAN.finditer(behind))):
            span = min(spans(found[0][0]))
        elif re.search(r"(?<!\w)năm\s+(?:19|20)\d\d", before):
            span = None
        if found := IN_YEAR.findall(before) or ([] if year else IN_YEAR.findall(behind)):
            year = found[-1]
        if found := list(INDICATOR.finditer(before)):
            what = found[-1]["sector"] or found[-1].lastgroup
        # Phần thu hẹp phạm vi và chiều tăng giảm, để biết hai con số có đúng cùng một đại lượng không (H-38).
        lead = re.split(r"[;.!?…]\s|\n", before)[-1]
        extra = _narrow(lead)
        if INDICATOR.search(lead):
            limits = whole = extra
            if sibling := SIBLING.search(lead):  # "thiếu việc làm khu vực thành thị là…; khu vực nông thôn là…": chỉ giữ phần đứng trước chữ "khu vực"
                whole = _narrow(lead[:sibling.start()])
        else:  # "khu vực trong nước đạt…; khu vực đầu tư nước ngoài đạt…": phần sau thay phần trước, không cộng dồn
            limits = (whole if SIBLING.search(lead) else limits) | extra
        # "Tăng 3,95% ở khu vực thành thị", "đạt 179 tỷ USD sang Hoa Kỳ": phạm vi đứng sau con số, chỉ thuộc con số này.
        tail = _behind(behind, not stop and n + 1 < len(marks))
        turns = GROWTH.findall(lead)
        way = turns[-1].lower() if turns else None
        near = [kind for s, e, kind in bases if m.end() <= s < until and not re.search(r"[,;.]\s", text[m.end():s])]
        ahead = [kind for s, e, kind in bases if begin <= s < m.start() and not (n and re.fullmatch(r"\s*%?\s*", text[begin:s])) and not re.search(r"[;.!?…]\s", text[e:m.start()])]
        rows.append((_value(m), MEASURES[UNIT.match(text, m.end())[1].lower()], span, year, (near or ahead or [None])[0], what, way, _scope(what, limits | tail)))
    return rows


def _alike(ours, theirs, claim):
    """Hai con số cùng đơn vị có nói về cùng một đại lượng không. Điều một bên không nêu thì không coi là khác."""
    _, unit, span, year, base, what = ours
    _, unit2, span2, year2, base2, what2 = theirs
    whole = {("y", 0), ("n", 12)}
    # "GDP năm 2024 tăng 7%" là số cả năm, dù không ghi "cả năm".
    span = span or (("y", 0) if year and what and GROWTH.search(claim) else None)
    return not (unit != unit2 or what and what2 and what != what2 or year and year2 and year != year2 or base and base2 and base != base2
                or span and span2 and span != span2 and not {span, span2} <= whole)


def other_figure(claim, passage, side=""):
    """Con số trong đoạn thuộc chỉ tiêu, kỳ hoặc gốc so sánh khác nên không xác nhận hay bác bỏ được con số của mệnh đề. side thêm phần chỉ xét khi AI đọc ra ủng hộ hoặc bác bỏ."""
    ours, theirs = figures(claim), figures(passage)
    for row in ours:
        same = [x for x in theirs if x[1] == row[1]]
        fits = [x for x in same if _alike(row, x, claim)]
        if same and not fits:
            return True
        equal = [x for x in same if x[0] == row[0]]
        if side == "SUPPORT" and equal and not any(x in fits for x in equal):
            return True
        # Mệnh đề không ghi gốc so sánh thì thường hiểu là so với cùng kỳ. "Tăng 0,2% so với tháng trước" không trái với "tăng 3,25%".
        if side == "REFUTE" and fits and not equal and row[4] is None and row[5] and all(x[4] in ("last", "dec") for x in fits):
            return True
    return False


def _rounded(a, b):
    """7,96 và 8; 7,96 và 7,9; 7,52 và 7,5: một bên là số làm tròn hoặc cắt bớt của bên kia."""
    if a == b:
        return False
    if a.as_tuple().exponent > b.as_tuple().exponent:
        a, b = b, a
    step = Decimal(1).scaleb(b.as_tuple().exponent)
    return a.as_tuple().exponent < b.as_tuple().exponent and abs(a - b) < step


def scoped_out(claim, passage):
    """Đoạn không bác được con số thống kê trong mệnh đề: đã nêu đúng con số đó, hoặc chỉ nêu số của phạm vi rộng hơn hay loại khác.

    "Thất nghiệp khu vực thành thị 2,55%" không trái với "là 2,22%, trong đó khu vực thành thị là 2,55%".
    """
    ours, theirs = _figures(normalize("NFC", claim)), _figures(normalize("NFC", passage))
    if not ours or not all(x[5] for x in ours):
        return False
    for row in ours:
        fits = [x for x in theirs if _alike(row[:6], x[:6], claim)]
        equal = [x for x in fits if x[0] == row[0] and x[6] in (row[6], None)]
        if any(x[7] == row[7] for x in equal):
            continue
        if any(x[7] == row[7] for x in fits):
            return False
        # Câu nói về một khu vực mà đoạn có số khác của đúng khu vực đó thì bác bỏ được.
        if row[7][1] and any(x[7][0] == row[7][0] and row[7][1] <= x[7][1] and x not in equal for x in fits):
            return False
        if equal:
            continue
        # Không có số nào để so, hoặc còn số khác của đúng đại lượng này, thì để các luật khác xét.
        if not fits or any(x[7][0] == row[7][0] and row[7][1] <= x[7][1] for x in fits):
            return False
    return True


# Chữ cho biết con số chỉ thuộc một phần, hoặc là ước tính của một tổ chức ngoài.
PARTIAL = tuple(frozenset(p.split()) for p in ("khu vực", "thành thị", "nông thôn", "vùng", "nhóm", "ngành", "riêng", "khối", "tỉnh", "sang thị trường", "ngân hàng thế giới", "quỹ tiền tệ",
                                               "imf", "adb", "wb", "oecd", "hsbc", "uob", "fitch", "moody"))


def _partial(words):
    """"HSBC dẫn số liệu Cục Thống kê" thì con số vẫn là của cơ quan thống kê."""
    return "dẫn" not in words and any(p <= words for p in PARTIAL) or "sang" in words and len(words) > 1


def part_only(claim, passage):
    """Mệnh đề nói về cả nước mà con số cùng loại trong đoạn chỉ là của một khu vực, thị trường hay ước tính của tổ chức khác."""
    ours, theirs = _figures(normalize("NFC", claim)), _figures(normalize("NFC", passage))
    if len(ours) != 1 or not ours[0][5] or ours[0][7][1]:
        return False
    row = ours[0]
    fits = [x for x in theirs if x[5] == row[5] and x[7][0] == row[7][0] and _alike(row[:6], x[:6], claim)]
    return bool(fits) and all(_partial(x[7][1]) for x in fits)


def only_rounded(claim, passage):
    """Tỷ lệ của mệnh đề chỉ khác con số cùng loại trong đoạn vì làm tròn, nên không bác bỏ được."""
    ours, theirs = figures(claim), figures(passage)
    return bool(ours) and all(any(x[0] == row[0] or _rounded(x[0], row[0]) for x in theirs if _alike(row, x, claim)) for row in ours) and any(
        _rounded(x[0], row[0]) for row in ours for x in theirs if _alike(row, x, claim))


def refigured(claim, passage):
    """(câu đã thay con số của đoạn vào, con số của đoạn, con số của mệnh đề) khi hai bên nêu hai tỷ lệ khác nhau cho cùng chỉ tiêu, kỳ, năm và gốc so sánh.

    Khác nhau do làm tròn hoặc do cơ quan thống kê chỉnh số sơ bộ thì không tính là trái nhau.
    """
    claim, passage = normalize("NFC", claim), normalize("NFC", passage)
    ours = figures(claim)
    if len(ours) != 1 or ours[0][1] != "%" or not ours[0][5] or not (ours[0][2] or ours[0][3]) or bounds(claim) or NEGATIVE.search(claim.lower()):
        return None
    mine = ours[0]
    whole = {("y", 0), ("n", 12), None}
    scope, rows = _figures(claim)[0][7], _figures(passage)
    # Đoạn đã nêu đúng con số của mệnh đề thì không lấy con số khác trong đoạn để bác. Chỉ tiêu phải cùng loại và cùng phạm vi.
    if any(x[0] == mine[0] and _alike(mine, x[:6], claim) for x in rows):
        return None
    pool = [x[:6] for x in rows if _alike(mine, x[:6], claim) and x[5] == mine[5] and x[7] == scope and (x[2] == mine[2] or {x[2], mine[2]} <= whole)]
    # So với kỳ liền trước thì đoạn phải ghi rõ. Số không ghi gốc so sánh thường là so với cùng kỳ.
    pool = [x for x in pool if x[4] == mine[4] or {x[4], mine[4]} <= {"year", None}]
    # "Tăng 7,96% so với cùng kỳ, vượt dự báo 6,85%": con số ghi đủ gốc so sánh là con số chính.
    pool = [x for x in pool if x[4] and x[4] == mine[4]] or pool
    if len({x[0] for x in pool}) != 1:
        return None
    said = pool[0][0]
    if abs(said - mine[0]) < Decimal(".2") or _rounded(said, mine[0]):
        return None
    spot = [m for m in NUMBER.finditer(claim) if _value(m) == mine[0] and claim[m.end():].lstrip().startswith("%")]
    if len(spot) != 1:
        return None
    shown = f"{said.normalize():f}".replace(".", ",")
    return claim[:spot[0].start()] + shown + claim[spot[0].end():].lstrip(" "), shown + "%", spot[0][0].strip() + "%"


def _elsewhere(text):
    """Đoạn hay tựa đang nói riêng một địa phương hoặc một nước khác, nên con số không phải của cả nước."""
    known = re.compile(r"(?:Cục|Tổng cục) Thống kê|Việt Nam|(?:tháng|quý|năm|thứ)\s+[^\W\d_]+(?: [^\W\d_]+)?|CPI|GDP|IIP|FDI|USD|Bộ [^\W\d_]+(?: [^\W\d_]+){0,2}|(?:Chính|Quốc) \w+")
    return bool(ABROAD.search(text) or LOCAL.search(text) or re.search(rf"(?<!\w)(?:của|tại|ở|riêng|[Cc]ục [Tt]hống kê|[Tt]ỉnh)\s+[{UP}]\w*(?:\s+[{UP}]\w*)+", known.sub(" ", text))
                or re.search(rf"(?<!\w)(?:CPI|GDP|IIP|[Xx]uất khẩu|[Nn]hập khẩu)\s+(?!Việt Nam)[{UP}][^\W\d_{UP}]+", text))


def same_figure(claim, passage, title="", day=""):
    """So thẳng con số khi hai bên nêu cùng chỉ tiêu, phạm vi, kỳ, năm, gốc so sánh, chiều tăng giảm và đơn vị (H-38).

    Trả (True hoặc False, con số trong đoạn), hoặc None khi còn một điều chưa đọc được hay chưa chắc. Không dựa vào nhãn AI.
    """
    claim = normalize("NFC", claim)
    ours = _figures(claim)
    if len(ours) != 1 or bounds(claim) or NEGATIVE.search(claim) or AIM_WORDS.search(claim) or AIM_WORDS.search(passage):
        return None
    value, unit, span, year, base, what, way, scope = ours[0]
    if not what or not year or len(numbers(undate(claim))) > 1 + len(SPAN.findall(claim)):
        return None
    whole = {("y", 0), ("n", 12), None}
    dated = year in IN_YEAR.findall(title) or bool(day) and day[:4] == year and (not span or int(day[5:7]) >= {"t": span[1], "n": span[1], "q": span[1] * 3}.get(span[0], 12))
    pool = [x for x in _figures(passage) if x[1] == unit and x[5] == what and x[6] == way and x[7] == scope and (x[2] == span or {x[2], span} <= whole and span)
            and (x[3] == year or x[3] is None and dated) and (x[4] == base or {x[4], base} <= {"year", None})]
    if len({x[0] for x in pool}) != 1:
        return None
    said = pool[0][0]
    text = normalize("NFC", passage)
    spot = next((m.start() for m in NUMBER.finditer(text) if _value(m) == said), len(text))
    # Tựa "CPI khu vực thành thị tháng 11" cho biết con số trong bài chỉ là của khu vực đó.
    if not scope[1] and INDICATOR.search(title) and _partial(_narrow(normalize("NFC", title))):
        return None
    if _elsewhere(normalize("NFC", title)) or _elsewhere(text[:spot]):
        return None
    wrote = next((" ".join((m[0] + (u[0] if (u := UNIT.match(text, m.end())) else "")).split()) for m in NUMBER.finditer(text) if _value(m) == said), f"{said:f}")
    # Câu viết "8%", đoạn ghi 7,96%: khớp vì làm tròn đúng. Câu viết 3,2% mà đoạn ghi 3,27% chỉ là cắt bớt nên không coi là khớp.
    if said == value or _rounded(said, value) and value == said.quantize(value, rounding=ROUND_HALF_UP):
        return True, wrote
    if _rounded(said, value):
        return None
    # Số sơ bộ có thể được chỉnh nhẹ, nên lệch ít thì để AI đọc.
    return None if abs(said - value) < (Decimal(".2") if unit == "%" else said * Decimal(".02")) else (False, wrote)


# "Tại Đà Nẵng và nhiều thành phố khác" không loại trừ Huế.
OPEN_LIST = re.compile(r"(?<!\w)(?:và|cùng|trong số)(?: với)? (?:nhiều|một số|một vài|các|hàng chục|\d+)[^.;:!?]{0,30}(?<!\w)khác(?!\w)|(?<!\w)(?:và nhiều nơi|v\.v|\.\.\.|…)", re.I)
RANK = re.compile(r"(?<!\w)(?:xếp (?:thứ|hạng)|đứng thứ|vị trí thứ|thứ hạng)\s+(\d+)(?:\s*/\s*\d+)?(?!\w)", re.I)
COMPARED = re.compile(r"(?<!\w)(?:so với|so)\s+(?:năm )?((?:19|20)\d\d)(?!\w)", re.I)


def open_places(claim, passage):
    """Danh sách nơi tổ chức còn bỏ ngỏ thì không bác bỏ được nơi nêu trong mệnh đề."""
    return bool(re.search(r"(?<!\w)(?:tại|ở)(?!\w)", claim, re.I) and OPEN_LIST.search(passage))


def old_rank(claim, passage):
    """Thứ hạng trong đoạn là của kỳ trước, hoặc năm trong mệnh đề chỉ được nhắc làm mốc so sánh."""
    if not RANK.search(claim) or not RANK.search(passage):
        return False
    for m in RANK.finditer(passage):
        if (re.search(r"(?<!\w)(?:sau (?:\w+ ){1,5}kỳ|kỳ trước|trước đó|từng|trước đây)(?!\w)[^.!?]*$", passage[max(0, m.start() - 100):m.start()], re.I)
                and re.search(r"^[^.!?]*(?<!\w)(?:tăng|giảm|tụt|lên|tiến|rớt) (?:thêm )?\d+ bậc(?!\w)", passage[m.end():m.end() + 150], re.I)):
            return True
    years = set(IN_YEAR.findall(claim))
    return bool(years) and years <= set(COMPARED.findall(passage)) and not years & set(IN_YEAR.findall(COMPARED.sub(" ", passage)))


def other_index(claim, passage):
    """Chỉ số năng lực sáng tạo và chỉ số năng lực cạnh tranh là hai bảng xếp hạng."""
    topic = re.search(r"(?<!\w)chỉ số ([^\d,.;]{3,80}?)(?= toàn cầu| năm \d{4}|[.,;]|$)", claim, re.I)
    return bool(topic and RANK.search(claim) and "chỉ số" in passage.lower() and topic[1].strip().lower() not in passage.lower())


def rank_agrees(claim, passage):
    ours, theirs = RANK.findall(claim), RANK.findall(passage)
    return len(ours) == 1 and ours == theirs and not re.search(r"(?<!\w)(?:không|chưa|bác bỏ|sai|phủ nhận|đính chính)(?!\w)", passage, re.I)
