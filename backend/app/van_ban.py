"""S01–S02. Văn bản cục bộ, chỉ mục Unicode [start,end) và xếp hạng thử có giải thích."""
from collections import Counter
from dataclasses import dataclass, field
import re
import unicodedata

from .hop_dong import AnalysisRequest, Block, Claim, ClaimSet, ClaimSpan, NewsDocument, Scope, Snapshot, Span, digest


# Chữ thường và chữ hoa tiếng Việt. Khoảng "à-ỹ" trong Unicode lẫn cả chữ hoa nên phải liệt kê.
_MARKED = "àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ"
LOW, UP = "a-z" + _MARKED, "A-Z" + _MARKED.upper()

NUMBER = re.compile(
    r"(?<!\w)[+−-]?\d+(?:[.,:/–-]\d+)*(?:\s?(?:%|‰|"
    r"(?:điểm phần trăm|phần trăm|(?:nghìn|triệu|tỷ|tỉ) (?:đồng|USD|EUR|tấn|người)|"
    r"kg|km(?:/h|²|2)?|m[²³]|ha|tấn|USD|EUR|VND|đồng)\b))?", re.I)
RELATIVE = (r"hôm qua|hôm nay|ngày mai|(?:sáng|chiều|tối|đêm) nay|"
            r"(?:tuần|tháng|quý|năm) (?:này|nay|ngoái|tới)|năm sau|vừa qua")
TIME = re.compile(
    r"\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|ngày \d{1,2} tháng \d{1,2} năm \d{4}|"
    r"năm \d{4}|(?:quý (?:IV|I{1,3}|[1-4])|tháng (?:1[0-2]|0?[1-9]))(?:[/ ](?:năm )?\d{4})?|"
    r"(?:cùng kỳ|quý trước|năm trước)|" + RELATIVE + r")\b", re.I)
AMBIGUOUS = re.compile(
    r"(?:^|[,;:]\s+)(?:họ|nó|theo đó|điều này|đây là|ông cho biết|bà cho biết)\b|"
    r"^(?:(?:đã|sẽ|dự kiến) )?(?:tăng|giảm|đạt) [+\-−]?\d|"
    r"^(?:năm|tháng|quý|tuần) trước\b|"
    r"\b(?:(?:ông|bà|anh|chị) ấy|(?:đơn vị|công ty|doanh nghiệp|tập đoàn|địa phương|"
    r"chỉ tiêu|con số|tổ chức|cơ quan|thành phố|giai đoạn|thông tin|vấn đề|vụ việc|sự việc|vụ án|sự cố|cáo buộc|động thái) này|tại đây|" + RELATIVE + r")\b", re.I)
OPINION = re.compile(
    r"^(?:tôi (?:(?:rất|không|chưa) )?(?:thấy|thích|mong|nghĩ|vui|buồn)|theo tôi|"
    r"thật tuyệt|ước gì|đẹp quá|đây là (?:một )?(?:kết quả )?(?:rất )?(?:đáng khích lệ|tuyệt vời))\b",re.I)
EMOTIVE = re.compile(r"^(?:đáng lo|thật đáng tiếc|điều đáng mừng|thật bất ngờ) là (.+)$",re.I)
FACT = re.compile(r"\b(?:đã|sẽ|chưa|có|không|ban hành|mở|tăng|giảm|công bố|là|tổ chức|cung cấp|khai trương|đạt|tuyên bố)\b",re.I)
# Ước muốn, lời chúc và giả định trái thực tế không khẳng định điều gì, kể cả khi có con số.
WISH = re.compile(r"^(?:ước gì|giá như|giá mà|mong (?:sao|rằng|là|ước)|hy vọng|cầu mong|chúc|xin chúc)(?!\w)", re.I)
# Dấu đầu dòng và số thứ tự không thuộc nội dung câu.
BULLET = re.compile(r"^(?:[-–—•*+▪●]\s+|\(?\d{1,2}[.)]\s+(?=\D)|\(?[a-zđ][)]\s+)+", re.I)
QUOTES = "“”\"«»"
# Chủ ngữ chỉ hiểu được nhờ câu trước (S02 mục 3): "Ông sẽ…", "Tập đoàn đã…", "Vụ việc…".
# "Bà con", "cô bé", "ông lão" là danh từ, không phải đại từ.
_NOUN = "con|bé|gái|giáo|dâu|chú|lão|cụ|cố|chủ|bố|mẹ|trùm|em|chị|bà|trai|hùng|ruột|nội|ngoại|họ|rể|sinh viên"
PERSON = re.compile(rf"^(?P<who>(?:(?P<title>ông|bà|anh|chị|cô|cậu)(?! (?:{_NOUN})(?!\w))(?: (?:ấy|ta|này))?|họ|nó))(?=\s+(?-i:[{LOW}]))", re.I)
GROUP = re.compile(r"^(?P<who>(?P<title>công ty|tập đoàn|doanh nghiệp|ngân hàng|hãng|đội bóng|đội tuyển|câu lạc bộ|trường|bệnh viện|bộ|sở|tỉnh|"
                   r"thành phố|huyện|dự án|nhà máy|nghệ sĩ|ca sĩ|cầu thủ|tiền đạo|huấn luyện viên)(?: (?:này|trên|đó))?)"
                   r"(?:(?<=này)|(?<=trên)|(?<=đó)|(?=\s+(?:sẽ|đã|đang|có|được|bị|cũng|không|chưa|vừa|dự kiến|cho biết|cho hay|tuyên bố|công bố|từng|là|đạt|tăng|giảm)(?!\w)))", re.I)
# "Lễ hội sẽ trở lại" sau câu nói về "Lễ hội hoa phượng đỏ Hải Phòng": danh từ chung nhắc lại một chủ thể đã có tên.
AGAIN = re.compile(rf"^(?P<who>[{UP}][^\W\d_]*(?: [{LOW}]+){{0,2}}?)(?: (?:này|trên|đó))?(?=\s+(?:sẽ|đã|đang|được|bị|cũng|chưa|vừa|dự kiến|từng|là|có|không)(?!\w))")
EVENT = re.compile(r"^(?:vụ việc|sự việc|vụ tai nạn|vụ cháy|nạn nhân|nghi phạm|hung thủ|người này|người đàn ông|người phụ nữ|cô bé|cậu bé|cô gái|cô giáo|cô dâu|chàng trai|ông lão|ông cụ|bà cụ|anh trai|chị gái|cuộc thi|giải đấu|trận đấu|"
                   r"sự kiện|chương trình|đây|đó|điều đó|việc này|việc đó)(?: (?:này|trên|đó))?(?=\s+(?:sẽ|đã|đang|có|được|bị|cũng|không|chưa|vừa|"
                   r"dự kiến|xảy ra|diễn ra|làm|khiến|từng|là)(?!\w))", re.I)
# Tên một chữ dễ lẫn với danh từ chung viết hoa đầu câu. Từ mượn thì ngược lại, không phải tên riêng.
SHORT_NAMES = {"mỹ", "nga", "anh", "pháp", "đức", "ý", "úc", "nhật", "hàn", "bỉ", "áo", "séc", "lào"}
LOAN = {"startup", "showroom", "video", "clip", "fan", "website", "robot", "camera", "vaccine", "vắc", "virus"}
SYLLABLE = re.compile(r"(?:ngh?|[ckt]h|gh|gi|nh|ph|tr|qu|[bcdđghklmnpqrstvx])?[aeiouyàáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵ]{1,3}(?:ch|ng|nh|[cmnpt])?")
NAME = rf"[{UP}][\w-]*(?:\s+[{UP}][\w-]*)*"
# Tên tổ chức chỉ dùng thay thế khi đọc được trọn vẹn: loại hình đứng giữa nằm trong danh sách, sau tên là động từ hoặc dấu câu.
KIND = r"(?:\s+(?:cổ phần|tnhh|chứng khoán|du lịch|hàng không|điện lực|thương mại|công nghệ|nước giải khát|bóng đá|bóng chuyền))?"
AFTER = (r"(?=\s*(?:[.,;:()!?]|$)|\s+(?:đã|sẽ|đang|vừa|là|có|được|bị|cũng|không|chưa|từng|cho biết|cho hay|công bố|tuyên bố|thông báo|"
         r"đạt|tăng|giảm|mở|ký|tổ chức|khai trương|ra mắt|lãi|lỗ|thắng|thua|vào|trong|ngày|năm|tháng)(?!\w))")
# Các loại này hay có tên viết thường xen giữa ("Bộ Y tế", "Trường tiểu học…") nên không ghép, chỉ báo cần ngữ cảnh.
PLAIN = {"bộ", "sở", "trường", "dự án", "nhà máy"}
# Câu nói thẳng rằng nội dung vừa nêu là sai. Khi đó bài đang đính chính chứ không đưa tin.
CORRECTION = re.compile(r"^(?:đây|đó|điều này|điều đó|(?:thông )?tin (?:trên|này|đó)|(?:các )?thông tin (?:trên|này|đó))\s+(?:hoàn toàn\s+)?"
                        r"(?:là\s+)?(?:một\s+)?(?:hoàn toàn\s+)?(?:(?:tin giả|tin sai|thông tin sai|tin đồn|bịa đặt|sai sự thật|không có thật|không đúng sự thật)(?!\w)|"
                        # "Đây là sai." khác "Đây là sai phạm nghiêm trọng".
                        r"(?:sai|không đúng|không chính xác)(?=\s*(?:[.,;!…]|$)))", re.I)
ABBREV = re.compile(r"(?:\b(?i:TS|ThS|GS|PGS|TP|BS|Q|P|TPHCM|Mr|Mrs|Ms|Dr)|\b[A-ZĐ])\.$")
# "Thắng bảng A. Dân số…": chữ cái là tên bảng, lớp, loại nên dấu chấm vẫn kết thúc câu.
LETTERED = re.compile(r"(?<!\w)(?:bảng|nhóm|khối|lớp|hạng|loại|vitamin|khu|lô|gói|cúm|phương án|đội)\s+[A-ZĐ]\.$", re.I)
VI = re.compile(rf"[{_MARKED}]|\b(?:và|của|tại|cho|trong|năm|có|là|không)\b",re.I)


def normalize(raw: str, *, kind: str, url: str | None, scope: Scope,
              original_url=None,retrieved_at=None,title=None) -> NewsDocument:
    if len(raw)>30_000:
        raise ValueError("TEXT_TOO_LONG")
    warnings = []
    blocks = []
    parts = []
    cursor = 0
    # Dòng bị ngắt giữa câu (dòng sau mở bằng chữ thường) được nối lại. Bảng thì giữ từng dòng.
    # "iPhone…" hoặc một chỉ tiêu kèm năm riêng, như "gdp … năm 2022", mở một câu mới.
    for m in re.finditer(rf"[^\r\n]+(?:(?<![.!?…:;|])\r?\n(?=[^\S\r\n]*[{LOW}](?![).]))(?![^\S\r\n]*(?:[a-z]+[A-Z]|(?:gdp|cpi|fdi|dân số|lạm phát|tuổi thọ|kinh tế|tăng trưởng)(?!\w)[^\r\n]*(?:19|20)\d\d))(?![^\r\n]*[|\t])[^\r\n]+)*",raw):
        s = unicodedata.normalize("NFC",m[0])
        table = "|" in s or "\t" in s
        s = "".join(" " if unicodedata.category(ch) == "Cc" and ch != "\t" else ch for ch in s)
        line = (s.strip(" ") if table else " ".join(s.split()))
        if not line.strip():
            continue
        if table:
            warnings.append("TABLE_REQUIRES_CONTEXT")
        start = cursor + int(bool(parts))
        cursor = start + len(line)
        parts.append(line)
        blocks.append(Block(block_id=f"B{len(blocks)+1:04}",start=start,end=cursor,text=line,
                            raw_span=Span(start=m.start(),end=m.end()),
                            role="table" if table else "title" if start==0 and title==line else "paragraph"))
    text = "\n".join(parts)
    if not text or not any(x.isalnum() for x in text):
        raise ValueError("EMPTY_CONTENT")
    if len(text)>30_000:
        raise ValueError("TEXT_TOO_LONG")
    if max(len(raw),len(text))>15_000:
        warnings.append("LONG_TEXT")
    language = "vi" if VI.search(text) else None
    if not language:
        warnings.append("LANGUAGE_UNCERTAIN")
    if scope.extraction_completeness == "PARTIAL":
        warnings.append("PARTIAL_EXTRACTION")
    return NewsDocument(document_id="D"+digest(text)[:24],input_type=kind,normalized_text=text,
        raw_sha256=digest(raw),original_text=raw,original_url=original_url,retrieved_at=retrieved_at,title=title,
        blocks=tuple(blocks),language=language,scope=scope,source_url=url,
        warnings=tuple(dict.fromkeys(warnings)))


def read_text(request: AnalysisRequest) -> NewsDocument:
    if request.input_type != "text":
        raise ValueError("TEXT_ONLY")
    scope = (Scope(extraction_completeness="PARTIAL",assessment_scope="USER_EXCERPT",
                   scope_reason="Người dùng chọn kiểm tra đoạn trích.") if request.excerpt else
             Scope(extraction_completeness="FULL",assessment_scope="FULL_INPUT",
                   scope_reason="Chỉ đánh giá văn bản đã nhập."))
    return normalize(request.content,kind="text",url=None,scope=scope)


def split_sentences(text):
    start = 0
    for m in re.finditer(r'[.!?…]+[”"’)]*(?=\s|$)',text):
        end = m.end()
        if end < len(text) and (ABBREV.search(text[max(start,end-10):end]) and not LETTERED.search(text[start:end]) or re.fullmatch(r"\s*\d{1,2}\.",text[start:end])):
            continue
        yield start,end
        start=end
        while start < len(text) and text[start].isspace():
            start += 1
    if start<len(text):
        yield start,len(text)


def terms(s):
    return set(re.findall(r"\w+",s.casefold()))


def entities(s):
    names, current = [], []
    for word in re.findall(r"[^\W\d_]+|[\d.,:!?]+",s):
        if word[0].isupper():
            current.append(word)
        else:
            if current:names.append(" ".join(current))
            current=[]
    if current:names.append(" ".join(current))
    return tuple(names)


@dataclass
class Candidate:
    text: str
    original: str
    spans: list = field(default_factory=list)
    table: bool = False
    status: str = "CHECKABLE"
    unclear: bool = False
    denied: bool = False
    label: bool = False
    alone: bool = False
    priority: float | None = None
    selected: bool = False
    features: dict = field(default_factory=dict)


# Số nằm trong tên gọi: "Quốc lộ 45", "Mỹ Thuận 2", "Vành đai 3". Đuôi là chữ thường chỉ đơn vị thì không tính.
_NAMED_NUMBER = re.compile(rf"(?<!\w)[{UP}]\w*(?: [{LOW}]+)? \d{{1,3}}(?=\s*(?:$|[,;:()–-]|(?:và|đến|tới|đoạn|giai đoạn|qua)(?!\w)))"
                           r"|(?<!\w)(?:giai đoạn|số|tuyến|gói|khu|đợt) \d{1,3}(?!\w)")


def label_only(x):
    """Tiêu đề mục hoặc chú thích ảnh chỉ gọi tên sự vật, không kể việc gì."""
    text = x.text
    return (not x.alone and not re.search(r"[.!?…][”\"’)]*$", text) and not FACT.search(text)
            and bool(_NAMED_NUMBER.search(text)) and not NUMBER.search(_NAMED_NUMBER.sub(" ", text)))


_MEASURED = re.compile(r"\d{3}|\d[.,/:]\d|\d\s?(?:%|‰|[a-zà-ỹ]*\s?(?:đồng|USD|người|tấn|km|kg|ha|m²|lượt|ca|độ)(?!\w))", re.I)


def bare_heading(text):
    """Dòng không có dấu kết câu, không nêu tên riêng, số đo hay ngày tháng: tiêu đề mục như "Chưa lượng hóa chi phí phát sinh"."""
    from .tach_y import VERB  # nạp muộn vì tach_y dùng mô-đun này
    line = text.strip(" “”\"'‘’")
    # "Cảng hàng không quốc tế Long Thành": chỉ là tên gọi, không kể việc gì.
    if line and not re.search(r"[.!?…:;][”\"’)]*$", text.strip()) and len(line.split()) <= 14 and not _MEASURED.search(line) and not VERB.search(line.replace("hàng không", "")):
        return True
    return (not re.search(r"[.!?…:;][”\"’)]*$", text.strip()) and len(line.split()) <= 14 and not _MEASURED.search(line)
            and not re.search(rf"(?<=[{LOW}”\"] )[“\"]?[{UP}]", line) and not re.fullmatch(rf"(?:[{UP}]\w*\s?){{2}}.*", line)
            and not _own_name(line.split()[0], ()) if line else False)


def classify(x):
    text = x.text
    if x.label:
        return "CONTEXT_REQUIRED"
    if x.table:
        return "CONTEXT_REQUIRED"
    if WISH.match(text) or CORRECTION.match(text):
        return "NON_CHECKABLE"
    # Không dùng chính chữ “không” trong “tôi không thích” làm dấu hiệu sự kiện.
    opinion = OPINION.match(text)
    if text.rstrip('”"’)').endswith("?") or (opinion and not (
            NUMBER.search(text) or FACT.search(text, opinion.end()))):
        return "NON_CHECKABLE"
    if x.unclear or AMBIGUOUS.search(text):
        return "CONTEXT_REQUIRED"
    if not VI.search(text) and not FACT.search(text):
        return "UNSUPPORTED"
    if label_only(x):
        x.label = True
        return "CONTEXT_REQUIRED"
    if NUMBER.search(text) or FACT.search(text):
        return "CHECKABLE"
    # "Nga tấn công Ukraine.", "Trái đất quay quanh Mặt trời.": câu kể trọn vẹn thì vẫn kiểm được.
    # Cả ô nhập chỉ có một dòng thì người dùng hay bỏ dấu chấm cuối.
    return "CHECKABLE" if len(text.split()) >= 4 and (x.alone or text.endswith(".")) else "CONTEXT_REQUIRED"


def tidy(sentence):
    """Bỏ dấu đầu dòng và ngoặc kép bao ngoài. Không đổi chữ nào của câu."""
    text = BULLET.sub("", sentence).strip()
    if text[:1] in QUOTES and text and not any(q in text[1:].rstrip(" .!?…")[:-1] for q in QUOTES):
        text = re.sub(rf"[{QUOTES}](?=[.!?…]*$)", "", text[1:])
    elif text[-1:] in QUOTES and text and not any(q in text[:-1] for q in QUOTES):
        text = text[:-1]
    return text.strip()


def _own_name(word, texts):
    """Từ mở đầu câu là tên riêng, như "Messi", "Nga", chứ không phải danh từ chung viết hoa vì đứng đầu câu."""
    low = word.lower()
    if " " in word or low in LOAN:
        return False
    return (low in SHORT_NAMES or not SYLLABLE.fullmatch(low)
            or any(re.search(rf"[^\W\d_]\s+{re.escape(word)}(?!\w)", t) for t in texts))


def resolve(sentence, before):
    """(câu đã rõ chủ ngữ, còn mơ hồ hay không). before là các câu liền trước, gần nhất ở cuối.

    Chỉ thay khi câu liền trước cho đúng một tên đi kèm chính danh xưng đó: "Ông Nam…" rồi "Ông sẽ…". Không đoán:
    "Hà Nội mưa lớn. Ông đã đi họp." báo cần ngữ cảnh (H-32).
    """
    if EVENT.match(sentence):
        return sentence, True
    previous = before[-1] if before else ""
    if m := PERSON.match(sentence):
        title = (m["title"] or "").lower()
        if title == "anh" and not before:
            return sentence, False  # nước Anh
        named = {" ".join(x[1].split()) for x in re.finditer(rf"(?<!\w)(?i:{title})\s+({NAME})", previous)} if title else set()
        if len(named) == 1:
            return f"{title.capitalize()} {named.pop()}{sentence[m.end('who'):]}", False
        return sentence, True
    if m := GROUP.match(sentence):
        noun = m["title"].lower()
        named = set() if noun in PLAIN else {
            " ".join(x[0].split()) for x in re.finditer(rf"(?<!\w)(?i:{noun}{KIND})\s+{NAME}{AFTER}", previous)}
        if len(named) == 1:
            name = named.pop()
            return name[:1].upper() + name[1:] + sentence[m.end("who"):], False
        return sentence, True
    if m := AGAIN.match(sentence):
        # Danh từ chung nhắc lại một chủ thể đã có tên. Ghép tên dễ hỏng câu nên chỉ báo cần ngữ cảnh.
        noun = re.escape(m["who"].lower())
        if not _own_name(m["who"], [sentence, *before[-2:]]) and any(re.search(rf"(?<!\w)(?i:{noun})(?:\s+[{LOW}]+){{0,5}}?\s+{NAME}", x) for x in before[-2:]):
            return sentence, True
    return sentence, False


COORDINATED = re.compile(
    r"(?P<head>[^.!?;:“”\"()\n]{1,240}?\sđạt\s)"
    r"(?P<left>(?:doanh thu|lợi nhuận|doanh số) \d+(?:[.,]\d+)* (?:tỷ|triệu|nghìn) đồng)"
    r" và (?P<right>(?:doanh thu|lợi nhuận|doanh số) \d+(?:[.,]\d+)* (?:tỷ|triệu|nghìn) đồng)"
    r"(?P<end>\.?)",re.I)

COMPARISON = re.compile(
    r"(?P<head>Theo [^.!?;,:“”\"()\n]{1,100}, (?:doanh thu|lợi nhuận|doanh số) "
    r"(?:quý (?:IV|I{1,3}|[1-4])|tháng (?:1[0-2]|0?[1-9]))(?:(?:/| năm )\d{4})? )"
    r"(?P<left>đạt \d+(?:[.,]\d+)* (?:tỷ|triệu|nghìn) đồng), "
    r"(?P<right>(?:tăng|giảm) \d+(?:[.,]\d+)*% so với (?:cùng kỳ(?: năm \d{4})?|quý trước))"
    r"(?P<end>\.?)", re.I)
UNSAFE_SPLIT = re.compile(
    r"\b(?:nếu|không|chưa|chẳng|trừ|hoặc|chỉ khi|cả|và|nhưng|tổng|miễn là|với điều kiện)\b", re.I)


def atomic(sentence):
    """Chép nguyên tiền tố dùng chung. Không bỏ lời dẫn, điều kiện hoặc gốc so sánh."""
    intro = EMOTIVE.fullmatch(sentence)
    if intro and NUMBER.search(intro[1]) and FACT.search(intro[1]) and not intro[1].endswith("?"):
        sentence = intro[1]
    m = COORDINATED.fullmatch(sentence) or COMPARISON.fullmatch(sentence)
    if not m or UNSAFE_SPLIT.search(m["head"]):
        return (sentence,)
    return tuple(m["head"]+m[k]+m["end"] for k in ("left","right"))


def extract(doc: NewsDocument, config: Snapshot) -> ClaimSet:
    if doc.scope.extraction_completeness=="PARTIAL" and not doc.scope.user_confirmed:
        raise ValueError("NEED_USER_ACTION")
    pool = {}
    before = []
    for n, b in enumerate(doc.blocks):
        # Tiêu đề mục: dòng trơ đứng ngay trước một đoạn văn có dấu kết câu, không phải tiêu đề bài.
        after = doc.blocks[n+1].text.strip() if n + 1 < len(doc.blocks) else ""
        label = n > 0 and b.role != "title" and bool(re.search(r"[.!?…][”\"’)]*$", after)) and bare_heading(b.text)
        spans = [(0,len(b.text))] if b.role == "table" else split_sentences(b.text)
        for i,j in spans:
            sentence = b.text[i:j]
            if not any(c.isalnum() for c in sentence):
                continue
            if b.role == "table":
                parts, unclear = (sentence,), False
            else:
                clean = tidy(sentence)
                if not re.search(r"[^\W\d_]{2}", clean):
                    continue
                if CORRECTION.match(clean) and pool:
                    next(reversed(pool.values())).denied = True
                full, unclear = resolve(clean, before)
                before.append(full)
                parts = atomic(full)
            for part in parts:
                # Một câu lặp trong tiêu đề có thể thiếu dấu chấm. Câu phụ thuộc ngữ
                # cảnh ở hai nơi khác nhau chưa chắc nói về cùng chủ thể hoặc thời kỳ.
                key = (part.casefold().removesuffix("."),
                       b.start+i if b.role == "table" or unclear or AMBIGUOUS.search(part) else None)
                x = pool.setdefault(key,Candidate(part,sentence,unclear=unclear,alone=len(doc.blocks)==1 and j==len(b.text),label=label))
                if not x.spans or x.spans[-1].start != b.start+i:
                    x.spans.append(ClaimSpan(block_id=b.block_id,start=b.start+i,end=b.start+j,
                                             quote=sentence if sentence!=x.original else None))
                x.table |= b.role == "table"
    records=list(pool.values())
    vocabulary=Counter()
    for x in records:
        x.status=classify(x)
        if x.status != "NON_CHECKABLE":
            vocabulary.update(terms(x.text))
    # Rubric cục bộ thử nghiệm. Không dùng độ dễ tìm nguồn làm trọng số.
    for i,x in enumerate(records):
        words=terms(x.text)
        numbers=tuple(NUMBER.findall(x.text))
        names=entities(x.text)
        key_fact=bool(re.search(r"\b(?:thông báo chính|nội dung chính|kết luận chính)\b",x.text,re.I))
        main = key_fact or (x.spans[0].start==records[0].spans[0].start and x.status=="CHECKABLE")
        critical = True if main else (False if x.status=="CHECKABLE" and len(records)==1 else None)
        if not main and re.match(r"^(?:ví dụ|chi tiết phụ|phụ lục)\b",x.text,re.I):
            critical = False
        reason = ("Nêu trực tiếp thông điệp chính." if key_fact else
                  "Giả thuyết theo câu mở đầu có dữ kiện." if main else
                  "Ví dụ hoặc chi tiết phụ được nêu rõ." if critical is False else
                  "Chưa đủ dấu hiệu để xác định vai trò trong toàn bài.")
        central = sum(vocabulary[w]>1 for w in words)/max(1,len(words))
        material = 1. if main else (.6 if central>=.3 or numbers else .3)
        specific = (int(bool(numbers))+int(bool(names)))/2
        x.features=dict(words=words,central=central,material=material,specific=specific,
                        critical=critical,reason=reason,numbers=numbers,names=names)
    eligible=[x for x in records if x.status=="CHECKABLE"]
    picked=[]
    for _ in range(min(config.top_k,len(eligible))+1):
        pending=[x for x in eligible if not x.selected]
        for x in pending:
            f=x.features
            novelty=1-max((len(f["words"] & w)/max(1,len(f["words"] | w)) for w in picked),default=0.)
            x.priority=.35*f["central"]+.35*f["material"]+.15*f["specific"]+.15*novelty
        if not pending or len(picked)==config.top_k:break
        best=max(pending,key=lambda x:(x.priority,x.features["material"],-x.spans[0].start))
        best.selected=True
        picked.append(best.features["words"])
    claims=[]
    for i,x in enumerate(records,1):
        f=x.features
        level="HIGH" if f["material"]==1 else "MEDIUM" if f["material"]==.6 else "LOW"
        warnings=[]
        if re.search(r"\b(và|nhưng|đồng thời)\b",x.text,re.I):warnings.append("POSSIBLE_COMPOUND")
        if x.original!=x.text:warnings.append("SHARED_CONTEXT")
        if x.denied:warnings.append("DENIED_IN_TEXT")
        if x.label:warnings.append("SECTION_LABEL")
        if x.status=="CONTEXT_REQUIRED" and (x.unclear or AMBIGUOUS.search(x.text)):
            warnings.append("UNRESOLVED_REFERENCE")
        claims.append(Claim(claim_id=f"C{i:04}",original_spans=tuple(x.spans),original_text=x.original,
            normalized_claim=x.text,checkability_status=x.status,
            context_text=x.original if x.original!=x.text else None,
            integrity_status="PASSED" if x.status=="CHECKABLE" else "UNRESOLVED",
            importance_level=level,is_critical_claim=f["critical"],criticality_reason=f["reason"],
            priority_score=x.priority,selected=x.selected,
            selection_reason="Top-5 theo C/M/F/N." if x.selected else "Ngoài Top-5." if x.status=="CHECKABLE" else x.status,
            quantities=f["numbers"],entities=f["names"],temporal_context=tuple(TIME.findall(x.text)),
            warnings=tuple(warnings)))
    result=ClaimSet(document_id=doc.document_id,claims=tuple(claims))
    result.check(doc,config)
    return result
