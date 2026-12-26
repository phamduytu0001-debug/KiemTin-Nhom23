"""H-30, H-31, H-35. Tách câu ghép thành từng ý để tìm và kết luận riêng.

Mỗi ý phải suy ra được từ cả câu, vì một ý bị bác bỏ thì cả câu bị bác bỏ. Có hai trường hợp tách:
vế có chủ thể và động từ riêng, hoặc vế chỉ có hành động và nhận được chủ thể rõ ràng của vế trước.
Chữ "và" thường nối hai danh từ nên chỉ tách khi vế sau qua thêm các chốt ở _apart.

Vế sau được bổ sung chủ thể hoặc tên giải khi câu chỉ cho một cách hiểu (S02 mục 3). Không rõ thì giữ cả câu.
"""
import re

from .so_lieu_mo import VN, parse
from .van_ban import UP

LIMIT = 3
LONGEST = 30  # câu dài hơn thường lồng nhiều lớp, tách theo chữ nối không còn đáng tin
LEADS_IN = re.compile(r"(?:năm|ngày|tháng|từ|tại|ở|theo|trong|sau|trước|vào|tính|đến|tối|sáng|chiều|trưa|đêm|khi|đầu|cuối|giữa|hôm|hiện|mùa|quý|tuần|"
                      r"ngoài ra|bên cạnh|qua|với|kể)(?!\w)", re.I)
# Viết thường: chữ "Đạt" trong tên người không phải động từ.
VERB = re.compile(
    r"(?<!\w)(?:là|có|được|bị|đã|sẽ|đang|không(?! kích| quân| gian| khí)|chưa|phải|hết|tăng|giảm|đạt|thắng|thua|vô địch|xảy ra|diễn ra|cấp(?! quốc gia| tỉnh| huyện| xã| bộ| cao| thấp| độ| \d)|xây|"
    r"mở|ban hành|áp dụng|bắt đầu|thông qua|đổ bộ|tổ chức|trở thành|công bố|thu hút|ký|gặp|thăm|khởi công|khánh thành|"
    r"dẫn đầu|sáp nhập|đắc cử|qua đời|nằm|gồm|chiếm|dừng|bãi bỏ|chấm dứt|về nhì|về nhất|về đích|á quân|đứng (?:đầu|cuối|thứ|nhất|nhì)|"
    r"xếp (?:thứ|hạng)|đăng quang|đánh bại|hạ gục|vượt qua|ghi|đoạt|giành|nhận|trao(?! đổi)|thắng cử|thua cuộc|đăng cai|từ chức|nhậm chức|bổ nhiệm|"
    r"miễn nhiệm|bầu(?! cử)|phê chuẩn|(?<![Hh]ọc )(?<![Tt]hí )(?<![Vv]ệ )(?<![Nn]ữ )(?<![Nn]am )sinh(?! viên| học| hoạt| thái)|mất(?! tích)|kết hôn|ra mắt|bàn giao|khai trương|khai mạc|bế mạc|mua|bán(?! kết| đảo| dẫn)|thâu tóm|(?:xuất khẩu|nhập khẩu|sản xuất)(?= (?:\d|hơn|gần|khoảng))|"
    r"sa thải|tuyển dụng|bắt|bắt giữ|khởi tố|truy tố|tuyên phạt|thu giữ|phát hiện|tấn công|phóng(?! viên| sự)|rút|gia nhập|áp thuế|"
    r"cấm|bỏ|hủy|hoãn|đóng cửa|tái mở|cho phép|khoác áo|chơi cho|không kích|ném bom|thất cử|quay quanh|vào (?:bán kết|tứ kết|chung kết)|vượt(?= \d)|lập đỉnh|"
    r"đính hôn|ly hôn|chia tay|giải nghệ|nghỉ hưu|hạ cánh|bay thử|lọt vào|gây(?! quỹ| dựng| mê)|"
    r"quyết định(?! của| số| này)|(?:dài|rộng|cao|nặng)(?= (?:\d|hơn|gần|khoảng|nhất))|thuộc|kéo dài|chạy|dẫn dắt|giữ|đàm phán|đồng ý|nhất trí|công nhận|ngừng bắn|rơi (?:khỏi|xuống)|tụt|nâng cúp)(?!\w)")
# Vế mở đầu như thế này phụ thuộc vế trước.
TIED = re.compile(r"(?:theo|trong đó|do|nhằm|để|khi|nếu|với|vì|như|gồm|nhất là|đặc biệt|cùng|kể cả|mà|rồi|nên|qua đó|"
                  r"từ đó|sau đó|lại|vẫn|giành|khuyến khích|tạo|làm|gây|khiến|bao gồm|dẫn|đưa|điều đó|các|những|tại|từ|đến|trong|sau|trước|(?:ông|bà|anh|chị|họ|nó|đây|điều này|việc này|cũng))(?!\w)", re.I)
# "Tuyến này", "vụ việc đó" chỉ hiểu được khi đọc cùng vế trước.
POINTS_BACK = re.compile(r"(?<!\w)(?:này|đó|ấy|kia|nói trên|cùng ngày|cùng mùa)(?!\w)", re.I)
YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")
# Tên giải kèm năm: "AFF Cup 2024", "Champions League mùa 2023-2024".
EVENT = re.compile(r"(?:[A-ZĐ][\w-]*\s+)+(?:(?:châu (?:Á|Âu|Phi|Mỹ)|Đông Nam Á|nữ)\s+)*(?:(?:năm|mùa(?: giải)?)\s+)?(?:19|20)\d\d(?:\s?[-–/]\s?(?:19|20)\d\d|/\d\d(?!\d))?")
IN_EVENT = re.compile(r"(?<!\w)(?:á quân|quán quân|vô địch|vua phá lưới|hạng (?:ba|nhì|tư)|về nhì|huy chương|chung kết|bán kết|"
                      r"cầu thủ xuất sắc|của giải)(?!\w)", re.I)
# Danh từ trong "cây cầu này" phải có mặt, hoặc cùng loại, trong chủ thể của vế đầu.
BACK = re.compile(r"^(?:(?:cây|con|chiếc|tòa|ngôi|vị|nhà)\s+)?([^\W\d_]+(?:\s[^\W\d_]+)?)\s+(?:này|đó|nói trên)(?!\w)", re.I)
KIN = {"tuyến": ("metro", "đường sắt", "cao tốc", "tuyến"), "tuyến metro": ("metro",), "doanh nghiệp": ("công ty", "tập đoàn", "hãng"),
       "hãng": ("công ty", "tập đoàn"), "công ty": ("tập đoàn", "hãng"), "địa phương": ("tỉnh", "thành phố"), "tuyến đường": ("đường", "cao tốc")}
PRONOUN = re.compile(rf"(?:[Ôô]ng|[Bb]à|[Aa]nh|[Cc]hị)\s+[{UP}]")


# Từ hành động đứng đầu vế nghĩa là vế đó thiếu chủ thể, dù phía sau còn động từ khác.
OPENS_ACT = re.compile(r"(?:khẳng định|đề nghị|yêu cầu|nghiên cứu|báo cáo|đôn đốc|kết thúc|tiến hành|đảm bảo|bảo đảm|lấy|bôi|bơm|thu hồi|hủy|"
                       r"mở rộng|cải tạo|xây dựng|phát triển|bảo tồn|phòng chống|hỗ trợ|thực hiện|triển khai|tăng cường|thúc đẩy|góp phần|nâng|kéo|"
                       r"trao|nhận|bàn giao|khởi công|bắt|thu giữ|đánh|ghi|trình|xem xét|quảng bá|đặc biệt|đa phần|tuy|dù|mặc dù|tuy nhiên|"
                       r"song|chính vì|liên quan|cậu|em|hai người|thì|hiện|đã|đang|sẽ|chỉ|băn khoăn|nhờ|ngay|vừa|hầu hết|kể từ|dự kiến|dùng|sử dụng|lợi dụng|"
                       r"tồn tại|liên tục|may mắn|mới|xa hơn|quan trọng|quản lý|tổng công ty)(?!\w)", re.I)
# Chủ thể là danh từ chung thì chỉ nhận các động từ ít khi làm danh từ hay bổ ngữ.
PLAIN_VERB = re.compile(r"(?<!\w)(?:là|có|được|bị|đã|sẽ|đang|không(?! kích| quân| gian| khí)|chưa|phải|hết|tăng|giảm|đạt|thắng|thua|vô địch|xảy ra|diễn ra|mở|áp dụng|bắt đầu|"
                        r"thu hút|đổ bộ|dẫn đầu|nằm|gồm|chiếm|dừng|bãi bỏ|chấm dứt|về nhì|á quân|đứng|xếp|dài|rộng|cao|nặng|kéo dài|giữ nguyên)(?!\w)", re.I)


NESTED = re.compile(r"(?<!\w)(?:mà|từ|khi|trong|sau|trước|cho|để)(?!\w)", re.I)
# "Tại Nemo, Hà Lan" hoặc "nối Bình Định, Phú Yên, Khánh Hòa": tên sau dấu phẩy nối tiếp địa chỉ hay danh sách.
PLACE_END = re.compile(rf"(?<!\w)(?:tại|ở|thuộc|bang|tỉnh|quận|phường|xã|huyện|thị xã|thành phố|TP)\s+[{UP}][\w.]*(?:\s+[{UP}][\w.]*)*$|[{UP}][\w.]*,\s+[{UP}][\w.]*(?:\s+[{UP}][\w.]*)*$")


# "cầu Rạch Miễu 2 khánh thành": loại công trình, tổ chức kèm tên riêng cũng là chủ thể rõ như tên riêng.
NAMED = re.compile(rf"(?:bài|bài hát|ca khúc|phim|cầu|sân bay|tuyến|đường|hầm|cao tốc|đội tuyển|đội|hãng|công ty|tập đoàn|bộ phim|bão|tỉnh|thành phố)\s+[{UP}]")
AREA = re.compile(r"(?:quận|huyện|tỉnh|thị xã|phường|xã|thành phố)(?!\w)", re.I)


def _stands(part, later=False):
    """Vế có chủ thể đứng trước động từ và đủ dài để tự đứng. later là vế sau chữ nối, đòi hỏi chặt hơn."""
    plain = later and not part[:1].isupper() and not PRONOUN.match(part) and not NAMED.match(part)
    verb = (PLAIN_VERB if plain else VERB).search(part)
    if OPENS_ACT.match(part) or later and verb and NESTED.search(part[:verb.start()]):
        return False
    # "Leverkusen về nhì", "Liverpool nâng cúp": ngắn nhưng trọn nghĩa.
    short = later and re.fullmatch(rf"(?:[{UP}][\w.-]*\s+)+(?:về nhì|về nhất|á quân|vô địch|nâng cúp|đăng quang|dừng bước|bị loại)", part)
    if not verb or len(part.split()) < 4 and not short or len(part[:verb.start()].split()) < (1 if part[0].isupper() else 2):
        return False
    if POINTS_BACK.search(part):
        return False
    # Giữa câu, "Anh" viết hoa là nước Anh.
    return bool(PRONOUN.match(part)) or later and part.startswith("Anh ") or not TIED.match(part)


def _linked(first, part):
    """Thay "cây cầu này" bằng chủ thể vế đầu khi cùng loại. Trả None nếu không rõ chỉ ai."""
    m = BACK.match(part)
    verb = VERB.search(first)
    if not m or not verb:
        return None
    subject = first[:verb.start()].strip()
    noun = m[1].lower()
    if len(subject.split()) > 8 or re.search(r"(?<!\w)(?:và|với|cùng)(?!\w)|,", subject) \
            or not any(re.search(rf"(?<!\w){re.escape(k)}(?!\w)", subject.lower()) for k in (noun, *KIN.get(noun, ()))):
        return None
    whole = subject + part[m.end():]
    return None if POINTS_BACK.search(whole) else whole


# "Vô địch La Liga" đã nêu giải riêng, không nhận tên giải khác.
OWN_CUP = re.compile(rf"(?<!\w)(?:[Vv]ô địch|[Áá] quân|vua phá lưới|chung kết|đăng quang)\s+(?:của\s+|giải\s+|tại\s+)?[{UP}]|"
                     r"(?<!\w)(?:thắng|giành|đoạt|vào|dự)\s[^,;]*(?:Olympic|Cup|League|Open|Slam|Games|Liga|Serie|Euro|EURO|Wimbledon|Roland Garros|Grand Prix)(?!\w)")
MATCH = re.compile(rf"(?<!\w)(?:thắng(?! cử)|thua(?! lỗ)|đánh bại|hạ gục|vượt qua|ghi bàn|đăng quang|dẫn đầu bảng|về nhất|đứng (?:đầu|cuối|thứ|nhất|nhì)|"
                   rf"xếp (?:thứ|hạng)|nâng cúp|rơi (?:khỏi|xuống)|tụt)(?!\w)|{IN_EVENT.pattern}", re.I)


def _within(parts, claim, kind):
    """Vế nói về giải đấu mà thiếu tên giải thì nhận tên giải duy nhất trong câu.

    Chủ thể khác chỉ nhận khi vế nói thứ hạng, danh hiệu. "PSG thắng Inter 5-0" có thể ở giải khác (H-35).
    """
    events = {m[0].strip() for m in EVENT.finditer(claim)}
    if len(events) != 1:
        return parts
    event = events.pop()
    return [p if YEAR.search(p) or not (MATCH if k == "SAME" else IN_EVENT).search(p) or OWN_CUP.search(p) else
            re.sub(r"\s+của giải$", "", p) + (" của " if re.search(r"của giải$", p) else " tại ") + event for p, k in zip(parts, kind)]


JOINT = re.compile(r"[,;]\s+(?:(?:và|còn|nhưng)\s+)?|\s+(?:và|còn|nhưng)\s+", re.I)
LEAD = re.compile(r"(?:(?:trong|vào)\s+)?năm\s+(?:19|20)\d\d$", re.I)


def figures(claim):
    """Câu nối nhiều số liệu thống kê: tách khi mọi vế, sau khi nhận năm và tên nước dùng chung, đều đọc được."""
    pieces = [p.strip() for p in JOINT.split(claim.rstrip(" .")) if p.strip()]
    lead = pieces.pop(0) if pieces and LEAD.match(pieces[0]) else ""
    if not 2 <= len(pieces) <= LIMIT:
        return []
    shared = lead or next(iter(re.findall(r"năm\s+(?:19|20)\d\d", pieces[0], re.I)), "")
    country = bool(VN.search(pieces[0].lower()))
    parts = []
    for piece in pieces:
        if not YEAR.search(piece) and shared:
            piece = f"{shared[0].upper() + shared[1:]}, {piece}"
        if not VN.search(piece.lower()) and country:
            piece += " tại Việt Nam"
        if not parse(piece)[0]:
            return []
        parts.append(piece[0].upper() + piece[1:] + ".")
    return parts


# Hành động đứng đầu vế thiếu chủ thể. Bỏ các từ hay làm danh từ như "phát triển", "đầu tư", "hợp tác".
ACT = re.compile(
    r"(?:(?:đã|sẽ|đang|cũng|còn|vừa|từng|chính thức|tiếp tục|dự kiến|không(?! còn)|chưa)\s+){0,2}(?P<verb>là|có|được|bị|tăng|giảm|đạt|thắng|vô địch|xây|mở|ban hành|áp dụng|bắt đầu|"
    r"thông qua|đổ bộ|trở thành|công bố|không còn|thua|khoác áo|chơi cho|không kích|ném bom|quay quanh|vượt|"
    r"thu hút|ký|gặp|thăm|khởi công|khánh thành|dẫn đầu|sáp nhập|đắc cử|qua đời|nằm|gồm|chiếm|dừng|"
    r"bãi bỏ|chấm dứt|đăng quang|đánh bại|hạ gục|ghi|đoạt|giành|nhận|trao(?! đổi)|đăng cai|từ chức|nhậm chức|bổ nhiệm|miễn nhiệm|bầu(?! cử)|"
    r"phê chuẩn|sinh(?! phẩm| viên| học| hoạt| thái)|kết hôn|ra mắt|bàn giao|khai trương|khai thác|vận hành|mua|bán(?! kết)|thâu tóm|sa thải|tuyển dụng|bắt giữ|"
    r"khởi tố|truy tố|tuyên phạt|thu giữ|phát hiện|tấn công|phóng(?! viên| sự)|rút|gia nhập|cấm|bỏ|hủy|hoãn|đóng cửa|(?:dài|rộng|cao|nặng)(?= (?:\d|hơn|gần|khoảng|nhất))|thuộc|chạy|"
    r"giữ nguyên|kéo dài|làm|khiến|đính hôn|ly hôn|giải nghệ|nghỉ hưu|hạ cánh|đưa người|lọt vào|gây|đồng ý|nhất trí|công nhận|ngừng bắn|rơi (?:khỏi|xuống)|tụt|nâng cúp|hoàn thành|đón|về nhì|về nhất)(?!\w)", re.I)
# Vế trước chỉ thuật lại, yêu cầu, chọn người: phần sau chữ nối thuộc nội dung của động từ này.
SAYS = re.compile(r"(?<!\w)(?:cho biết|cho rằng|cho hay|nói|khẳng định|tuyên bố|thông báo|nhận định|dự báo|nếu|giả sử)(?!\w)", re.I)
HOLDS = re.compile(r"(?<!\w)(?:cho biết|cho rằng|cho hay|nói|khẳng định|tuyên bố|thông báo|nhận định|đánh giá|dự báo|tiết lộ|chia sẻ|kể|viết|cáo buộc|nghi|đưa tin|dọa|đe dọa|"
                   r"yêu cầu|đề nghị|đề xuất|kiến nghị|kêu gọi|(?<!bàn )giao(?! thông| dịch)|cho phép|giúp|khiến|muốn|quyết định|cam kết|hứa|bầu|bổ nhiệm|phê chuẩn|"
                   r"giữa|nếu|dù|mặc dù|tuy|để|nhằm|có thể|nguy cơ|kế hoạch|dự thảo|đề cử)(?!\w)", re.I)
DENIES = re.compile(r"(?<!\w)(?:không(?! kích| quân| gian| khí)|chưa|chẳng)(?!\w)", re.I)
# Lời phủ định, tin đồn hay lời bác bỏ bao cả câu: tách ra thì vế sau mất phần này và đổi nghĩa.
WHOLE = re.compile(r"^(?:không (?:có chuyện|phải|hề|có việc|có thông tin)|(?:chưa|chẳng|không) có (?:chuyện|việc|quyết định|thông tin|kế hoạch|bằng chứng|căn cứ)|"
                   r"hiếm khi|ít khi|đừng|tin đồn|tin(?! học)|thông tin|chuyện|việc|có tin|nghe đồn|đồn rằng)(?!\w)|"
                   r"(?<!\w)(?:bác (?:bỏ )?(?:tin|thông tin|việc|chuyện)|phủ nhận|lan truyền|tin đồn|đồn (?:rằng|thổi)|về việc)(?!\w)|"
                   r"(?<!\w)(?:là|đều là) (?:tin (?:giả|đồn|sai)|(?:thông tin )?sai|không đúng|không chính xác|bịa đặt|bịa)[^,;]*$", re.I)
# Bắt, xử ai đó: hành vi nêu sau chữ "và" là của người bị bắt, trừ khi vẫn là việc của cơ quan tố tụng.
POLICE = re.compile(r"(?:bắt|bắt giữ|khởi tố|truy tố|tuyên phạt|phát hiện|thu giữ)(?!\w)", re.I)
POLICING = {"bắt giữ", "khởi tố", "truy tố", "tuyên phạt", "thu giữ", "phát hiện", "công bố"}
# Động từ có bổ ngữ là một vật: "ra mắt điện thoại và có màn hình 10 inch" thì "có" nói về điện thoại.
TELLS = re.compile(r"(?:là|có|được|bị|nằm|gồm|thuộc|dài|rộng|cao|nặng|khánh thành|khai trương|qua đời|sinh|diễn ra|tăng|giảm|đạt|chiếm|không|chưa|đã|sẽ|đang)(?!\w)", re.I)
# Tên riêng của thứ được đếm hay đo bị lược ở vế sau: "Dân số Ấn Độ đạt 1,43 tỷ và Indonesia đạt 280 triệu".
TOPIC = re.compile(r"(?:dân số|gdp|lượng|số|xuất khẩu|nhập khẩu|kim ngạch|giá|doanh thu|lợi nhuận|lương|tỷ lệ|sản lượng|doanh số|kinh tế|diện tích|vốn|thu nhập)(?!\w)", re.I)
FUTURE = re.compile(r"(?<!\w)(?:sẽ|(?<!tổng )sắp(?! (?:xếp|hạng|đặt)(?!\w))|dự kiến)(?!\w)", re.I)
COUNTED = re.compile(r"(?:\d|một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười|nhiều|hàng|số còn lại|người|nạn nhân|phần|ngoài ra|đa số|hầu hết)(?!\w)", re.I)
CAUSED = re.compile(r"(?:làm|khiến|gây)(?!\w)", re.I)
FORCE = re.compile(r"^(?:cơn\s+)?(?:siêu bão|bão|vụ|trận|động đất|lũ|dịch|hỏa hoạn)(?!\w)", re.I)
VAGUE = re.compile(r"^(?:cả nước|toàn quốc|công ty|đội|người|nhóm|đơn vị|dự án|nhà máy|anh|chị|ông|bà|họ|nó|cô|đây|ai|việc|trong|tại|ở|theo|sau|trước|khi|"
                   r"từ|đến|với|do|nhờ|vì|nếu|để|các|những|một|hai|\d+)(?:\s+(?:này|đó|ấy|đàn ông|phụ nữ|dân|ta|bé))?$", re.I)
RISE = re.compile(r"(?:tăng|giảm|đạt)(?!\w)", re.I)
BORN = re.compile(r"(?<!\w)(?:sinh|thành lập|khởi công|ra đời)(?!\w)", re.I)
AFTER = re.compile(r"\s+sau khi\s+(?=(?:thắng|đánh bại|hạ gục|vượt qua)\s)", re.I)
PAIRED = ((re.compile(r"\s+(?:không chỉ|không những|chẳng những)\s+(?!thế|vậy)(.+?),?\s+(?:mà\s+)?còn\s+", re.I), r" \1 và "),
          (re.compile(r"\s+vừa\s+(.+?),?\s+vừa\s+", re.I), r" \1 và "),
          (re.compile(r"^(?:trong khi|nếu như)\s+(.+?),\s+(?:thì\s+)?", re.I), r"\1, "))
CUT = re.compile(r"[,;]\s+(?:(?:và|nhưng|còn|song|đồng thời|trong khi(?: đó)?)\s+)?|\s+(?:và|nhưng|(?<!không )(?<!chẳng )(?<!chưa )còn|đồng thời|rồi|trong khi(?: đó)?)\s+", re.I)


PLAIN_NOUNS = {"Hầu", "Cả", "Nhiều", "Đa", "Phần"}
KNOWN = re.compile(r"(?:Quốc hội|Chính phủ|Thủ tướng|Chủ tịch nước|Tổng Bí thư|Bộ Chính trị|Trung ương|Nhà nước|Ngân hàng|Cục|Bộ|Sở|Công an|Cảnh sát|Hải quan|"
                   r"giá|mức|lương|lãi suất|tỷ giá|tỷ lệ|tuyến|cầu|cây cầu|sân bay|đường|cao tốc|hầm|luật|nghị quyết|nghị định|thông tư|bộ phim|"
                   r"cơn|bão|siêu bão|vụ|trận|động đất)(?!\w)(?:\s+[^\W\d_]+){0,3}$", re.I)


def _subject(part):
    """Chủ thể của vế, hoặc rỗng khi quá chung hoặc không chắc nằm ở đâu."""
    verb = VERB.search(part)
    subject = part[:verb.start()].strip() if verb else ""
    subject = re.sub(r"\s+(?:hiện|cũng|vừa|từng|chính thức|đều|lần đầu|dự kiến|sắp)$", "", subject, flags=re.I)
    words = subject.split()
    if not 1 <= len(words) <= 9 or VAGUE.match(subject) or re.search(r"[,:;]|(?<!\w)(?:và|với|cùng|mà|khi|theo|ở)(?!\w)", subject):
        return ""
    # Kết thúc bằng tên riêng hoặc số, hay là loại chủ thể đã biết, thì mới chắc phần này không lẫn trạng từ và động từ.
    clean = words[-1][:1].isupper() and (len(words) > 1 or words[0] not in PLAIN_NOUNS) or words[-1][-1].isdigit() or KNOWN.match(subject)
    return subject if clean and not OPENS_ACT.match(subject) else ""


def _apart(left, right, joint):
    """Chữ "và" đứng một mình: chắc rằng nó nối hai việc, không nối hai danh từ."""
    if FUTURE.search(left) and not FUTURE.search(right):
        return False  # không rõ "sắp" có áp cho vế sau không
    if TOPIC.match(left) and not TOPIC.match(right) and re.match(rf"[{UP}]", right) and (v := VERB.search(right)) and RISE.match(v[0]):
        return False
    if joint.strip().lower() != "và":
        # "SEA Games 33 ở Thái Lan, SEA Games 32 ở Lào": cùng loại hoặc có năm thì là chủ thể mới, không phải địa chỉ.
        verb = VERB.search(right)
        fresh = left.split()[0].lower() == right.split()[0].lower() or verb and YEAR.search(right[:verb.start()])
        address = PLACE_END.search(left) and (right[:1].isupper() or AREA.match(right))
        # Sau dấu phẩy, danh từ chung thường nối tiếp danh sách hoặc giải thích vế trước, không mở ra việc mới.
        if joint.strip() == "," and not (fresh or right[:1].isupper() or NAMED.match(right) or PRONOUN.match(right) or verb and (
                verb[0] in ("được", "bị", "tăng", "giảm") or KNOWN.match(right[:verb.start()].strip()))):
            return False
        return not SAYS.search(left) and (bool(fresh) or joint.strip() != "," or not address)
    # "Nobel Văn học được trao cho A và Nobel Hòa bình được trao cho B": vế sau mở đầu và dùng động từ như vế trước thì là việc thứ hai.
    twin = left.split()[0].lower() == right.split()[0].lower() and (v := VERB.search(left)) and (w := VERB.search(right)) and v[0] == w[0]
    if not twin and re.search(rf"(?<!\w)(?:cho|giữa|giúp|để)\s+[{UP}][\w.]*(?:\s+[{UP}][\w.]*)*$", left):
        return False  # "tạo cơ hội cho Nga và Trung Quốc gây ảnh hưởng"
    verb = VERB.search(left)
    rest = left[verb.end():].split() if verb else []
    if _held(left, right) or not verb or len(rest) < (0 if DONE_ACT.match(verb[0]) else 1 if RISE.match(verb[0]) or rest and rest[-1][:1].isupper() else 2):
        return False
    mine, other = left[:verb.start()].split(), right.split()
    named = bool(re.match(rf"(?:ông |bà |anh |chị )?[{UP}][\w.-]*(?:\s+(?:[{UP}][\w.-]*|\d+))*(?:\s+(?:trăng|trời|đất))?\s+(?:(?:đã|sẽ|đang|cũng|vừa|chính thức)\s+)*(?:{VERB.pattern})", right))
    return named or bool(mine) and mine[0].lower() == other[0].lower() or bool(
        (v := VERB.search(right)) and (RISE.match(verb[0]) and RISE.match(v[0]) or v[0] == verb[0] == "được" and len(right[:v.start()].split()) > 1))


DONE_ACT = re.compile(r"(?:lập đỉnh|thất cử|qua đời|đăng quang|từ chức|đắc cử)(?!\w)")


def _held(left, right):
    """Vế trước thuật lại, yêu cầu hay phủ định thì vế sau có thể nằm trong đó. Vế sau tự phủ định thì không còn mơ hồ."""
    return bool(HOLDS.search(left) or DENIES.search(left) and not DENIES.search(" ".join(right.split()[:6])))


def _carried(first, left, part):
    """Vế chỉ có hành động nhận chủ thể của vế đầu: "VinFast bán xe và mở nhà máy" cho ý "VinFast mở nhà máy"."""
    m = ACT.match(part)
    if not m or len(part.split()) < 3 or POINTS_BACK.search(part) or _held(left, part) or not _stands(first):
        return None
    verb, start = VERB.search(left), VERB.search(first)
    if start and start[0].lower() in ("được", "bị") and m["verb"].lower() not in ("là", "có", "được", "bị", "trở thành", "nằm", "dài", "thuộc"):
        return None  # "được đơn vị A khánh thành, bàn giao": chủ thể của vế sau là đơn vị A
    act = m["verb"].lower()
    if verb and (POLICE.match(verb[0]) and act not in POLICING or act in ("là", "có", "nằm", "gồm", "thuộc") and not TELLS.match(verb[0])):
        return None
    subject = _subject(first)
    if not subject or not verb or len(left[verb.end():].split()) < 1 or m["verb"].lower() in ("là", "có", "được", "bị") and len(part.split()) < 4:
        return None
    if CAUSED.match(m["verb"]) and not FORCE.match(subject):
        return None
    ahead = FUTURE.search(first)
    return f"{subject} {'sẽ ' if ahead and not FUTURE.search(part) else ''}{part}"


_NAME = rf"[{UP}][\w.-]*(?:\s+[{UP}][\w.-]*)*"
# "Mỹ và Trung Quốc đàm phán": hai bên cùng làm một việc, chữ "và" không nối hai việc.
TOGETHER = re.compile(rf"^({_NAME}(?:, {_NAME})*) (và|cùng) ({_NAME})(?=\s+(?:(?:đã|sẽ|đang|cùng|vừa|chính thức)\s+)*(?:{VERB.pattern}))")
BOTH = re.compile(r"(?<=\s)(?:và|còn|nhưng|rồi)\s+(?:cả\s+)?hai (?:nước|bên|đội|quốc gia)(?=\s)", re.I)
_GLUE = "\u2060"    # giữ chỗ cho chữ "và" trong chủ thể ghép khi cắt câu


def _both(claim):
    """ "Ấn Độ không kích Pakistan và hai nước ngừng bắn": thay "hai nước" bằng đúng hai tên đứng trước."""
    m = BOTH.search(claim)
    verb = VERB.search(claim)
    if not m or not verb or verb.start() > m.start():
        return claim
    left = re.match(_NAME, claim[:verb.start()].strip())
    right = re.match(rf"\s+({_NAME})(?=\s|$)", claim[verb.end():m.start()])
    if TOGETHER.match(claim):
        pair = TOGETHER.match(claim)[0]
    elif left and left[0] == claim[:verb.start()].strip() and right:
        pair = f"{left[0]} và {right[1]}"
    else:
        return claim
    return claim[:m.start()] + claim[m.start():].split()[0] + " " + pair + claim[m.end():]


def ideas(claim):
    """Tách ý, giữ nguyên chủ thể ghép "A và B"."""
    whole = _both(claim.strip())
    glued = re.sub(rf"(?:^|(?<= và )|(?<= còn ))({_NAME}) và ({_NAME})(?=\s+(?:(?:đã|sẽ|đang|cùng|vừa|chính thức)\s+)*(?:{VERB.pattern}))", lambda m: f"{m[1]}{_GLUE}{m[2]}", whole)
    found = [p.replace(_GLUE, " và ") for p in _ideas(glued)]
    return found if len(found) > 1 else [claim.strip()] if _GLUE in glued or whole != claim.strip() else _ideas(claim)


APPOINT = re.compile(rf"^(?P<head>.*?(?<!\w)(?:bầu|bổ nhiệm|phê chuẩn|cử|chỉ định|giới thiệu)) (?P<a>(?:ông|bà|đồng chí|anh|chị)? ?{_NAME}) (?P<r1>(?:giữ chức(?: vụ)?|làm|đảm nhiệm|giữ cương vị) [^,;]+?),? "
                     rf"(?:và|còn) (?P<b>(?:ông|bà|đồng chí|anh|chị)? ?{_NAME}) (?P<r2>(?:giữ chức(?: vụ)?|làm|đảm nhiệm|giữ cương vị) [^,;]+?)\.?$")


def appointments(claim):
    """"Quốc hội bầu ông A giữ chức X và ông B giữ chức Y" là hai việc bầu, mỗi người một chức."""
    m = APPOINT.match(claim)
    if not m or re.search(rf"(?<!\w)(?:giữ chức|làm|đảm nhiệm|giữ cương vị)(?!\w)", m["r2"][8:]):
        return []
    when = re.search(r"\s+(?:(?:vào|trong|từ) )?(?:ngày|tháng|năm) [\d/]+.*$", m["r2"])
    first = m["r1"] + (when[0] if when and not YEAR.search(m["head"] + m["r1"]) else "")
    return [f"{m['head']} {m['a']} {first}.", f"{m['head']} {m['b']} {m['r2']}."]


NAMED_AS = re.compile(r"(?<!\w)(?:ghi danh|công nhận|công bố|xếp hạng|bình chọn|vinh danh|coi|xem|gọi)(?!\w)(?!.*(?<!\w)là(?!\w))", re.I)
TAIL_AS = re.compile(rf"(?:{_NAME})(?:,? (?:và )?{_NAME})* là(?!\w)")


def _ideas(claim):
    """Danh sách ý, kèm phần thời gian hoặc nơi chốn đứng đầu câu. Câu đơn trả về một phần tử."""
    claim = claim.strip()
    if re.search(r"(?<!\w)(?:hoặc|hay là)(?!\w)", claim, re.I):
        return [claim]  # chỉ cần một vế đúng, không ghép theo kiểu "và"
    if found := figures(claim):
        return found
    if WHOLE.search(claim) or len(claim.split()) > LONGEST or re.search(r"[.!?]\s+[" + UP + "]", claim[:-1]) and not re.search(r"(?:TP|Tp|ĐH|GS|TS|PGS|H|Q|P|S)\.\s+[" + UP + "]", claim):
        return [claim]
    if found := appointments(claim):
        return found
    text = claim
    for pattern, plain in PAIRED:
        text = pattern.sub(plain, text, count=1)
    text = AFTER.sub(", ", text)
    pieces, start = [], 0
    for m in CUT.finditer(text):
        pieces.append((text[start:m.start()], m[0]))
        start = m.end()
    pieces.append((text[start:].rstrip(" ."), ""))
    # "UNESCO ghi danh Yên Tử - Côn Sơn, Kiếp Bạc là di sản thế giới": "là di sản" bổ nghĩa cho cả danh sách, không phải một ý riêng.
    for i in range(len(pieces) - 1, 0, -1):
        if NAMED_AS.search(pieces[i - 1][0]) and re.search(rf"{_NAME}$", pieces[i - 1][0]) and TAIL_AS.match(pieces[i][0]):
            pieces[i - 1:i + 1] = [(pieces[i - 1][0] + pieces[i - 1][1] + pieces[i][0], pieces[i][1])]
    lead, found, kind, joint = "", [], [], ""  # kind: OWN chủ thể riêng, SAME nhận chủ thể vế đầu
    for text, after in pieces:
        if joint.strip().lower() == "rồi" and not (found and ACT.match(text)):
            # "xong rồi mới…": chỉ tách khi vế sau là một việc nối tiếp của cùng chủ thể.
            if found:
                found[-1] += joint + text
            else:
                lead += text + after
            joint = after
            continue
        whole = found and (_linked(found[0], text) or joint.strip().lower() != "còn" and _carried(found[0], found[-1], text))
        if whole:
            kind.append("SAME")
        elif _stands(text, bool(found)) and (not found or _stands(found[-1]) and _apart(found[-1], text, joint)
                                and not (COUNTED.match(text) and not text[:1].isupper())):
            whole = text
            kind.append("OWN")
        if whole:
            found.append(whole)
        elif found:
            found[-1] += joint + text
        else:
            lead += text + after
        joint = after
    if not 2 <= len(found) <= LIMIT or lead and not LEADS_IN.match(lead):
        return [claim]
    parts = _dated(_within(found, claim, ["SAME" if "SAME" in kind else "OWN", *kind[1:]]), kind) if not YEAR.search(lead) else found
    whole = [lead + p for p in parts]
    if YEAR.search(claim):
        # Vế không có mốc năm và không rõ thuộc sự kiện nào thì giữ nguyên câu.
        for p, k in zip(whole, kind):
            if not YEAR.search(p) and (MATCH.search(p) or k == "OWN" and (RISE.search(p) or ROLE.search(p))):
                return [claim]
    return [p[:1].upper() + p[1:] + "." for p in whole]


# "Hà Nội là thủ đô" đúng ở mọi thời điểm đang xét, không cần mốc năm của vế bên cạnh. Chức vụ thì đổi người theo năm.
JOB = (r"(?:(?:tân|cựu|quyền|phó|đương kim) )*(?:tổng thống|thủ tướng|chủ tịch|tổng bí thư|bí thư|bộ trưởng|thứ trưởng|"
       r"giám đốc|tổng giám đốc|ceo|hlv|huấn luyện viên|đội trưởng|đại sứ|thống đốc|thị trưởng)")
STATE = re.compile(rf"(?<!\w)(?:nằm|là(?! {JOB}))(?!\w)", re.I)
ROLE = re.compile(rf"(?<!\w)là {JOB}(?!\w)", re.I)


def _dated(parts, kind):
    """Vế sau có chủ thể khác, cùng động từ, mà không nêu năm thì hiểu theo năm của vế đầu.

    Việc khác loại thì để không năm: "Facebook ra mắt năm 2004 và Mark Zuckerberg mua Instagram" không nói mua năm nào (H-35).
    Năm sinh, năm trong tên giải cũng không dùng chung.
    """
    years = set(re.findall(r"(?<!\w)(?:năm\s+|\d{1,2}/)((?:19|20)\d\d)", parts[0], re.I))
    if len(years) != 1 or EVENT.search(parts[0]) or BORN.search(parts[0]):
        return parts
    year, verb = years.pop(), VERB.search(parts[0])
    alike = lambda p: verb and (v := VERB.search(p)) and v[0] == verb[0]
    return [p if YEAR.search(p) or not i or k == "SAME" or STATE.search(p) or not alike(p) else f"{p} năm {year}" for i, (p, k) in enumerate(zip(parts, kind))]


def tangled(claim):
    """Câu kể từ hai việc trở lên nhưng không tách được thành ý riêng."""
    return len(ideas(claim)) == 1 and sum(bool(VERB.search(p)) for p in CUT.split(claim)) > 1
