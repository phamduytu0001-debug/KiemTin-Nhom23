"""H-37. Loại bằng chứng, nhãn AI và vai trò trong kết luận là ba điều khác nhau. Các ca dùng điểm AI cố định, không nạp mô hình."""
import ast
import inspect
from collections import Counter

import pytest

from backend.app import khop_tin as khop, ket_luan_tin as rule, kiem_tin as demo, tham_dinh
from backend.app.bao_truc_tuyen import visible
from tests.test_can_cu import FIRST, run

YES, NO, MAYBE = [.98, .01, .01], [.01, .98, .01], [.6, .1, .3]
read = lambda claim, passage, p, day="2026-07-20", title="": rule.examine(claim, dict(passage=passage, similarity=.95, date=day, title=title), p, p)


def test_condition_not_mentioned_is_not_a_pass():
    item = dict(passage="Đội tuyển Hà Lan vô địch giải bóng chuyền nữ thế giới.", title="Tin thể thao", date="2026-07-20", host="tuoitre.vn", url="https://tuoitre.vn/1", kind="NEWS")
    checks = tham_dinh.appraise("Hà Lan vô địch giải bóng chuyền nữ thế giới.", item, "SUPPORTED")["checks"]
    assert checks["HC05"] == checks["HC06"] == "N/A" and checks["HC03"] == checks["HC07"] == "PASS"
    vague = tham_dinh.appraise("Hà Lan vô địch giải bóng chuyền nữ thế giới.", item | dict(passage="Hà Lan đón nhiều du khách trong mùa hè."), "NEI")
    assert vague["checks"]["HC07"] == "UNKNOWN" and vague["tier"] == "C"


def test_wrong_label_does_not_downgrade_the_passage(monkeypatch):
    """Đoạn viết đúng điều trong câu mà AI đọc ra bác bỏ: lỗi ở nhãn, đoạn vẫn là bằng chứng loại B."""
    row, _ = run(monkeypatch, [dict(passage="Đội tuyển Việt Nam vô địch ASEAN Cup 2024.")], scores=tuple(NO))
    item = row["evidence"][0]
    assert row["label"] == "NEI" and item["quality"]["tier"] == "B" and item["part"] == "REFERENCE"
    assert item["models"][0]["label"] == "REFUTED" and row["gap"] == "MODEL"


def test_role_is_decided_after_the_conclusion(monkeypatch):
    row, _ = run(monkeypatch, [FIRST])
    assert row["evidence"][0]["part"] == "SUPPORTING" and row["evidence"][0]["relation"] == "SUPPORTED"
    row, _ = run(monkeypatch, [FIRST | dict(date="2018-01-01")])
    assert row["evidence"][0]["part"] == "EXCLUDED" and row["gap"] == "QUALITY"


def test_reread_may_clarify_but_not_reverse(monkeypatch):
    page = dict(passage="Đội bóng này đã vô địch ASEAN Cup 2024 vào tối qua.", title="Đội tuyển Việt Nam lên ngôi tại Bangkok")
    def scores(first, second):
        def predict(_, sentence, passage):
            return list(second if passage.startswith("Đội tuyển Việt Nam lên ngôi") else first)
        return predict
    rows = lambda: [dict(host="tuoitre.vn", url="https://tuoitre.vn/1", date="2025-01-05", origin="ONLINE", similarity=.95, kind="NEWS", _origin=None, **page)]
    claim = "Đội tuyển Việt Nam vô địch ASEAN Cup 2024."
    monkeypatch.setattr(demo.nli_demo, "info", lambda: dict(name="PhoBERT"))
    for first, second, label in ((MAYBE, YES, "SUPPORTED"), (MAYBE, NO, "NEI")):
        row, items = demo._row(claim, ""), rows()
        monkeypatch.setattr(demo, "examine", lambda c, i, a, b, o=(): ("SUPPORTED" if a[0] > .9 else "REFUTED" if a[1] > .9 else "NEI", "", rule.UNCLEAR))
        demo._judge_news(row, items, scores(first, second))
        assert row["label"] == label
        assert items[0]["models"][0]["probabilities"] == MAYBE  # dự đoán thô không bị thay


def test_date_of_a_one_time_event():
    claim = "Cầu Hải Lưu khánh thành ngày 5/3/2025."
    text, said = khop.redated(claim, "Cầu Hải Lưu được khánh thành ngày 19/8/2025.", "2025-08-20")
    assert text == "Cầu Hải Lưu khánh thành ngày 19/8/2025." and said == "ngày 19/8/2025"
    assert khop.redated(claim, "Cầu Hải Lưu dự kiến khánh thành ngày 19/8/2025.", "2025-01-02") is None      # mới là kế hoạch
    assert khop.redated(claim, "Cầu Hải Lưu được khánh thành ngày 5/3.", "2025-03-06") is None                # cùng mốc
    assert khop.redated("Động đất ở Kon Tum ngày 5/3/2025.", "Động đất ở Kon Tum ngày 9/4/2025.", "2025-04-10") is None  # xảy ra nhiều lần


@pytest.mark.parametrize("passage,label", [
    ("Hà Lan thắng thuyết phục Pháp 3-0 ở chung kết để trở thành nhà vô địch thế giới 2026.", "SUPPORTED"),
    ("Hà Lan là ứng cử viên số 1 cho chức vô địch thế giới 2026.", "NEI"),
    ("Hà Lan và Pháp giành vé vào chung kết giải vô địch thế giới 2026.", "NEI"),
])
def test_result_told_in_other_words_is_still_a_result(passage, label):
    assert read("Hà Lan vô địch thế giới 2026.", passage, YES)[0] == label


def test_missing_country_name_at_home():
    claim = "Việt Nam bỏ quy định đội mũ khi đi bộ."
    assert khop.at_home(claim, "Quốc hội bỏ quy định đội mũ khi đi bộ.") == "Bỏ quy định đội mũ khi đi bộ."
    assert khop.at_home(claim, "Lào bỏ quy định đội mũ khi đi bộ.") == khop.at_home(claim, "Tỉnh Bắc Ninh bỏ quy định đội mũ khi đi bộ.") == claim


def test_typo_is_only_suggested():
    news = [("a.vn", "Hà Lan vô địch giải bơi."), ("b.vn", "Đội Hà Lan vô địch lần đầu.")]
    assert khop.misspelt("Hà Lan vô định giải bơi", news) == "Hà Lan vô địch giải bơi"
    assert khop.misspelt("Hà Lan vô địch giải bơi", news) is None and khop.misspelt("Hà Lan vô định giải bơi", news[:1]) is None


def test_headline_and_body_that_disagree_do_not_count_as_two_sides(monkeypatch):
    claim = "Đội tuyển Việt Nam vô địch ASEAN Cup 2024."
    monkeypatch.setattr(demo.nli_demo, "info", lambda: dict(name="PhoBERT"))
    monkeypatch.setattr(demo, "examine", lambda c, i, a, b, o=(): ("SUPPORTED" if a[0] > .9 else "REFUTED", "", "Lý do."))
    page = lambda n, passage, title: dict(host=f"{n}.vn", url=f"https://{n}.vn/1", date="2025-01-05", origin="ONLINE", similarity=.95, kind="NEWS",
                                          _origin=None, passage=passage, title=title)
    title, body = "Đội tuyển Việt Nam vô địch ASEAN Cup 2024", "Tin đội tuyển Việt Nam vô địch ASEAN Cup 2024 là không đúng."
    predict = lambda _, sentence, passage: list(NO if "không đúng" in passage else YES)
    torn = [page("tuoitre", title, title), page("tuoitre", body, title)]
    row = demo._row(claim, "")
    demo._judge_news(row, torn, predict)
    assert row["label"] == "NEI" and {i["part"] for i in torn} == {"HELD"} and torn[0]["relation"] == "SUPPORTED"
    row, items = demo._row(claim, ""), [page("tuoitre", title, title), page("tuoitre", body, title), page("thanhnien", FIRST["passage"], "Tin thể thao")]
    demo._judge_news(row, items, predict)
    assert row["label"] == "SUPPORTED" and items[2]["part"] == "SUPPORTING"


def test_body_is_read_with_the_headline():
    from backend.app import bao_truc_tuyen as web
    claim, title = "Trường Hải Lưu xây xong thư viện mới năm 2025.", "Trường Hải Lưu xây xong thư viện mới"
    body = "Năm 2025, trường Hải Lưu đã xây xong thư viện mới cho học sinh."
    pages = [web.Page("https://tuoitre.vn/1", "tuoitre.vn", title, "2025-05-05", title + "\n" + body, "NEWS")]
    assert {i["passage"] for i in web._choose(claim, pages, .5)[0]} == {title, body}


def test_same_title_in_other_words():
    assert khop.same_words("Lan là quán quân cuộc thi vẽ.", "Lan giành ngôi vô địch cuộc thi vẽ.") == "Lan là vô địch cuộc thi vẽ."


def test_yearly_events_and_dates_written_in_words():
    """Codex rà mã H-37: hội mở mỗi năm một lần, ngày viết bằng chữ."""
    claim = "Lễ hội hoa Hải Lưu khai mạc ngày 5/12/2024."
    assert khop.redated(claim, "Lễ hội hoa Hải Lưu khai mạc ngày 10/12/2022.", "2022-12-11") is None
    # Việc lặp lại được thì khác ngày trong cùng một năm cũng chưa phải là trái nhau (Codex, lượt kiểm f3f7795).
    for act in ("khai mạc", "mở cửa trở lại", "đi vào hoạt động", "sáp nhập"):
        assert khop.redated(f"Thư viện Hải Lưu {act} ngày 5/4/2026.", f"Thư viện Hải Lưu {act} ngày 9/8/2026.", "2026-10-28") is None
    # Việc vốn một lần nhưng câu nói về lần khác hoặc một phần (Codex, lượt kiểm b5dca1a).
    for act in ("thông xe trở lại sau sạt lở", "thông xe tạm"):
        assert khop.redated(f"Cầu Hải Lưu {act} ngày 5/4/2026.", f"Cầu Hải Lưu {act} ngày 9/8/2026.", "2026-10-28") is None
    assert khop.redated("Cầu Hải Lưu khánh thành ngày 5/4/2026.", "Cầu Hải Lưu khánh thành ngày 9/8/2026.", "2026-10-28")
    for act in ("khánh thành lần đầu", "vận hành thương mại", "được kỳ họp lần thứ 47 ghi danh"):
        assert khop.redated(f"Cầu Hải Lưu {act} ngày 5/4/2026.", f"Cầu Hải Lưu {act} ngày 9/8/2026.", "2026-10-28")
    # Công trình nhiều giai đoạn: chỉ so khi hai bên nói cùng một giai đoạn.
    second = "Cầu Hải Lưu khánh thành giai đoạn 2 ngày 5/4/2026."
    assert khop.redated(second, "Sáng 9/8, Hải Lưu khánh thành cầu Hải Lưu giai đoạn 2, chào mừng Quốc khánh 2/9.", "2026-08-09")
    assert khop.redated(second, "Cầu Hải Lưu khánh thành giai đoạn 1 ngày 9/8/2026.", "2026-10-28") is None
    assert khop.redated("Hải Lưu thành lập hội ngày 5/4/2026.", "Hải Lưu kỷ niệm ngày thành lập hội ngày 9/8/2026.", "2026-10-28") is None
    assert khop.redated("UNESCO ghi danh hội Hải Lưu ngày 5/4/2026.", "Ngày 9/1/2026, hồ sơ hội Hải Lưu được UNESCO xem xét ghi danh.", "2026-10-28") is None
    assert khop.other_day("Trận đấu diễn ra ngày 5 tháng 3.", "Trận đấu diễn ra ngày 19 tháng 3.")
    assert not khop.other_day("Trận đấu diễn ra ngày 5 tháng 3.", "Trận đấu diễn ra tối 5/3.")


def test_reread_keeps_a_correction_next_to_the_sentence():
    page = dict(title="Tin học đường tuần này có gì mới", similarity=.95,
                passage="Có tin trường Hải Lưu cho học sinh nghỉ một tuần. Nhà trường khẳng định tin này không đúng.")
    close = lambda claim, s: len(set(claim.split()) & set(s.split()))
    assert rule.closer("Trường Hải Lưu cho học sinh nghỉ một tuần.", page, close) is None


def test_same_quantity_is_not_same_value():
    check = lambda passage: tham_dinh.appraise("Xã Hải Lưu có 120 giáo viên.", dict(passage=passage, title="Tin", date="2026-01-05", host="tuoitre.vn",
                                               url="https://tuoitre.vn/1", kind="NEWS"), "REFUTED")["checks"]["HC06"]
    assert check("Xã Hải Lưu có 90 giáo viên.") == "PASS" and check("Xã Hải Lưu không có giáo viên nào.") == "PART"


def test_taking_part_is_not_hosting():
    claim = "Trường Hải Lưu đăng cai giải cờ vua học sinh năm 2026."
    assert khop.act_missing(claim, "Trường Hải Lưu cử ba học sinh dự giải cờ vua học sinh năm 2026 do Sở Giáo dục tổ chức.")
    assert not khop.act_missing(claim, "Trường Hải Lưu là đơn vị đăng cai giải cờ vua học sinh năm 2026.")
    assert not khop.act_missing(claim, "Giải cờ vua học sinh năm 2026 diễn ra tại Trường Hải Lưu.")
    assert not khop.act_missing(claim, "Trường Hải Lưu đứng ra tổ chức giải cờ vua học sinh năm 2026.")


def test_a_date_is_not_a_quantity():
    """24 câu tin thật có Tavily: phần lớn câu bỏ ngỏ là do luật của hệ thống đọc ngày, năm như con số đếm."""
    claim = "Bảo tàng Hải Lưu mở cửa ngày 4 tháng 12 năm 2024."
    assert not khop.unmatched(claim, "Bảo tàng Hải Lưu mở cửa ngày 4/12/2024.")
    assert read(claim, "Ngày 4/12/2024, bảo tàng Hải Lưu mở cửa, theo Công ước 2003.", YES)[0] == "SUPPORTED"
    assert not khop.other_day(claim, "Bảo tàng khởi công tháng 1/2021 và mở cửa ngày 4/12/2024.")
    assert khop.other_day(claim, "Bảo tàng Hải Lưu mở cửa ngày 7/12/2024.") and khop.other_day(claim, "Bảo tàng Hải Lưu mở cửa ngày 4/12/2023.")
    assert khop.other_day("Hội Hải Lưu họp năm 2022.", "Hội Hải Lưu họp năm 2003.") and not khop.other_day("Hội Hải Lưu họp năm 2022.", "Hội Hải Lưu họp theo Luật Di sản 2003.")


def test_day_must_be_told_by_the_passage():
    claim = "Bảo tàng Hải Lưu mở cửa ngày 4 tháng 12 năm 2024."
    assert read(claim, "Bảo tàng Hải Lưu đã mở cửa tháng 12/2024.", YES, "2024-12-05")[0] == "NEI"
    assert read(claim, "Bảo tàng Hải Lưu mở cửa sáng nay.", YES, "2024-12-04")[0] == "SUPPORTED"
    assert read(claim, "Bảo tàng Hải Lưu mở cửa sáng nay.", YES, "2024-12-05")[0] == "NEI"
    month = "Bảo tàng Hải Lưu mở cửa tháng 2/2023."
    assert read(month, "Bảo tàng Hải Lưu đã mở cửa.", YES, "2023-03-30")[0] == "NEI"
    assert read(month, "Bảo tàng Hải Lưu đã mở cửa.", YES, "2023-02-20")[0] == "SUPPORTED" == read(month, "Bảo tàng Hải Lưu mở cửa ngày 5/2.", YES, "2023-03-30")[0]
    # Bỏ riêng tháng, năm thì AI phải đọc "mở cửa ngày 4."
    assert khop.timeless(claim, "Bảo tàng Hải Lưu mở cửa.", "2024-12-04") == claim
    assert khop.timeless(claim, "Bảo tàng Hải Lưu mở cửa sáng nay.", "2024-12-04") == "Bảo tàng Hải Lưu mở cửa."


def test_same_word_with_two_tone_placements():
    assert not khop.lookalike("Hoá Thuỷ thắng Lan Anh.", "Hóa Thủy thắng Lan Anh.") and khop.normalize("NFC", "Quý hoán HOÀ") == "Quý hoán HÒA"
    assert khop.normalize("NFC", "V.League") == "V-League"


def test_medals_and_ranks_are_their_own_measures():
    claim = "Đoàn Hải Lưu giành 3 huy chương vàng tại hội thi năm 2025."
    assert khop.unmatched(claim, "Đoàn Hải Lưu giành 3 huy chương bạc tại hội thi năm 2025.")
    assert not khop.unmatched(claim, "Đoàn Hải Lưu giành 3 HCV tại hội thi năm 2025.")
    rank = "Đoàn Hải Lưu đứng thứ 5 tại hội thi Nam Sơn năm 2025."
    assert khop.unmatched(rank, "Có 5 đoàn dự hội thi Nam Sơn năm 2025.") and not khop.unmatched(rank, "Hải Lưu xếp hạng 5 hội thi Nam Sơn năm 2025.")
    assert khop.contradicts(rank, "Hải Lưu xếp thứ 2 hội thi Nam Sơn năm 2025.")
    for other in ("Hải Lưu xếp thứ 2 hội thi Nam Sơn năm 2024.", "Bình Khê xếp thứ 2 hội thi Nam Sơn năm 2025, trên Hải Lưu.", "Hải Lưu xếp thứ 2 châu Á ở hội thi Nam Sơn năm 2025."):
        assert not khop.contradicts(rank, other)


def test_a_witness_must_speak_about_the_same_event(monkeypatch):
    """"3 huy chương vàng" của năm trước không bênh được câu nói 3 huy chương vàng năm nay."""
    claim = "Đội tuyển Việt Nam giành 3 huy chương vàng ở Olympic Hóa học quốc tế năm 2025."
    base = dict(similarity=.95, title="Tin giáo dục", kind="NEWS", origin="ONLINE", _origin=None)
    monkeypatch.setattr(demo.nli_demo, "info", lambda: dict(name="PhoBERT"))
    against = base | dict(passage="Đội tuyển Việt Nam giành 4 huy chương vàng tại Olympic Hóa học quốc tế năm 2025.", host="tuoitre.vn", url="https://tuoitre.vn/1", date="2025-07-14")
    last_year = base | dict(passage="Đội tuyển Việt Nam giành 3 huy chương vàng ở Olympic Hóa học quốc tế năm 2024.", host="vov.vn", url="https://vov.vn/2", date="2024-07-30")
    same_year = last_year | dict(passage="Đội tuyển Việt Nam giành 3 huy chương vàng ở Olympic Hóa học quốc tế năm 2025.", date="2025-07-14")
    predict = lambda module, text, passage: NO if "4 huy" in passage else YES
    for other, label in ((last_year, "REFUTED"), (same_year, "NEI")):
        items = [dict(against), dict(other)]
        demo._judge_news(demo._row(claim, ""), items, predict)
        assert items[0]["verdict"] == label


def test_other_subject_of_the_same_kind_of_contest():
    assert khop.other_pageant("Lan giành huy chương Olympic Vật lí quốc tế.", "Lan giành huy chương Olympic Toán quốc tế.")
    assert not khop.other_pageant("Lan giành huy chương Olympic Vật lí quốc tế.", "Lan giành huy chương Olympic Vật lý quốc tế.")


def test_host_city_that_differs():
    claim = "Olympic Tin học quốc tế năm 2025 được tổ chức tại thành phố La Paz của Bolivia."
    assert khop.other_city(claim, "Olympic Tin học quốc tế năm 2025 diễn ra từ ngày 27/7 tại thủ đô Sucre, Bolivia.")
    for passage in ("Olympic Tin học quốc tế năm 2024 diễn ra tại thủ đô Sucre, Bolivia.", "Olympic Tin học quốc tế năm 2025 diễn ra tại thủ đô Sucre, bế mạc ở La Paz, Bolivia.",
                    "Hội thảo năm 2025 diễn ra tại thủ đô Sucre, Bolivia."):
        assert not khop.other_city(claim, passage)


def test_rate_of_another_term():
    claim = "GDP chín tháng năm 2026 tăng 9,95% so với cùng kỳ."
    assert khop.other_figure(claim, "GDP quý III/2026 tăng 9,95%; GDP chín tháng tăng 9,01% so với cùng kỳ.", "SUPPORT")
    assert not khop.other_figure("GDP quý 3 năm 2026 tăng 9,95%.", "GDP quý III/2026 tăng 9,95%; GDP chín tháng tăng 9,01%.", "SUPPORT")
    assert not khop.other_figure(claim, "Trong 9 tháng, GDP tăng 9,95%.", "SUPPORT")


def test_not_yet_and_hours_are_weak_contradictions():
    assert read("Đội Hải Lưu vô địch giải mùa 2024-2025.", "Đội Hải Lưu chưa thể vô địch giải mùa 2024/25.", NO, "2025-04-26")[0] == "NEI"
    assert not khop.not_by_then("Nhà máy Hải Lưu hoạt động năm 2024.", "Nhà máy Hải Lưu chưa hoạt động.", "2025-04-26")
    late = "Bão Hải Lưu tan vào tối 25/8/2026."
    assert khop.near_hour(late, "Bão Hải Lưu tan vào chiều nay (25/8).") and not khop.near_hour(late, "Bão Hải Lưu tan vào sáng 25/8.")


def test_numbered_edition_planned_later():
    claim = "SEA Games 34 đã khai mạc tại Malaysia vào tháng 9/2026."
    assert read(claim, "SEA Games 34 sẽ diễn ra vào tháng 9/2027 tại Malaysia.", NO, "2026-10-30")[0] == "REFUTED"
    for passage, day in (("SEA Games 34 sẽ diễn ra vào tháng 9/2027 tại Malaysia.", "2026-05-30"), ("SEA Games 35 sẽ diễn ra vào tháng 9/2029, sau kỳ ở Malaysia.", "2026-10-30")):
        assert not khop.edition_ahead(claim, passage, day)


def test_count_of_something_else_is_not_a_contradiction():
    claim = "Từ ngày 1/7/2025, cấp huyện chấm dứt hoạt động, cả nước có 34 tỉnh."
    assert khop.other_count(claim, "Cả nước có 696 huyện, sẽ chấm dứt hoạt động từ ngày 1/7/2025.") and not khop.other_count(claim, "Cả nước có 63 tỉnh.")
    assert khop.uncounted("Quốc hội bổ nhiệm ba Phó Thủ tướng.", "Quốc hội bổ nhiệm 6 Phó Thủ tướng.") and not khop.uncounted("Quốc hội bổ nhiệm sáu Phó Thủ tướng.", "Quốc hội bổ nhiệm 6 Phó Thủ tướng.")


def test_a_wrong_amount_does_not_make_the_passage_less_relevant():
    """24 câu mới của nhóm: nhiều báo ghi 7,09% mà câu nói 8,09% vẫn bị coi là chưa rõ cùng sự việc."""
    claim = "GDP của Việt Nam năm 2024 tăng 8,09% so với năm trước."
    item = lambda p: dict(passage=p, similarity=.7, date="2025-01-06", title="")
    assert rule.examine(claim, item("Theo Tổng cục Thống kê, GDP năm 2024 tăng 7,09% so với năm trước."), NO, NO)[0] == "REFUTED"
    for other in ("GDP năm 2023 tăng 5,05% so với năm trước.", "GDP năm 2024 tăng 7,09%, trong đó dịch vụ tăng 7,38%."):
        assert khop.without_amount(claim, other) == ""


def test_contest_only_listed_is_not_the_contest():
    claim = "Lan đăng quang Miss Universe 2021."
    assert khop.other_pageant(claim, "Miss Grand là sân chơi được quan tâm cùng với Miss Universe, Miss World. Lan là người đầu tiên đăng quang.")
    assert not khop.other_pageant(claim, "Lan đăng quang Miss Universe 2021, sau khi dự Miss World.")
    assert visible("Hoa \u200bhậu") == "Hoa hậu"


def test_list_of_names_before_la_is_one_idea():
    whole = "UNESCO ghi danh quần thể Hải Lưu - Nam Sơn, Bình Khê là di sản thế giới năm 2025."
    assert demo.ideas(whole) == [whole]
    assert len(demo.ideas("Hải Lưu công nhận kết quả, Bình Khê là nước chủ nhà.")) == 2
    assert len(demo.ideas("UNESCO công nhận Nam Sơn là di sản thế giới, Hà Nội là thủ đô của Việt Nam.")) == 2


def test_statistics_office_is_the_origin_of_national_figures():
    """Cục Thống kê tính và công bố GDP của Việt Nam. Số của nước khác hay của một tỉnh thì trang này chỉ thuật lại."""
    for claim, tier in (("GDP của Việt Nam năm 2024 tăng 7,09%.", "A"), ("GDP của Singapore năm 2024 tăng 7,09%.", "B")):
        item = dict(passage=claim, title="Thông cáo báo chí", date="2025-01-06", host="www.nso.gov.vn", url="https://www.nso.gov.vn/1", kind="NEWS")
        assert tham_dinh.appraise(claim, item, "SUPPORTED")["tier"] == tier
    press = dict(passage="GDP của Việt Nam năm 2024 tăng 7,09%.", title="Tin kinh tế", date="2025-01-06", host="tuoitre.vn", url="https://tuoitre.vn/1", kind="NEWS")
    assert tham_dinh.appraise(press["passage"], press, "SUPPORTED")["tier"] == "B"


@pytest.mark.parametrize("module", (khop, rule, demo))
def test_no_name_is_defined_twice(module):
    """Hằng đặt trùng tên thì cái sau đè cái trước mà không báo lỗi, luật cũ hoặc luật mới sẽ âm thầm sai."""
    names = Counter()
    for node in ast.parse(inspect.getsource(module)).body:
        names.update([node.name] if isinstance(node, (ast.FunctionDef, ast.ClassDef)) else [t.id for t in node.targets if isinstance(t, ast.Name)] if isinstance(node, ast.Assign) else [])
    assert [n for n, k in names.items() if k > 1] == []


def test_a_figure_is_only_compared_with_its_own_kind():
    """Biên bản Codex lần hai và 30 biến thể tự soạn: số của kỳ khác, gốc so sánh khác, chỉ tiêu khác không bác bỏ được."""
    month = "Khách quốc tế đến Quảng Hải tháng 7 năm 2025 tăng 35,7% so với cùng kỳ năm trước."
    for passage in ("Khách quốc tế đến Quảng Hải tháng 7 năm 2025 tăng 6,8% so với tháng trước.",
                    "Tính chung bảy tháng năm 2025, khách quốc tế đến Quảng Hải tăng 22,5% so với cùng kỳ năm trước.",
                    "Khách nội địa đến Quảng Hải tháng 7 năm 2025 tăng 12,1% so với cùng kỳ năm trước."):
        assert khop.other_figure(month, passage), passage
        assert read(month, passage, NO, "2025-08-06")[0] == "NEI", passage
    assert not khop.other_figure(month, "Tháng 7 năm 2025, khách quốc tế tăng 6,8% so với tháng trước và tăng 25,7% so với cùng kỳ năm trước.")
    assert read(month, "Khách quốc tế đến Quảng Hải tháng 7 năm 2025 tăng 25,7% so với cùng kỳ năm trước.", NO, "2025-08-06")[0] == "REFUTED"
    # Trùng con số nhưng là của chỉ tiêu khác thì không ủng hộ, còn chiều bác bỏ thì vẫn được xét.
    two = "Bình quân mười tháng năm 2025, CPI tăng 3,27% so với cùng kỳ năm trước; lạm phát cơ bản tăng 3,2%."
    claim = "CPI bình quân mười tháng năm 2025 tăng 3,2% so với cùng kỳ năm trước."
    assert khop.other_figure(claim, two, "SUPPORT") and not khop.other_figure(claim, two, "REFUTE")
    # Không ghi gốc so sánh: số theo tháng xác nhận được khi trùng, không bác bỏ được khi lệch.
    assert khop.other_figure("CPI tháng 10 năm 2025 tăng 3,25%.", "CPI tháng 10 năm 2025 tăng 0,2% so với tháng trước.", "REFUTE")
    assert not khop.other_figure("CPI tháng 10 năm 2025 tăng 0,2%.", "CPI tháng 10 năm 2025 tăng 0,2% so với tháng trước.", "SUPPORT")
    assert khop.other_figure("GDP năm 2024 tăng 8,09%.", "GDP quý IV năm 2024 tăng 7,55% so với cùng kỳ năm trước.")
    assert not khop.other_figure("GDP năm 2024 tăng 8,09%.", "GDP năm 2024 ước tăng 7,09% so với năm trước.")


def test_figures_survives_dates_and_decimals():
    assert khop.figures("Ngày 30.4, giá tăng 2.10% lên 1.5 tỷ đồng, phiên 2/9 giảm 3%.")
    assert khop.figures("") == [] == khop.figures("Không có con số nào.")


def test_open_list_of_places_and_old_ranks():
    claim = "Tuần lễ Áo dài năm 2025 được tổ chức tại Cần Thơ."
    assert read(claim, "Tuần lễ Áo dài năm 2025 được tổ chức tại Hà Nội, Huế và các tỉnh, thành phố khác.", NO, "2025-03-01")[0] == "NEI"
    assert not khop.open_places(claim, "Tuần lễ Áo dài năm 2025 được tổ chức tại Hà Nội và Huế.")
    rank = "Việt Nam xếp thứ {} về chỉ số chính phủ số toàn cầu năm {}."
    now = "Năm 2024, Việt Nam xếp thứ 71/193 quốc gia về chỉ số chính phủ số toàn cầu, tăng 15 bậc so với năm 2022."
    assert khop.old_rank(rank.format(60, 2022), now) and not khop.old_rank(rank.format(60, 2024), now)
    assert khop.other_index(rank.format(60, 2024), "Năm 2024, Việt Nam xếp thứ 44 về chỉ số đổi mới sáng tạo toàn cầu.")
    assert khop.rank_agrees(rank.format(71, 2024), now) and not khop.rank_agrees(rank.format(60, 2024), now)


def test_event_day_is_picked_from_a_passage_with_two_days():
    """"Thông qua ngày… có hiệu lực từ ngày…": mốc phải là của đúng việc, năm trong tên luật không phải mốc."""
    claim = "Luật Dược liệu năm 2024 có hiệu lực từ ngày 1/3/2025."
    told = "Luật Dược liệu được Quốc hội thông qua ngày 21/11/2024 và có hiệu lực thi hành từ ngày 1/7/2025."
    assert khop.redated(claim, told, "2025-01-10") == ("Luật Dược liệu năm 2024 có hiệu lực từ ngày 1/7/2025.", "ngày 1/7/2025")
    for passage, day in (("Luật Dược liệu được Quốc hội thông qua ngày 21/11/2024.", "2025-01-10"),
                         ("Dự thảo Luật Dược liệu dự kiến có hiệu lực từ ngày 1/7/2025.", "2024-08-10")):
        assert khop.redated(claim, passage, day) is None, passage
    bridge = "Cầu Vĩnh Thạnh được khánh thành ngày 12/5/2025."
    assert khop.redated(bridge, "Cầu Vĩnh Thạnh khởi công ngày 3/2/2022 và khánh thành ngày 28/4/2025.", "2025-05-20")[1] == "ngày 28/4/2025"
    # Ngày khởi công, mốc áng chừng và lịch dự kiến không trái với ngày khánh thành.
    assert khop.redated(bridge, "Cầu Vĩnh Thạnh được khởi công ngày 3/2/2022.", "2025-05-20") is None
    assert khop.redated(bridge, "Cầu Vĩnh Thạnh khởi công từ tháng 12/2022, khánh thành cuối tháng 4/2025.", "2025-05-20") is None
    assert khop.redated(bridge, "Cầu Vĩnh Thạnh dự kiến khánh thành ngày 28/6/2025.", "2025-03-20") is None


def test_same_day_of_the_same_event_cannot_refute():
    claim = "Luật Dược liệu năm 2024 có hiệu lực từ ngày 1/7/2025."
    listed = "Từ ngày 1/7/2025, nhiều luật sẽ có hiệu lực, gồm Luật Hải cảng 2024, Luật Dược liệu 2024."
    assert khop.same_mark(claim, listed) and read(claim, listed, NO, "2025-06-28")[0] == "NEI"
    assert not khop.same_mark(claim, "Từ ngày 1/7/2025, Luật Hải cảng 2024 có hiệu lực.")
    assert not khop.same_mark("Luật Dược liệu năm 2024 có hiệu lực từ ngày 1/3/2025.", listed)


def test_figure_of_the_same_kind_is_swapped_in():
    claim = "GDP quý II năm 2025 tăng 6,2% so với cùng kỳ năm trước."
    assert khop.refigured(claim, "GDP quý II/2025 tăng 7,96% so với cùng kỳ năm trước, vượt dự báo 6,85%.")[1:] == ("7,96%", "6,2%")
    for passage in ("GDP sáu tháng năm 2025 tăng 7,52% so với cùng kỳ năm trước.", "GDP quý II năm 2025 tăng 2,1% so với quý trước.",
                    "CPI quý II năm 2025 tăng 3,2% so với cùng kỳ năm trước.", "GDP quý II năm 2025 tăng 6,25% so với cùng kỳ năm trước."):
        assert khop.refigured(claim, passage) is None, passage


def test_rounding_is_not_a_contradiction():
    said = "GDP quý II năm 2025 tăng 7,96% so với cùng kỳ năm trước."
    for number, same in (("8", True), ("7,9", True), ("8,0", True), ("7,6", False), ("6,96", False)):
        claim = f"GDP quý II năm 2025 tăng {number}% so với cùng kỳ năm trước."
        assert khop.only_rounded(claim, said) is same, number
        assert read(claim, said, NO, "2025-07-06")[0] == ("NEI" if same else "REFUTED"), number


def test_before_being_appointed_admits_the_appointment():
    claim = "Ông Lê Quang Bính được bổ nhiệm làm Thứ trưởng Bộ Thủy sản."
    passage = "Trước khi được bổ nhiệm Thứ trưởng Bộ Thủy sản, ông Lê Quang Bính trải qua các vị trí Chánh Văn phòng, Tổng Giám đốc."
    assert khop.same_seat(claim, passage) and not khop.same_seat(claim.replace("Thứ trưởng", "Bộ trưởng"), passage)


def test_whole_year_figure_told_at_a_quarterly_briefing():
    claim = "CPI bình quân năm 2025 của Việt Nam tăng 3,31% so với năm trước."
    told = "Tại họp báo quý IV và năm 2025, cơ quan Thống kê cho biết CPI bình quân cả năm đã tăng {} so với năm trước."
    assert read(claim, told.format("3,31%"), YES, "2026-01-05")[0] == "SUPPORTED"
    assert read(claim.replace("3,31%", "4,8%"), told.format("3,31%"), NO, "2026-01-05")[0] == "REFUTED"
    assert khop.other_basis(claim, "Tại họp báo năm 2025, cơ quan Thống kê cho biết CPI bình quân 10 tháng tăng 3,27%.")
    assert khop.other_basis(claim, "Dự báo CPI bình quân cả năm 2025 tăng 3,5%.")
