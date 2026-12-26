"""S04 §7–20. Quy tắc sau khi đã có nhận xét HC và EQ, không tự đoán dữ kiện còn thiếu.

grade và relations phục vụ luồng hồ sơ có chú giải. appraise và connect chấm đoạn báo tìm được khi người dùng kiểm tin,
dùng cùng một quy tắc phân tầng.
"""
from itertools import combinations
import re

from . import khop_tin as khop, nguon_tin as nguon
from .hop_dong import Assessment, Link
from .truy_hoi import url_key


def rank(checks, quality, reason, *, direct, complete, suitable, primary):
    """(điều kiện sử dụng, tầng, lý do) theo S04 §13 và §19."""
    failed=[f"HC{i:02}" for i,v in enumerate(checks,1) if v=="FAIL"]
    unknown=[f"HC{i:02}" for i,v in enumerate(checks,1) if v=="UNKNOWN" or (v=="N/A" and i<=2)]
    weak=[f"EQ{i:02}" for i,v in enumerate(quality,1) if v in (0,"UNKNOWN","N/A")]
    if failed:
        eligibility,tier="REJECTED","D"
        reason+=" Không đạt "+", ".join(failed)+"."
    elif unknown or weak or not suitable:
        eligibility,tier="CONDITIONAL","C"
        reason+=" Chưa đủ căn cứ về "+", ".join(unknown+weak or ["độ phù hợp"])+"."
    elif primary and direct and complete and all(v==2 for v in quality[:4]):
        eligibility,tier="ELIGIBLE","A"
    else:
        eligibility,tier="ELIGIBLE","B"
        reason+=" Có giới hạn về nguồn hoặc tính trực tiếp, độ đầy đủ."
    return eligibility,tier,reason


def grade(evidence, checks, quality, reason, *, direct, complete, suitable, primary):
    """HC01–07 và EQ01–05 theo thứ tự S04. Tách xuất xứ khỏi điểm tương đồng."""
    eligibility,tier,reason=rank(checks,quality,reason,direct=direct,complete=complete,suitable=suitable,primary=primary)
    return Assessment(evidence=evidence, hard_checks=checks, quality=quality,
                      tier=tier,eligibility=eligibility,direct=direct,complete=complete,
                      suitable=suitable,reason=reason)


def relations(candidates, sources, *, origins=None, chains=None):
    """Chỉ phát hiện phụ thuộc hiển nhiên. Khác URL hoặc nhóm chưa chứng minh độc lập."""
    docs={s.source_id:s for s in sources}
    origins=origins or {}
    chains=chains or {}
    paths={k:{url_key(doc.url),url_key(origins.get(k,doc.url)),
              *(url_key(u) for u in chains.get(k,()))} for k,doc in docs.items()}
    links=[]
    for left,right in combinations(candidates,2):
        a,b=docs[left.source_id],docs[right.source_id]
        same=(a.source_id==b.source_id or url_key(a.url)==url_key(b.url)
              or a.content_hash==b.content_hash or left.evidence_group_id==right.evidence_group_id)
        shared=bool(paths[a.source_id] & paths[b.source_id])
        links.append(Link(left=left.evidence_id,right=right.evidence_id,
            status="DEPENDENT" if same or shared else "UNKNOWN",
            reason=("Cùng dẫn tài liệu gốc." if shared and a.source_id!=b.source_id else
                    "Trùng nguồn hoặc đoạn." if same else "Chưa xác minh nguồn gốc độc lập.")))
    return tuple(links)


# ---- Đoạn báo tìm được khi kiểm tin ----
HC = tuple(f"HC{i:02}" for i in range(1, 8))
EQ = tuple(f"EQ{i:02}" for i in range(1, 6))
TYPES = {
    "OFFICIAL_DATA": "Số liệu thống kê chính thức",
    "STATE_NOTICE": "Thông tin của cơ quan nhà nước",
    "BODY_NOTICE": "Thông tin của tổ chức phụ trách lĩnh vực",
    "ORGAN": "Báo, đài đưa tin về chính cơ quan chủ quản hoặc về mình",
    "PRESS_OWN": "Tin báo chí, có phóng viên của tòa soạn",
    "PRESS_CITED": "Tin báo chí, có dẫn nguồn",
    "PRESS": "Tin báo chí, đoạn và bài không nêu nguồn tin",
    "OPINION": "Ý kiến hoặc nhận định của một bên",
    "OPEN": "Bách khoa mở, ai cũng sửa được",
    "UNKNOWN": "Nguồn chưa xác định",
}
RULE = re.compile(r"(?<!\w)(?:luật|nghị định|nghị quyết|thông tư|quyết định số|hiến pháp|bộ luật)(?!\w)", re.I)
SCIENCE = re.compile(r"(?<!\w)(?:nghiên cứu|vắc[- ]?xin|ung thư|virus|vi rút|thuốc|gene?|bệnh nhân|dịch bệnh)(?!\w)", re.I)
FIGURE = re.compile(r"(?<!\w)(?:GDP|CPI|lạm phát|dân số|kim ngạch|xuất khẩu|nhập khẩu|tỷ lệ|thu ngân sách|tăng trưởng)(?!\w)", re.I)
VIEW = re.compile(r"(?<!\w)(?:cho rằng|nhận định|tin rằng|bình luận|đánh giá rằng|theo tôi|quan điểm|phỏng đoán)(?!\w)", re.I)
DEBUNK = re.compile(r"(?<!\w)(?:tin giả|tin đồn|sai sự thật|bịa đặt|không đúng sự thật|thực hư|bác (?:bỏ )?(?:tin|thông tin)|thất thiệt)(?!\w)", re.I)
# Mệnh đề nói về kế hoạch thì bài đăng trước năm đó vẫn là căn cứ.
AHEAD = re.compile(r"(?<!\w)(?:dự kiến|sẽ|kế hoạch|(?<!tổng )sắp(?! (?:xếp|hạng|đặt)(?!\w))|mục tiêu|chuẩn bị|có hiệu lực|giai đoạn|đến năm|quy hoạch|dự báo)(?!\w)", re.I)
# Nơi và chủ nhà được chọn trước, trừ khi chính mệnh đề kể kết quả.
VENUE = re.compile(r"(?<!\w)(?:đăng cai|chủ nhà|diễn ra (?:tại|ở|từ|vào)|tổ chức (?:tại|ở|từ|vào))(?!\w)", re.I)
RESULT = re.compile(r"(?<!\w)(?:đã|vô địch|thắng|thua|hạ|hòa|đánh bại|đoạt|giành|đăng quang|lên ngôi|về nhì|á quân|bị loại|thiệt mạng|tử vong|thương vong|kết thúc|thu hút|lập kỷ lục|khép lại)(?!\w)", re.I)
# Bốc thăm chia bảng diễn ra trước giải, thường trong một năm.
DRAW = re.compile(r"(?<!\w)(?:(?:cùng|chung) bảng|(?:nằm|rơi|xếp|ở)(?: vào| ở| tại)? bảng|bốc thăm)(?!\w)", re.I)
# Vòng loại và suất dự giải có trước giải, thường trong ba năm.
QUALIFY = re.compile(r"(?<!\w)(?:vòng (?:sơ )?loại|(?:giành|có|đoạt|lấy) (?:được )?(?:vé|suất|quyền)|đủ điều kiện (?:dự|tham dự))(?!\w)", re.I)
# Mệnh đề kể việc đã xong thì không phải kế hoạch, dù có chữ “kế hoạch” hay “mục tiêu”.
GOAL = "mục tiêu|kế hoạch|chỉ tiêu|quy hoạch|giai đoạn|dự toán|tiến độ"
WIN = "vô địch|đăng quang|lên ngôi|về nhì|đánh bại|thiệt mạng|tử vong"
REACH = "hoàn thành|hoàn tất|đạt|vượt|về đích|cán đích"
HAPPEN = "thực hiện|kết thúc|khép lại|xong|khánh thành|khai trương|khai thác|khai giảng|thông xe|mở cửa|vận hành|đi vào|đón|thắng|thua|hạ|đoạt|giành|giải ngân|thu hút|diễn ra|đăng cai|tổ chức"
PAST = re.compile(rf"(?<!\w)(?:đã|vừa|mới) (?:\w+ ){{0,3}}?(?:{REACH}|{WIN}|{HAPPEN})(?!\w)", re.I)
MET = re.compile(rf"(?<!\w)(?:(?:{REACH}) (?:\w+ ){{0,2}}?(?:{GOAL})|{WIN})(?!\w)", re.I)
AIM = r"dự kiến|sẽ|(?<!tổng )sắp(?! (?:xếp|hạng|đặt)(?!\w))|phấn đấu|đặt|đề ra|giao|hướng tới|cam kết|dự báo|kỳ vọng|quyết tâm|chuẩn bị"

# Quy định và mức giá thường được công bố trước ngày bắt đầu áp dụng.
START = re.compile(r"(?<!\w)(?:(?:từ|kể từ) (?:ngày |tháng |năm |đầu |giữa |cuối )?\d|đến (?:hết|cuối) năm)", re.I)


def finished(claim):
    """Mệnh đề khẳng định việc đã xong. Lời hẹn đứng trước động từ thì chưa xong."""
    before = lambda words, end: re.search(rf"(?<!\w)(?:{words})(?!\w)", claim[:end], re.I)
    return (any(not before(AIM, m.end()) for m in PAST.finditer(claim))
            or any(not before(f"{AIM}|{GOAL}", m.start()) for m in MET.finditer(claim)))


def timing(claim, passage, title, day, verdict=""):
    """HC04. Bài đăng trước thời điểm sự việc thì không thể chứng minh việc đó đã xảy ra."""
    years = khop.months(claim)[1]
    # Khi bác bỏ, mốc khác nhau có thể chính là chỗ trái, ket_luan_tin đã xét riêng.
    if verdict != "REFUTED" and khop.other_day(claim, passage):
        return "FAIL", "Đoạn nói về mốc thời gian khác."
    if not years:
        return "N/A", ""
    if day:
        year, months = min(years), khop.months(claim)[0]
        start = f"{year}-{min(months):02}" if len(years) == 1 and len(months) == 1 else year
        whole = set(khop.dates(claim).values())
        if len(years) == 1 and len(whole) == 1:
            d, m = next(iter(whole))
            start = f"{year}-{m:02}-{d:02}"
        if day[:len(start)] < start:
            back = int(year) - int(day[:4])
            planned = AHEAD.search(claim) or VENUE.search(claim) and not RESULT.search(claim) or START.search(claim) and back <= 1
            if planned and not finished(claim) or QUALIFY.search(claim) and back <= 3 or DRAW.search(claim) and not RESULT.search(claim) and back <= 1:
                return "PASS", ""
            return "FAIL", "Bài đăng trước thời điểm nêu trong mệnh đề nên không cho biết việc đã xảy ra."
    if years & khop.months(passage + " " + title)[1] or day and (verdict == "REFUTED" or not khop.undated(claim, passage, title, day)):
        return "PASS", ""
    return "UNKNOWN", "Không rõ đoạn nói về thời điểm nào."


PLACE = re.compile(r"(?<!\w)(?:tại|ở|tỉnh|thành phố|huyện|quận|xã|phường|thị xã|thủ đô)\s+((?:[A-ZĐÀ-Ỹ][\w-]*)(?:\s+[A-ZĐÀ-Ỹ][\w-]*)*)")
SMALL = frozenset("là của và ở tại vào trong từ đến cho với được bị có đã sẽ các những một này đó khi để về ra lên năm tháng ngày ông bà theo trên".split())
ENOUGH_WORDS = .8


def tells(claim, passage):
    """Có một câu trong đoạn chứa phần lớn chữ của mệnh đề. Các chữ nằm rải ở nhiều câu thì mới chỉ cùng chủ đề."""
    words = lambda text: set(re.findall(r"\w+", khop.normalize("NFC", text).lower()))
    need = words(claim) - SMALL
    return not need or max(len(need & words(s)) for s in re.split(r"(?<=[.!?…])\s+", passage)) >= ENOUGH_WORDS * len(need)


def conditions(claim, item, verdict, read):
    """HC01–07 cho một đoạn, xét bằng câu chữ và ngày đăng, không dùng xác suất AI. Trả (trạng thái, các giới hạn).

    PASS là có căn cứ thấy đạt. PART là đạt một phần, còn dùng được kèm giới hạn. UNKNOWN là chưa xác định, N/A là mệnh đề không có điều này để xét.
    """
    passage, title, day = item["passage"], item.get("title") or "", item.get("date") or ""
    around, limits = khop.plain_place(f"{passage} {title}"), []
    known, read = verdict in ("SUPPORTED", "REFUTED"), khop.at_home(read, passage)
    lost = khop.missing_names(read, passage)
    checks = dict(HC01="PASS" if item.get("_traced", True) else "FAIL", HC02="PASS",
                  HC03="N/A" if not khop.names(read) else "PASS" if not lost else "PART" if lost <= .34 or verdict == "REFUTED" else "UNKNOWN")
    if verdict == "SUPPORTED" and DEBUNK.search(title) and not DEBUNK.search(claim):
        checks["HC02"] = "FAIL"
        limits.append("Tựa bài cho biết đây là bài bác tin, đoạn trích có thể đang thuật lại tin sai.")
    checks["HC04"], note = timing(claim, passage, title, day, verdict)
    if note:
        limits.append(note)
    if checks["HC04"] == "N/A" and (ours := khop.months(claim)[0]):
        checks["HC04"] = "PASS" if ours & (khop.months(passage + " " + title)[0] | ({int(day[5:7])} if day else set())) else "PART"
        if checks["HC04"] == "PART":
            limits.append("Đoạn không nhắc lại mốc thời gian trong mệnh đề.")
    places = [khop.plain_place(m[1]) for m in PLACE.finditer(khop.normalize("NFC", claim))]
    checks["HC05"] = "N/A" if not places else "PASS" if all(p in around for p in places) else "PART" if known else "UNKNOWN"
    if checks["HC05"] == "PART" and verdict == "SUPPORTED":
        limits.append("Đoạn không nhắc đủ địa điểm trong mệnh đề.")
    amounts = khop.numbers(khop.undate(claim))
    # Số khác nhau vẫn là cùng đại lượng, chỗ khác đó để phần đọc quyết định (S04 §11).
    same = {unit for _, _, unit in amounts} & {unit for _, _, unit in khop.numbers(khop.undate(passage))}
    checks["HC06"] = "N/A" if not amounts else "PASS" if verdict == "SUPPORTED" or same or not khop.unmatched(khop.undate(read), passage) else "PART" if known else "UNKNOWN"
    if checks["HC06"] == "PART":
        limits.append("Đoạn trái với mệnh đề ở điểm khác, không nêu con số cùng loại để so.")
    checks["HC07"] = "PASS" if known or tells(read, passage) else "UNKNOWN"
    if checks["HC07"] == "UNKNOWN":
        limits.append("Đoạn cùng chủ đề nhưng không có câu nào nói trọn việc nêu trong mệnh đề.")
    return checks, limits, lost


STATISTIC = re.compile(r"(?<!\w)(?:GDP|CPI|tổng sản phẩm trong nước|chỉ số giá tiêu dùng|lạm phát(?: cơ bản)?|chỉ số sản xuất công nghiệp|IIP|kim ngạch (?:xuất|nhập)(?: nhập)? khẩu|xuất siêu|nhập siêu|"
                       r"tổng mức bán lẻ|khách quốc tế|tỷ lệ thất nghiệp|vốn đầu tư (?:trực tiếp )?nước ngoài|dân số)(?!\w)", re.I)


def national(claim):
    """Chỉ tiêu thống kê của Việt Nam. Cục Thống kê là nơi tính và công bố, nên thông cáo của cơ quan này là nguồn gốc, không phải bài thuật lại."""
    if not (STATISTIC.search(claim) and khop.numbers(claim)):
        return False
    rest = re.sub(r"(?<!\w)(?:quý (?:IV|I{1,3})|USD|Cục Thống kê|Tổng cục Thống kê|Việt Nam|cả nước)(?!\w)", " ", STATISTIC.sub(" ", khop.normalize("NFC", claim)))
    return not khop.ABROAD.search(rest) and not khop.LOCAL.search(rest) and not khop.names(rest)


def appraise(claim, item, verdict, code="", why="", read=None):
    """Chấm một đoạn theo S04. verdict, code, why là kết quả đọc của ket_luan_tin.examine cho đúng cặp này.

    read là câu AI đã đọc khi khác mệnh đề gốc, ví dụ đã bỏ mốc thời gian trùng ngày đăng.
    code "HC04" là không đạt, "HC04?" là chưa xác định, "AI" là đoạn không có lỗi mà nhãn AI không dùng được nên không hạ loại bằng chứng.
    Trả dict dùng được ngay cho báo cáo: loại, vai trò, tầng, mức sử dụng, HC, EQ, lý do và giới hạn. Không dùng xác suất của mô hình.
    """
    passage, title, day = item["passage"], item.get("title") or "", item.get("date") or ""
    who = nguon.publisher(item.get("host"))
    source = item.get("_origin") or nguon.origin(passage, item.get("host"))
    near = khop._nearest(claim, passage)
    read = read or claim
    checks, limits, lost = conditions(claim, item, verdict, read)
    if code in checks or code.rstrip("?") in checks:
        checks[code.rstrip("?")] = "UNKNOWN" if code.endswith("?") and checks[code.rstrip("?")] != "FAIL" else "FAIL"
        limits.insert(0, why)
    answered = checks["HC07"] == "PASS"
    # Chỉ có tựa bài, hoặc phải ghép tựa bài mới rõ nghĩa, thì chưa phải một câu đầy đủ trong thân bài (S04 §8).
    headline = bool(item.get("_reread")) or khop.headline(item)

    opinion = bool(VIEW.search(near)) and not VIEW.search(claim)
    state = bool(who and who.kind in (nguon.STATE, nguon.BODY))
    # Trang chính thức chép lại bài của báo khác thì chỉ là nguồn thứ cấp (H-38).
    primary = bool(who) and not (source.relays or source.credits) and (nguon.authority(who, claim, khop.ABROAD) or who.name == "Cục Thống kê" and national(claim))
    kind = ("UNKNOWN" if not who else "OPEN" if who.kind == nguon.OPEN else "OPINION" if opinion else "BODY_NOTICE" if who.kind == nguon.BODY else "STATE_NOTICE" if state else "ORGAN" if primary else
            "PRESS_OWN" if source.own else "PRESS_CITED" if source.named else "PRESS")
    role = "UNCLEAR" if not who else "TERTIARY" if who.kind == nguon.OPEN else "PRIMARY" if primary else "SECONDARY"
    narrow = RULE.search(claim) or SCIENCE.search(claim) or FIGURE.search(claim) and khop.numbers(claim)
    whole = lost == 0 and answered and not headline and (verdict == "REFUTED" or not khop.unmatched(read, passage))
    quality = dict(zip(EQ, (
        0 if not who or who.kind == nguon.OPEN else 2 if primary or source.named else 1,
        "UNKNOWN" if not who else 2 if primary or who.kind == nguon.PRESS and not narrow else 1,
        1 if opinion or lost or not answered else 2,
        2 if whole else 1,
        2 if day and title else 1)))
    if not who:
        limits.append("Trang này không có trong danh mục nguồn nên chưa biết ai chịu trách nhiệm nội dung.")
    elif who.kind == nguon.OPEN:
        limits.append("Bách khoa mở không có tòa soạn chịu trách nhiệm. Chỉ dùng để tìm nguồn gốc.")
    elif role == "SECONDARY" and not state:
        limits.append("Báo chí là nguồn thứ cấp, hệ thống chưa đọc tài liệu gốc.")
    if opinion:
        limits.append("Đoạn thuật ý kiến của một bên, chưa phải sự việc đã được xác nhận.")
    if who and who.kind == nguon.PRESS and not primary and not source.named:
        limits.append("Bài không cho biết lấy tin từ đâu.")
    if narrow and quality["EQ02"] == 1:
        limits.append("Loại mệnh đề này nên đối chiếu thêm văn bản, số liệu hoặc nghiên cứu gốc.")
    if not day:
        limits.append("Không rõ ngày đăng.")
    if headline and answered:
        limits.append("Căn cứ nằm ở tựa bài, chưa thấy câu trong thân bài nói đủ." if not item.get("_reread") else "Phải đọc kèm tựa bài mới rõ đoạn nói về ai, việc gì.")
    if lost and checks["HC03"] in ("PART", "UNKNOWN") and code != "HC03?":
        limits.append("Đoạn không nhắc đủ tên riêng trong mệnh đề.")
    eligibility, tier, _ = rank(tuple(checks.values()), tuple(quality.values()), "", direct=not lost and not opinion and answered, complete=whole,
                                suitable=quality["EQ02"] != "UNKNOWN", primary=primary)
    read = verdict in ("SUPPORTED", "REFUTED")
    use = ("REJECTED" if tier == "D" else "REFERENCE" if tier == "C" else ("MAIN" if tier == "A" else "LIMITED") if read
           else "REFERENCE" if item.get("probabilities") else "UNKNOWN")
    cited = sorted(source.relays) + sorted(source.credits) + sorted(source.bodies)
    reasons = [who.name[0].upper() + who.name[1:] + (", thuộc " + who.owner if who.owner.lower() != who.name.lower() and not who.owner.lower().endswith(who.name.lower()) else "") + "." if who else "Chưa xác định được nơi công bố."]
    if source.own:
        reasons.append("Bài có phóng viên hoặc trao đổi trực tiếp của tòa soạn.")
    if cited:
        reasons.append("Bài dẫn " + ", ".join(cited[:3]) + ".")
    if why and code in ("", "AI"):
        reasons.append(why)
    return dict(name=who.name if who else item.get("host"), type=kind, type_name=TYPES[kind], role=role, tier=tier, eligibility=eligibility, use=use,
                checks=checks, scores=quality, direct=not lost and not opinion and answered, complete=whole, reasons=reasons,
                limits=list(dict.fromkeys(limits)))


OFFICIAL_FIGURE = dict(type="OFFICIAL_DATA", type_name=TYPES["OFFICIAL_DATA"], role="PRIMARY", tier="A", eligibility="ELIGIBLE", use="MAIN",
                       checks=dict.fromkeys(HC, "PASS"), scores=dict.fromkeys(EQ, 2), direct=True, complete=True, group="G1",
                       reasons=["Đúng chỉ tiêu, năm và đơn vị trong bảng do cơ quan thống kê công bố."], limits=[])


def part_of(item, result, ground):
    """(vai trò, lý do) của một đoạn trong kết luận. Vai trò tính sau khi tổng hợp, tách khỏi loại bằng chứng và nhãn quan hệ (S06, H-37)."""
    quality, said = item["quality"], item.get("_why") or ""
    if not item.get("probabilities"):
        return "UNREAD", "AI chưa đọc được đoạn này."
    if quality["use"] == "REJECTED":
        return "EXCLUDED", (quality["limits"] or [said])[0]
    if item["relation"] == "NEI":
        return "REFERENCE", said
    if item.get("_code") == "TORN":
        return "HELD", said
    if quality["tier"] == "C":
        return "REFERENCE", (quality["limits"] or ["Nguồn hoặc một điều kiện bắt buộc còn chưa xác định."])[0]
    if result == "CONFLICT":
        return "DISPUTED", "Có nguồn khác nói ngược lại và chưa phân giải được."
    if result != item["verdict"]:
        return "HELD", "Đoạn có nêu một chiều nhưng các nguồn khác chưa cho phép kết luận theo chiều đó."
    if ground["sufficiency"] == "SUFFICIENT" and item["url"] in ground["used"]:
        return "DECISIVE", "Đoạn này đủ điều kiện quyết định kết luận."
    weak = "đoạn chưa nêu trực tiếp và đủ chi tiết" if not (quality["direct"] and quality["complete"]) else "chưa có nguồn gốc hoặc nguồn thứ hai có dấu hiệu lấy tin độc lập"
    return "SUPPORTING", "Một mình đoạn này chưa đủ để xác nhận vì " + weak + "."


def connect(items):
    """Gắn mã nhóm cho các đoạn và trả quan hệ từng cặp. Mã nhóm chỉ để gom, không chứng nhận độc lập (S04-IND-01)."""
    links, parent = {}, list(range(len(items)))

    def top(i):
        while parent[i] != i:
            i = parent[i]
        return i

    for i, j in combinations(range(len(items)), 2):
        links[i, j] = nguon.relation(items[i], items[j])
        if links[i, j][0] == "DEPENDENT":
            parent[top(j)] = top(i)
    order = list(dict.fromkeys(top(i) for i in range(len(items))))
    for i, item in enumerate(items):
        item["group"] = f"G{order.index(top(i)) + 1}"
    return links
