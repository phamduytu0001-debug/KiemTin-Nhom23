"""H-29, H-31. Kết luận từ nhiều đoạn báo: hai mô hình cùng đọc, kèm kiểm con số, tên riêng, ngày và nơi.

mDeBERTa học trên đoạn tự tìm là người đọc chính. PhoBERT M09 có quyền phủ quyết khi nghiêng mạnh về chiều ngược lại.
Mức và luật chọn trên 360 câu hiệu chỉnh cùng các câu đã xem ở H-29, H-30, khóa trước khi chấm bộ mới.
Xem evaluation/giao_thuc_h31.json.
"""
import re
from unicodedata import normalize

from . import khop_tin as khop, kho_bao

SUPPORT_EVENT = .65  # độ liên quan tối thiểu để ủng hộ
SAME_EVENT = .75     # độ liên quan tối thiểu để bác bỏ
LEAN = .6           # mức nghiêng bác bỏ của bài đăng sau đủ để giữ lại kết luận ủng hộ
STRONG = .9          # điểm tối thiểu của người đọc chính
MISSING_NAMES = .34  # phần tên riêng được phép vắng
REST = .95           # khi tên khác, phần còn lại của câu phải khớp gần hết
SURE = .95          # cả hai mô hình cùng bác bỏ từ mức này thì chấp nhận đoạn thiếu tên đang bị nói sai
SURE_EVENT, SURE_NAMES = .65, .67  # mức liên quan tối thiểu và phần tên được vắng khi đó
LONG = 9             # câu có từ chừng này chữ ngoài tên riêng thì trùng gần hết là cùng một tin
VETO = .95           # PhoBERT nghiêng về chiều ngược lại từ mức này thì không kết luận


def _same_story(claim, passage):
    """Chỉ khác tên riêng, phần còn lại trùng gần hết. Câu ngắn thì phải là việc chỉ có một chủ thể."""
    have = set(re.findall(r"\w+", normalize("NFC", passage).lower()))
    gone = {w.lower() for name in khop.names(claim) for w in name.split()} - have
    kept = " ".join(w for w in re.findall(r"\w+", claim) if w.lower() not in gone)
    return bool(gone and kept) and (khop.exclusive(claim) or len(kept.split()) >= LONG) \
        and kho_bao.store().relevance(kept, passage) >= REST


def _day(item):
    return item.get("date") or ""


# Mỗi chốt gồm mã, lý do cho người đọc và phép thử. Chốt nào đúng thì đoạn không được dùng theo chiều đó.
# "HC04" là đoạn không đạt điều kiện S04 §7 đó. "HC04?" là đoạn thiếu dữ kiện nên chưa xác định được. "AI" là đoạn không có lỗi, chỉ nhãn AI
# không hợp với điều đoạn viết. Ba trường hợp này khác nhau về chất lượng bằng chứng dù cùng dẫn tới chưa kết luận (H-37).
EITHER = (
    ("HC06", "Hai bên dùng khác chỉ tiêu, kỳ thống kê hoặc kỳ gốc để so sánh.", lambda c, p, i: khop.other_figure(c, p)),
    ("HC06", "Con số trong đoạn chỉ là của một khu vực, thị trường hoặc là ước tính của tổ chức khác.", lambda c, p, i: khop.part_only(c, p)),
    ("HC04", "Thứ hạng trong đoạn là của kỳ khác.", lambda c, p, i: khop.old_rank(c, p)),
    ("HC06?", "Chưa xác định được đây là cùng một chỉ số xếp hạng.", lambda c, p, i: khop.other_index(c, p)),
    ("HC04", "Đoạn nói về ngày, tháng hoặc năm khác với mệnh đề.", lambda c, p, i: khop.other_day(c, p)),
    ("HC07", "Đoạn chỉ đặt câu hỏi, không khẳng định điều gì.", lambda c, p, i: khop.question(p)),
    ("HC07", "Đoạn chỉ nói mục tiêu hoặc kỳ vọng, chưa nói kết quả.", lambda c, p, i: khop.aim(c, p)),
    ("HC06", "Con số trong đoạn là số dự báo hoặc số của vài tháng, không cùng kỳ với mệnh đề.", lambda c, p, i: khop.other_basis(c, p)),
    ("HC04", "Đoạn nói về mùa giải khác.", lambda c, p, i: khop.other_season(c, p)),
    ("HC04", "Đoạn nói về một khóa khác của cùng cơ quan.", lambda c, p, i: khop.other_term(c, p)),
    ("HC07", "Đoạn chỉ nêu chỉ tiêu hoặc thành tích, chưa nói có đạt chỉ tiêu hay không.", lambda c, p, i: khop.goal_only(c, p)),
    ("HC03", "Đoạn nói về một cuộc thi khác.", lambda c, p, i: khop.other_pageant(c, p)),
    ("HC06", "Xuất khẩu và nhập khẩu là hai chiều khác nhau.", lambda c, p, i: khop.other_flow(c, p)),
    ("HC06", "Đoạn nói về mặt hàng khác.", lambda c, p, i: khop.other_goods(c, p)),
    ("HC07", "Đoạn mới nói đề xuất, đề cử, mong muốn hoặc việc sắp làm, chưa nói việc đã xảy ra.", lambda c, p, i: khop.not_yet(c, p)),
    ("HC07", "Đoạn thuật lời ẩn danh hoặc tin lan truyền, không ai chịu trách nhiệm.", lambda c, p, i: khop.nobody_says(c, p)),
    ("HC03", "Đội nữ, đội trẻ và đội tuyển quốc gia là các đội khác nhau.", lambda c, p, i: khop.other_side(c, p)),
    ("HC05?", "Đoạn không nhắc nơi nêu trong mệnh đề.", lambda c, p, i: khop.other_place(c, p, i.get("title") or "")),
)
SUPPORT = (
    ("HC04", "Tựa bài cho biết sự việc còn là giả định khi bài đăng.", lambda c, p, i: khop.assumed(c, i.get("title") or "")),
    ("HC07?", "Đoạn chưa đủ sát với mệnh đề để ủng hộ.", lambda c, p, i: i["similarity"] < SUPPORT_EVENT),
    ("HC03?", "Đoạn thiếu nhiều tên riêng của mệnh đề.", lambda c, p, i: khop.missing_names(khop.at_home(c, p), p) > MISSING_NAMES),
    ("HC03", "Đoạn nêu một tên khác gần giống tên trong mệnh đề.", lambda c, p, i: khop.lookalike(c, p)),
    ("HC06?", "Đoạn không có con số của mệnh đề.", lambda c, p, i: bool(khop.unmatched(c, p)) or khop.uncounted(c, p)),
    ("HC06?", "Đoạn chỉ nói số lượng chung chung, không xác nhận con số của mệnh đề.", lambda c, p, i: khop.vague_count(c, p)),
    ("AI", "Hai bên nói ngược nhau về việc đạt chỉ tiêu.", lambda c, p, i: khop.goal_agrees(c, p) is False),
    ("HC07", "Một bên chỉ nêu giả định.", lambda c, p, i: khop.assumed(c, p)),
    ("HC04?", "Năm trong mệnh đề không có trong đoạn, tựa bài hay ngày đăng.", lambda c, p, i: khop.undated(c, p, i.get("title") or "", _day(i))),
    ("HC04?", "Đoạn không nêu ngày của mệnh đề và bài không đăng quanh ngày đó.", lambda c, p, i: khop.day_unsaid(c, p, _day(i))),
    ("HC04?", "Đoạn, tựa bài và ngày đăng không cho biết tháng nêu trong mệnh đề.", lambda c, p, i: khop.month_unsaid(c, p, i.get("title") or "", _day(i))),
    ("HC06", "Tỷ lệ trong đoạn là của kỳ khác với mệnh đề.", lambda c, p, i: khop.other_figure(c, p, "SUPPORT")),
    ("HC07", "Một bên nói đây là tin giả, bên kia thì không.", lambda c, p, i: khop.denied(c, p)),
    ("HC07", "Hai bên khác nhau về mức chắc chắn.", lambda c, p, i: khop.unsure(c, p)),
    ("HC07", "Nguyên nhân và kết quả bị đảo.", lambda c, p, i: khop.reversed_cause(c, p)),
    ("HC07?", "Đoạn không nói việc này gây ra việc kia.", lambda c, p, i: khop.no_link(c, p)),
    ("HC04", "Đoạn nói đã mở lại, mệnh đề nói đang đóng.", lambda c, p, i: khop.reopened(c, p)),
    ("HC05?", "Mệnh đề nói toàn bộ, đoạn không nói vậy.", lambda c, p, i: khop.overreach(c, p)),
    ("AI", "Đoạn nêu bên thắng khác với mệnh đề.", lambda c, p, i: khop.same_result(c, p) is False),
    ("AI", "Đoạn cho biết đội trong mệnh đề đã thua chung kết.", lambda c, p, i: khop.champion(c, p) is False),
    ("HC04", "Đoạn viết trước khi giải ngã ngũ.", lambda c, p, i: khop.undecided(c, p)),
    ("HC03?", "Đoạn không nhắc vòng đấu nêu trong mệnh đề, có thể là trận khác.", lambda c, p, i: khop.other_round(c, f"{i.get('title') or ''}. {p}")),
    ("HC07", "“Một trong những” không có nghĩa là đứng đầu.", lambda c, p, i: khop.one_of_many(c, p)),
    ("HC03", "Người nêu bằng chữ viết tắt không trùng nhau.", lambda c, p, i: khop.other_initials(c, p)),
    ("HC03", "Lời nói trong đoạn là của người khác.", lambda c, p, i: khop.other_speaker(c, p)),
    ("HC07", "Đoạn thuật lời suy đoán chưa được xác nhận.", lambda c, p, i: khop.opinion_only(c, p)),
    ("HC07", "Đoạn chỉ nêu điều kiện.", lambda c, p, i: khop.conditional(c, p)),
    ("HC04", "Bài đăng đã hơn một năm, chức vụ hiện nay có thể đã đổi.", lambda c, p, i: khop.outdated(c, _day(i))),
    ("HC04", "Đoạn chỉ nhắc thành tích trước đây.", lambda c, p, i: khop.no_title(c, p)),
    ("AI", "Đoạn kể đội trong mệnh đề thắng trận, mệnh đề nói đội dừng bước.", lambda c, p, i: khop.won_instead(c, p)),
    ("HC07?", "Đoạn không nêu chính việc được hỏi.", lambda c, p, i: khop.act_missing(c, p)),
    ("HC06", "Đoạn nói mua cổ phần, không phải mua lại cả công ty.", lambda c, p, i: khop.stake_only(c, p)),
    ("HC06", "Đoạn nói về một thứ hạng khác.", lambda c, p, i: khop.other_rank(c, p)),
)
REFUTE = (
    ("HC05?", "Danh sách địa điểm chưa đầy đủ, không loại trừ nơi nêu trong câu.", lambda c, p, i: khop.open_places(c, p)),
    ("HC06", "Con số trong đoạn so với kỳ liền trước, không so được với con số của mệnh đề.", lambda c, p, i: khop.other_figure(c, p, "REFUTE")),
    ("AI", "Hai con số chỉ khác nhau do làm tròn.", lambda c, p, i: khop.only_rounded(c, p)),
    ("AI", "Đoạn nêu đúng con số này, hoặc chỉ nêu số của một phạm vi khác, nên không trái với mệnh đề.", lambda c, p, i: khop.scoped_out(c, p)),
    ("AI", "Hạng trong đoạn trùng với hạng được nêu, chưa có cơ sở để bác bỏ bằng số.", lambda c, p, i: khop.rank_agrees(c, p)),
    ("HC04?", "Hai bên cùng ngày, chỉ lệch một buổi.", lambda c, p, i: khop.near_hour(c, p)),
    ("HC06?", "Đoạn không đếm thứ mà mệnh đề đếm.", lambda c, p, i: khop.other_count(c, p)),
    ("HC04", "Đoạn gắn với một năm cụ thể, mệnh đề không nêu năm.", lambda c, p, i: khop.other_period(c, p)),
    ("HC06", "Có nhiều lần dự báo, số khác nhau không trái nhau.", lambda c, p, i: khop.other_forecast(c, p)),
    ("AI", "Đoạn viết gần đúng nguyên văn mệnh đề nên không thể bác bỏ.", lambda c, p, i: khop.stated(c, p)),
    ("AI", "Đoạn nêu đúng người, giải, nơi và năm trong mệnh đề nên không thể bác bỏ.", lambda c, p, i: khop.same_crown(c, p)),
    ("AI", "Hai bên nêu cùng một người được trao nên không thể bác bỏ.", lambda c, p, i: khop.same_owner(c, p)),
    ("AI", "Đoạn đã nêu đủ nội dung mệnh đề nên không thể bác bỏ.", lambda c, p, i: khop.all_told(c, p)),
    ("AI", "Đoạn chỉ nói số lượng chung chung, không trái với con số của mệnh đề.", lambda c, p, i: khop.vague_count(c, p, refuting=True)),
    ("AI", "Đoạn ghi đúng ngày của sự việc này nên không thể bác bỏ.", lambda c, p, i: khop.same_mark(c, p)),
    ("AI", "Đoạn kể đúng người đó vào đúng chức đó nên không thể bác bỏ.", lambda c, p, i: khop.same_seat(c, p)),
    ("AI", "Chức danh này có nhiều người cùng giữ, người khác được bổ nhiệm không loại trừ người nêu trong mệnh đề.", lambda c, p, i: khop.shared_post(c, p)),
    ("AI", "Hai bên nói cùng chiều về việc đạt chỉ tiêu.", lambda c, p, i: khop.goal_agrees(c, p) is True),
    ("HC03", "Đoạn nói về người khác giữ một chức khác.", lambda c, p, i: khop.other_seat(c, p)),
    ("HC06", "Mệnh đề nói tổng tỷ số, đoạn không nêu tổng tỷ số khác.", lambda c, p, i: khop.leg_only(c, p)),
    ("AI", "Đoạn kể đủ các đội cùng bảng nêu trong mệnh đề.", lambda c, p, i: khop.same_group(c, p)),
    ("AI", "Đoạn chỉ nói ai vô địch, không trái với việc đội kia về nhì.", lambda c, p, i: khop.beaten_finalist(c, p)),
    ("HC04", "Đoạn nêu mức tối thiểu, con số có thể đã tăng.", lambda c, p, i: khop.grown(c, p)),
    ("HC04", "Số thương vong lúc đầu thường thấp hơn số sau cùng.", lambda c, p, i: khop.early_toll(c, p)),
    ("AI", "Đoạn gọi đúng chức danh trong mệnh đề.", lambda c, p, i: khop.named_so(c, p)),
    ("HC04", "Đoạn viết khi việc còn dở.", lambda c, p, i: khop.earlier_stage(c, p)),
    ("HC04", "Đoạn viết trước khi giải ngã ngũ.", lambda c, p, i: khop.undecided(c, p)),
    ("HC04", "Đoạn nói việc chưa xảy ra vào lúc bài đăng, sau đó có thể đã khác.", lambda c, p, i: khop.not_by_then(c, p, _day(i))),
    ("HC03", "Đoạn nói về giải đấu khác.", lambda c, p, i: khop.other_cup(c, p)),
    ("HC04", "Bài đăng lúc khác hẳn, có thể nói về lần khác.", lambda c, p, i: khop.elsewhen(c, p, _day(i))),
    ("HC07", "Đoạn bác một tin đồn khác.", lambda c, p, i: khop.other_rumour(c, p)),
    ("AI", "Đoạn nêu cùng kết quả với mệnh đề.", lambda c, p, i: khop.same_result(c, p) is True or khop.champion(c, p) is True),
    ("HC03", "Đoạn kể bên khác làm một việc mà nhiều bên cùng làm được.", lambda c, p, i: khop.other_doer(c, p)),
    ("HC04", "Đoạn chỉ là dự báo trước khi việc xảy ra.", lambda c, p, i: khop.only_expected(c, p)),
    ("HC04", "Đoạn viết trước trận hoặc không nêu kết quả.", lambda c, p, i: khop.no_outcome(c, p)),
    ("HC07", "Đoạn kể một việc liên quan nhưng không trái với mệnh đề.", lambda c, p, i: khop.no_grounds(c, p)),
    ("HC07", "Đoạn kể một lần khác của loại việc có thể làm nhiều lần, hai việc cùng đúng được.", lambda c, p, i: khop.another_time(c, p)),
    ("HC04", "Đoạn nói về một lần thắng khác của cùng người hoặc đội.", lambda c, p, i: khop.other_edition(c, p)),
    ("HC03", "Đoạn nhắc nhà vô địch nhưng không nêu là ai.", lambda c, p, i: khop.unnamed_winner(c, p)),
    ("HC04", "Đoạn kể chuyện ở thời kỳ trước.", lambda c, p, i: khop.long_ago(c, p)),
    ("HC04", "Đoạn viết khi việc này còn sắp xảy ra.", lambda c, p, i: khop.about_to(c, p)),
    ("HC04", "Đoạn không trái với việc công trình đã mở.", lambda c, p, i: khop.may_be_open(c, p, _day(i))),
    ("AI", "Đoạn nêu cùng người kế nhiệm.", lambda c, p, i: khop.same_successor(c, p)),
    ("HC03", "Đoạn nói về viện khác của quốc hội.", lambda c, p, i: khop.other_house(c, p)),
    ("HC03", "Đoạn nói về danh hiệu khác.", lambda c, p, i: khop.another_title(c, p)),
    ("HC04", "Đoạn viết trước khi có kết quả.", lambda c, p, i: khop.before_outcome(c, p)),
)
# Đoạn chưa phải lời khẳng định một việc đã xảy ra, dù AI nghiêng về chiều nào (H-37).
STATUS = (
    ("HC07", "Đoạn chỉ nêu giả định.", lambda c, p, i: khop.assumed(c, p)),
    ("HC07", "Đoạn chỉ nêu điều kiện.", lambda c, p, i: khop.conditional(c, p)),
    ("HC07", "Đoạn thuật lời suy đoán chưa được xác nhận.", lambda c, p, i: khop.opinion_only(c, p)),
    ("HC04", "Đoạn viết trước khi giải ngã ngũ.", lambda c, p, i: khop.undecided(c, p)),
)
NOT_SAME = "Chưa đủ dấu hiệu đoạn nói về cùng sự việc để bác bỏ."
UNREAD = "AI không đọc được cặp này nên không dùng để kết luận."
UNCLEAR = "AI đọc đoạn này nhưng chưa xác định được đoạn ủng hộ hay bác bỏ mệnh đề."


def examine(claim, item, first, second, others=()):
    """(nhận định, mã điều kiện, lý do) cho một nguồn. first là PhoBERT, second là người đọc chính, theo thứ tự SUPPORTED, REFUTED, NEI.

    Thiếu second thì không kết luận: ngưỡng được chọn cho hai người đọc, một mình PhoBERT ủng hộ cả câu sai (H-32). others là đoạn của các nguồn khác cho cùng mệnh đề.
    """
    if not first or not second:
        return "NEI", "", UNREAD
    passage = item["passage"]
    lost = khop.missing_names(claim, passage)
    if (second[1] >= STRONG and item["similarity"] >= SUPPORT_EVENT and not khop.question(passage) and lost <= MISSING_NAMES
            and khop.still_ahead(claim, passage, _day(item))):
        return "REFUTED", "", "Bài đăng sau mốc trong mệnh đề mà vẫn hẹn mở công trình vào năm muộn hơn."
    # Số thứ tự của kỳ đại hội xác định đúng sự kiện nên không cần thêm điều kiện sát đề.
    if second[1] >= STRONG and not khop.question(passage) and lost <= MISSING_NAMES and khop.edition_ahead(claim, passage, _day(item)):
        return "REFUTED", "", "Bài đăng sau mốc trong mệnh đề mà vẫn hẹn kỳ này vào mốc muộn hơn."

    def stop(rules):
        return next(((code, why) for code, why, hit in rules if hit(claim, passage, item)), None)

    if found := stop(EITHER):
        return "NEI", *found
    if second[0] >= STRONG:
        if first[1] >= VETO:
            return "NEI", "", "Hai mô hình đọc trái ngược nhau."
        found = stop(SUPPORT)
        return ("NEI", *found) if found else ("SUPPORTED", "", "Đoạn nêu trực tiếp nội dung của mệnh đề.")
    hard = khop.contradicts(claim, passage)
    if second[1] >= STRONG:
        if first[0] >= VETO and not hard:
            return "NEI", "", "Hai mô hình đọc trái ngược nhau."
        found = stop(REFUTE)
        if not found and khop.told_elsewhere(claim, passage, others):
            found = "AI", "Nguồn khác nêu đúng con số của mệnh đề."
        if found:
            return "NEI", *found
        reason = "Đoạn nêu điều trái với mệnh đề."
        if (event := khop.other_city(claim, passage)) and kho_bao.store().relevance(event, passage) >= SUPPORT_EVENT:
            return "REFUTED", "", reason
        if (rest := khop.without_amount(claim, passage)) and kho_bao.store().relevance(rest, passage) >= SAME_EVENT:
            return "REFUTED", "", reason
        if lost <= MISSING_NAMES and item["similarity"] >= (SUPPORT_EVENT if hard else SAME_EVENT):
            return "REFUTED", "", reason
        # "Vịnh Hạ Long thuộc Nghệ An": tên sai không thể có trong đoạn nói đúng, nên khi cả hai mô hình đều chắc thì không đòi đủ tên (H-35).
        if khop.one_answer(claim) and first[1] >= SURE and second[1] >= SURE and lost <= SURE_NAMES and item["similarity"] >= SURE_EVENT:
            return "REFUTED", "", reason
        if _same_story(claim, passage):
            return "REFUTED", "", reason
        return "NEI", "HC03?" if lost > MISSING_NAMES else "HC07?", NOT_SAME
    return "NEI", *(stop(STATUS) or ("", UNCLEAR))


def off_topic(claim, item):
    """Đoạn nói về mốc, giải, đội hay phạm vi khác, nên không làm chứng cho con số của mệnh đề."""
    return any(hit(claim, item["passage"], item) for _, _, hit in EITHER + SUPPORT)


def judge(claim, item, first, second, others=()):
    """Nhận định cho một nguồn, không kèm lý do."""
    return examine(claim, item, first, second, others)[0]


def by_number(claim, item, verdict, ask):
    """H-32. Câu nêu "hơn 5", "chưa đến 2.000", "từ 5 đến 10": AI chỉ nhận ra sự việc, phép toán so con số.

    Thay cụm đó bằng con số cùng đơn vị trong đoạn rồi hỏi lại. ask(câu) trả (first, second, nhãn). Câu đã thay được ủng hộ
    nghĩa là đoạn nói về đúng việc này, khi ấy kết quả so số quyết định. Trả (nhãn, None hoặc phần diễn giải).
    """
    found = khop.bounds(claim)
    if not found:
        return verdict, None
    passage = item["passage"]
    # Đoạn viết đúng cụm đó thì không có gì để so thêm.
    said = {(b.relation, b.low, b.high, b.unit) for b in khop.bounds(passage)}
    found = [b for b in found if (b.relation, b.low, b.high, b.unit) not in said]
    if not found:
        return verdict, None
    if len(found) == 1:
        bound, seen, against = found[0], [], False
        for text, said, answer in khop.readings(bound, claim, passage)[:4]:
            first, second, label = ask(text)
            against |= label == "REFUTED" and bool(khop.missing_names(text, passage) or khop.conflict(text, passage))
            if label == "SUPPORTED":
                seen.append(dict(text=text, said=said, phrase=bound.phrase, holds=answer, first=first, second=second))
        if seen:
            answers = {s["holds"] for s in seen}
            # Bác bỏ bằng con số cần cả hai mô hình nhận ra cùng sự việc: "2 học sinh đạt điểm cao nhất" chỉ là một
            # phần của "học sinh đoạt giải" nên không trái với "ít nhất 40 học sinh đoạt giải".
            if len(answers) > 1 or None in answers or False in answers and max(seen[0]["first"]) != seen[0]["first"][0]:
                return "NEI", None
            if False in answers and khop.early_toll(claim, passage):
                return "NEI", None
            return ("SUPPORTED" if answers.pop() else "REFUTED"), seen[0]
        # Đã thay đúng số của đoạn mà AI vẫn bác bỏ thì chỗ trái nằm ngoài con số.
        if against and verdict == "REFUTED" and not khop.satisfied(bound, passage):
            return verdict, None
    # Còn lại AI bác bỏ có thể chỉ vì số viết khác.
    return "NEI" if verdict == "REFUTED" else verdict, None


def by_date(claim, item, ask):
    """H-37. Việc chỉ xảy ra một lần mà đoạn ghi ngày khác. Thay ngày của đoạn vào câu rồi hỏi lại hai mô hình.

    Câu đã thay được ủng hộ nghĩa là đoạn nói đúng việc này, khi ấy hai ngày khác nhau là trái nhau. Trả None hoặc phần diễn giải.
    """
    found = khop.redated(claim, item["passage"], _day(item))
    if not found:
        return None
    text, said = found
    first, second, label = ask(text)
    return dict(text=text, said=said, first=first, second=second) if label == "SUPPORTED" else None


def by_figure(claim, item, ask):
    """H-37. Hai bên nêu hai tỷ lệ khác nhau cho cùng chỉ tiêu, kỳ, năm và gốc so sánh. Thay con số của đoạn vào câu rồi hỏi lại hai mô hình.

    Cách làm giống by_date: AI nhận ra đúng sự việc, phép so con số cho ra kết quả. Trả None hoặc phần diễn giải.
    """
    found = khop.refigured(claim, item["passage"])
    if not found:
        return None
    text, said, phrase = found
    first, second, label = ask(text)
    return dict(text=text, said=said, phrase=phrase, holds=False, first=first, second=second) if label == "SUPPORTED" else None


RETRACTS = re.compile(r"(?<!\w)(?:không|chưa|chẳng|bác bỏ|phủ nhận|đính chính|cải chính|tin giả|tin đồn|sai sự thật|bịa đặt|nhầm)(?!\w)", re.I)


def closer(claim, item, relevance):
    """H-37. Đoạn đọc lại: tựa bài và câu sát mệnh đề nhất, bỏ câu kề bên. None khi không có gì mới để đọc.

    Chỉ dùng khi đoạn sát mệnh đề mà AI chưa đọc ra. Câu trích giữa bài thường gọi "đội bóng này", tựa bài cho biết là đội nào.
    """
    title, passage = (item.get("title") or "").strip(), item["passage"]
    if item["similarity"] < SAME_EVENT or len(title.split()) < 4 or title.startswith("Bài báo ·") or khop.plain_place(title) in khop.plain_place(passage):
        return None
    sentences = re.split(r"(?<=[.!?…])\s+", passage)
    best = max(sentences, key=lambda s: relevance(claim, s))
    # Câu kề có lời phủ định hoặc đính chính thì bỏ nó là làm mất nghĩa của đoạn.
    if any(RETRACTS.search(s) for s in sentences if s is not best):
        return None
    return title.rstrip(". ") + ("" if title[-1] in "!?…" else ".") + " " + best


def _from(item, default=None):
    """Nhóm nguồn gốc của đoạn. Bài chép lại hoặc cùng cơ quan chủ quản có cùng mã nhóm (S04 §21–24)."""
    return item.get("group") or item.get("host", default)


def disputed(items):
    """Chỉ một nhóm nguồn ủng hộ, còn bài đăng sau nó về cùng sự việc nghiêng về bác bỏ dù chưa đủ chắc.

    Đoạn đã có chốt chỉ rõ là không trái với mệnh đề (_ruled) thì không còn là tín hiệu ngược.
    """
    yes = [i for i in items if i["verdict"] == "SUPPORTED"]
    return len({_from(i, n) for n, i in enumerate(yes)}) == 1 and any(
        i["verdict"] == "NEI" and not i.get("_ruled") and i["probabilities"] and i["similarity"] >= SAME_EVENT and i["calibrated"] and i["calibrated"][1] >= LEAN
        and (i.get("date") or "") > (yes[0].get("date") or "9999") for i in items)


def doubted(items):
    """Chỉ một nhóm nguồn bác bỏ, còn nguồn khác nói về cùng sự việc lại nghiêng về ủng hộ dù chưa đủ chắc (H-35).

    Dùng cho câu kể nhiều việc mà không tách được: không rõ đoạn trái với việc nào. Với câu đơn, luật này làm mất nhiều kết luận đúng.
    """
    no = {_from(i) for i in items if i["verdict"] == "REFUTED"}
    return len(no) == 1 and any(i["verdict"] == "NEI" and _from(i) not in no and i["probabilities"] and i["similarity"] >= SAME_EVENT
                                and i["calibrated"] and i["calibrated"][0] >= LEAN for i in items)


def weigh(items):
    """Ghép các đoạn. Trong một bài, đoạn sát câu nhất nói thay bài đó, nhưng thân bài đứng trước tựa bài (H-37). Hai bài trái nhau vẫn là trái chiều dù cùng một báo. Còn hai chiều thì là trái chiều, không đếm bên nào đông hơn.

    Số bài hay số tên miền không phải số xác nhận độc lập (S04-IND-01, S06 §26).
    """
    best = {}
    for i in sorted((i for i in items if i["probabilities"] and i["verdict"] != "NEI"), key=lambda i: (khop.headline(i), -i["similarity"])):
        best.setdefault(i.get("url") or i["host"], i["verdict"])
    return combine(best.values())


def combine(labels):
    """Một chiều thì nhận chiều đó. Các báo trái nhau thì không kết luận."""
    found = set(labels) - {"NEI"}
    return found.pop() if len(found) == 1 else "CONFLICT" if found else "NEI"
