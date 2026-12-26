"""H-32. Quan hệ số, hai nguồn thống kê, chủ thể câu sau và các chốt chặn tìm ra trong đợt kiểm thử đối kháng."""
from decimal import Decimal

import pytest

from backend.app import ket_luan_tin as rule, khop_tin as khop, kiem_tin as demo, so_lieu_mo as wdi, so_sanh
from backend.app.hop_dong import AnalysisRequest, Snapshot
from backend.app.tach_y import ideas
from backend.app.van_ban import extract, read_text

SUP, REF, NEI = (.97, .02, .01), (.02, .97, .01), (.02, .03, .95)


def verdict(text):
    prop, why = wdi.parse(text)
    if not prop:
        return "NONE", why
    raw = wdi.local_data()[0][prop.code][prop.year]
    label, reason, *_ = prop.verify([wdi.Figure("World Bank", raw, True, "", {}), *wdi.official().get((prop.code, prop.year), ())])
    return label, reason


def claims(text):
    return extract(read_text(AnalysisRequest(input_type="text", content=text, request_id="t")), Snapshot()).claims


@pytest.mark.parametrize("phrase, label", [
    ("trên 97,5", "REFUTED"), ("dưới 97,5", "SUPPORTED"), ("không trên 97,5", "SUPPORTED"), ("không phải trên 97,5", "SUPPORTED"),
    ("ít nhất 97,5", "REFUTED"), ("chưa đến 97,5", "SUPPORTED"), ("vượt 97,5", "REFUTED"), ("tối đa 97,5", "SUPPORTED"),
    ("từ 95 đến 98", "SUPPORTED"), ("từ 98 đến 99", "REFUTED"), ("khoảng 97,5", "SUPPORTED"), ("khoảng 120", "REFUTED"),
    ("97,17", "SUPPORTED"), ("96,2", "SUPPORTED"), ("96,48", "SUPPORTED"), ("60", "REFUTED"),
    ("trên 97", "NEI"), ("dưới 97", "NEI"),  # World Bank 97,17 và Cục Thống kê 96,48 ở hai phía
])
def test_population_2019(phrase, label):
    assert verdict(f"Dân số của Việt Nam năm 2019 là {phrase} triệu người.")[0] == label


def test_opposite_bounds_never_agree():
    data = wdi.local_data()[0]
    for code, name, unit in ((wdi.POP, "Dân số", "triệu người"), (wdi.GROWTH, "Tăng trưởng GDP", "%"), (wdi.CPI, "Lạm phát", "%")):
        for year, raw in data[code].items():
            for share in ("0.8", "0.98", "1.02", "1.2"):
                level = wdi.display((raw * Decimal(share) / wdi.UNITS.get(code, {"%": 1})[unit]).quantize(Decimal(".01")))
                pair = {verdict(f"{name} Việt Nam năm {year} {w} {level}{' ' if unit != '%' else ''}{unit}.")[0] for w in ("trên", "dưới")}
                assert pair in ({"SUPPORTED", "REFUTED"}, {"NEI"}), (name, year, level, pair)


def test_every_published_figure_is_accepted():
    """Số chính thức của Cục Thống kê không bị bác bỏ chỉ vì khác World Bank."""
    names = {wdi.POP: "Dân số", wdi.POP_RATE: "Tốc độ tăng dân số", wdi.URBAN: "Tỷ lệ dân số thành thị", wdi.LIFE: "Tuổi thọ trung bình",
             wdi.CPI: "Lạm phát", wdi.GROWTH: "Tăng trưởng GDP", wdi.GDP: "GDP"}
    units = {wdi.POP: ("triệu người", 10**6), wdi.LIFE: ("tuổi", 1), wdi.GDP: ("tỷ USD", 10**9)}
    count = 0
    for (code, year), rows in wdi.official().items():
        for row in rows:
            unit, scale = units.get(code, ("%", 1))
            label, reason = verdict(f"{names[code]} Việt Nam năm {year} là {wdi.display(row.value / scale)} {unit}.")
            assert label == "SUPPORTED" and row.evidence["url"].startswith("https://www.nso.gov.vn/"), reason
            count += 1
    assert count == 39


def test_thousand_separator_and_named_source():
    assert verdict("Dân số Việt Nam năm 2019 là 97.174 nghìn người.")[0] == "SUPPORTED"
    assert verdict("Dân số Việt Nam năm 2019 trên 120.000 nghìn người.")[0] == "REFUTED"
    assert verdict("Dân số Việt Nam năm 2019 là 97.174 triệu người.")[0] == "NONE"
    assert verdict("Theo World Bank, GDP Việt Nam năm 2024 tăng 7,09%.")[0] == "REFUTED"
    assert verdict("Theo Tổng cục Thống kê, GDP Việt Nam năm 2024 tăng 7,09%.")[0] == "SUPPORTED"
    assert verdict("Năm 2019, Việt Nam có hơn 90 triệu dân.")[0] == "SUPPORTED"


def test_bounds_against_a_passage():
    item = dict(passage="Sáng 3/3, công an kiểm tra 11 cơ sở kinh doanh tại Bến Tre.", similarity=.9)

    def run(phrase, seen=SUP, first=SUP):
        claim = f"Công an kiểm tra {phrase} cơ sở kinh doanh tại Bến Tre."
        return rule.by_number(claim, item, "REFUTED", lambda s: (first, seen, rule.judge(s, item, first, seen)))[0]
    assert [run(p) for p in ("hơn 5", "không quá 20", "từ 10 đến 15", "ít nhất 11")] == ["SUPPORTED"] * 4
    assert [run(p) for p in ("hơn 50", "chưa đến 5", "từ 20 đến 30")] == ["REFUTED"] * 3
    assert run("hơn 5", NEI) == "NEI"                 # AI không nhận ra cùng sự việc thì phép so không được dùng
    assert run("hơn 50", SUP, (.2, .7, .1)) == "NEI"  # bác bỏ bằng số cần cả hai mô hình nhận ra sự việc
    assert rule.by_number("Công an kiểm tra 5 cơ sở.", item, "REFUTED", None) == ("REFUTED", None)


def test_relation_limits():
    d = Decimal
    assert so_sanh.meets("gt", d(5), d(11)) and so_sanh.meets("lt", d(5), d(11)) is False and so_sanh.meets("gt", d(11), d(11)) is None
    assert so_sanh.meets("gt", d(40), d(50), "gt") and so_sanh.meets("gt", d(60), d(50), "gt") is None
    assert so_sanh.meets("lt", d(40), d(50), "ge") is False


def test_subject_carried_or_left_open():
    two = claims("Ông Trần Văn Nam là Chủ tịch Tập đoàn Hòa Phát. Ông sẽ nghỉ hưu từ 1/5.")
    assert two[1].normalized_claim == "Ông Trần Văn Nam sẽ nghỉ hưu từ 1/5." and two[1].original_text == "Ông sẽ nghỉ hưu từ 1/5."
    # Danh từ chung nhắc lại không ghép tên nữa vì hay sai người hoặc hỏng câu, chỉ báo cần ngữ cảnh.
    assert "UNRESOLVED_REFERENCE" in claims("Lễ hội hoa phượng đỏ Hải Phòng nổi tiếng. Lễ hội sẽ trở lại sau ba năm.")[1].warnings
    for text in ("Ông Nam gặp ông Bình. Ông đã từ chức.", "Có 5 người chết. Nạn nhân đã được đưa đi.", "Bà sẽ nghỉ hưu."):
        assert claims(text)[-1].checkability_status == "CONTEXT_REQUIRED" and not claims(text)[-1].selected
    assert claims("Anh rời Liên minh châu Âu năm 2020.")[0].selected  # nước Anh


def test_plain_statements_and_layout():
    for text in ("Nga tấn công Ukraine.", "Messi vô địch World Cup.", "Trái đất quay quanh Mặt trời."):
        assert claims(text)[0].selected
    assert claims("Ước gì startup Weploy gọi vốn 5 triệu USD.")[0].checkability_status == "NON_CHECKABLE"
    assert [c.normalized_claim for c in claims("1. Dân số Việt Nam năm 2019\nlà 97 triệu người.\n- “Nga tấn công Ukraine.”")] == [
        "Dân số Việt Nam năm 2019 là 97 triệu người.", "Nga tấn công Ukraine."]
    assert len(claims("Việt Nam thắng bảng A. Dân số tăng 1%.")) == 2 and len(claims("Ông T. đã đến Hà Nội.")) == 1
    assert len(ideas("Đội A vô địch giải đấu, hoặc đội B vô địch giải đấu.")) == 1


def test_guards_on_news():
    assert khop.undated("Vụ rơi giếng sáng 30/3/2015 làm 13 người chết.", "Sáng 30/3, 13 người chết.", "", "2023-03-31")
    assert not khop.undated("Việt Nam vô địch AFF Cup 2024.", "Việt Nam vô địch AFF Cup.", "", "2025-01-06")
    assert khop.reversed_cause("Dịch COVID-19 bùng phát vì lễ hội pháo hoa tạm dừng.", "Lễ hội pháo hoa tạm dừng vì dịch COVID-19 bùng phát.")
    assert not khop.reversed_cause("Lễ hội pháo hoa tạm dừng vì dịch.", "Lễ hội pháo hoa tạm dừng vì dịch COVID-19 bùng phát.")
    assert khop.digits("hai mươi hai hang động, mười lăm người") == "22 hang động, 15 người"
    assert khop.unmatched("Phạt 5 triệu USD.", "Phạt 5 triệu đồng.") and khop.unmatched("Có 5 người chết.", "Năm 2023 có người chết.")
    assert rule.judge("Cứu 5 người.", dict(passage="Cứu 5 người.", similarity=.9), SUP, None) == "NEI"


def test_denied_sentence_and_extra_figures(monkeypatch):
    monkeypatch.setattr(demo.nli_demo, "predict", lambda *a, **k: REF)
    out = demo.check("Dân số Việt Nam năm 2019 là 60 triệu người. Đây là tin giả.", progress=lambda *a, **k: None)
    assert out["claims"][0]["label"] == "REFUTED" and out["claims"][0]["denied"] and out["content_score"] is None
    row = demo.check("Dân số Việt Nam năm 2019 là 60 triệu người, GDP Việt Nam năm 2022 tăng 8,54%.", progress=lambda *a, **k: None)["claims"][0]
    assert row["label"] == "REFUTED" and [p["label"] for p in row["parts"]] == ["REFUTED", "SUPPORTED"]
    row = demo.check("GDP Việt Nam năm 2024 tăng 7,09%.", progress=lambda *a, **k: None)["claims"][0]
    assert row["label"] == "SUPPORTED" and row["evidence"][0]["title"].startswith("Cục Thống kê") and row["figures"][0]["title"].startswith("World Bank")


@pytest.mark.parametrize("text", [
    "Đà Nẵng nắng to. Bà sẽ thăm Nhật Bản.", "Barcelona thua trận. Cảnh sát tìm Lê Văn Tư. Anh đã bỏ trốn.",
    "Bệnh nhân Bệnh viện Chợ Rẫy hồi phục. Bệnh nhân được xuất viện hôm 3/5.", "Bộ trưởng Trần Hồng Hà phát biểu. Bộ sẽ ban hành quy định.",
    "Ông Lê Minh gặp ông Trần Hải. Ông đã ký thỏa thuận.",
])
def test_unclear_subject_is_never_replaced(text):
    last = claims(text)[-1]
    assert last.normalized_claim == last.original_text and last.checkability_status == "CONTEXT_REQUIRED"


def test_company_name_is_carried_only_when_complete():
    assert claims("Tập đoàn Vingroup công bố lãi. Tập đoàn sẽ mở nhà máy mới.")[1].normalized_claim == "Tập đoàn Vingroup sẽ mở nhà máy mới."
    assert claims("Ngân hàng Nhà nước Việt Nam họp báo. Ngân hàng sẽ giảm lãi suất.")[1].checkability_status == "CONTEXT_REQUIRED"


def test_correction_sentence():
    a, b = claims("Lạm phát Việt Nam năm 2022 là 9%. Đây là tin đồn thất thiệt trên mạng.")
    assert "DENIED_IN_TEXT" in a.warnings and b.checkability_status == "NON_CHECKABLE"
    a, _ = claims("Lạm phát Việt Nam năm 2022 là 3,15%. Đây là sai lệch nhỏ so với dự toán.")
    assert "DENIED_IN_TEXT" not in a.warnings


def test_figures_joined_by_and():
    assert ideas("GDP Việt Nam năm 2021 tăng 2,58% và lạm phát năm 2020 là 3,23%.") == [
        "GDP Việt Nam năm 2021 tăng 2,58%.", "Lạm phát năm 2020 là 3,23% tại Việt Nam."]
    assert len(ideas("Năm 2020, dân số Việt Nam là 97 triệu người, GDP tăng 2,91% và lạm phát là 3,23%.")) == 3
    kept = "Dân số Việt Nam năm 2020 nằm giữa 95 và 98 triệu người."
    assert ideas(kept) == [kept]


@pytest.mark.parametrize("text", ["Kinh tế nước ta năm 2021 tăng 2,58%", "dân số vn năm 2020 là 97 triệu", "Tăng trưởng kinh tế Việt Nam năm 2022 đạt 8%."])
def test_common_wording_reaches_the_table(text):
    assert wdi.parse(text)[0]


def test_single_line_without_full_stop():
    assert claims("Argentina đánh bại đội tuyển Pháp")[0].selected
    assert len(claims("Dân số Việt Nam năm 2020 là 97,3 triệu người\ncpi Việt Nam năm 2021 tăng 1,84%")) == 2


def test_forecast_and_part_of_the_year():
    said = "Ngân hàng Thế giới dự báo kinh tế Việt Nam tăng 6,8% trong năm 2025."
    assert khop.other_basis("Kinh tế Việt Nam năm 2025 tăng hơn 7%.", said)
    assert not khop.other_basis("Ngân hàng Thế giới dự báo kinh tế Việt Nam tăng 6,8% năm 2025.", said)
    part = "Trong 9 tháng năm 2024, cả nước xuất khẩu 7 triệu tấn gạo."
    assert khop.other_basis("Năm 2024 cả nước xuất khẩu trên 8 triệu tấn gạo.", part)
    assert not khop.other_basis("Trong 9 tháng năm 2024, cả nước xuất khẩu 7 triệu tấn gạo.", part)
    assert not khop.other_basis("Năm 2024 cháu bé nặng 9 kg.", "Năm 2024, cháu bé 9 tháng tuổi nặng 9 kg.")


def test_title_next_to_the_name():
    passage = "Hai người được giao làm trợ lý của Thủ tướng Chính phủ Phạm Minh Chính."
    assert khop.named_so("Ông Phạm Minh Chính là Thủ tướng.", passage)
    assert not khop.named_so("Ông Phạm Minh Chính là Chủ tịch nước.", passage)


def test_part_of_year_in_any_sentence_with_the_unit():
    said = "Riêng tháng 7, sân bay đón 1,5 triệu lượt khách. Lũy kế 7 tháng đầu năm, tổng khách đạt gần 14 triệu lượt, tăng 20%."
    assert khop.other_basis("Khách quốc tế 2025 chưa đến 16 triệu lượt.", said)
    whole = "Cả năm 2024, Đà Nẵng đón 10,9 triệu lượt khách. Riêng tháng 12 đón 0,8 triệu lượt."
    assert not khop.other_basis("Năm 2024 Đà Nẵng đón 10,9 triệu lượt khách.", whole)


def test_title_before_a_list_of_names():
    said = "Dự lễ có các Phó Chủ tịch Quốc hội: Trần Thanh Mẫn, Nguyễn Khắc Định và Nguyễn Đức Hải."
    assert khop.named_so("Ông Nguyễn Đức Hải là Phó Chủ tịch Quốc hội.", said)
    assert not khop.named_so("Ông Nguyễn Đức Hải là Bộ trưởng Tài chính.", said)
    assert not khop.named_so("Ông Trần Văn Nam là Phó Chủ tịch Quốc hội.", said)


def test_proper_name_repeated_and_nouns_with_a_title():
    for text in ("Haaland gia nhập Manchester City. Haaland đã ghi 36 bàn mùa đầu.", "Pháp đấu với Argentina. Pháp đã thua trên chấm luân lưu.",
                 "Người dân yêu mến Huế. Huế đã trở thành thành phố trực thuộc trung ương."):
        assert claims(text)[1].selected, text
    assert "UNRESOLVED_REFERENCE" in claims("Startup Weploy gọi vốn. Startup đã mở rộng sang Úc.")[1].warnings
    assert claims("Bà Lan là bác sĩ. Bà con vùng lũ đã nhận 5 tấn gạo.")[1].normalized_claim == "Bà con vùng lũ đã nhận 5 tấn gạo."
    assert claims("Ông Tư là tài xế. Ông lão đã qua đời.")[1].checkability_status == "CONTEXT_REQUIRED"
    assert len(claims("Dân số Việt Nam năm 2020 là 97,3 triệu người\nlạm phát Việt Nam năm 2021 là 1,84%")) == 2


def test_reference_inside_the_sentence_needs_context():
    said = claims("Hãng Boeing bị kiện. Pháp chưa trả lời về vụ việc này.")
    assert said[1].checkability_status == "CONTEXT_REQUIRED"
    assert claims("Pháp chưa trả lời về vụ kiện hãng Boeing.")[0].checkability_status == "CHECKABLE"


def test_wish_or_proposal_is_not_the_event():
    pending = [("Phim Mưa đỏ đoạt giải Oscar năm 2026.", "Hội đồng đề cử phim Mưa đỏ tranh giải Oscar ở hạng mục phim quốc tế."),
               ("Đà Nẵng miễn vé xe buýt cho người dân.", "Cử tri kiến nghị Đà Nẵng miễn vé xe buýt cho người dân trong dịp Tết."),
               ("Tập đoàn Vạn Phúc đã khởi công cảng Hòn La.", "Tập đoàn Vạn Phúc sẽ khởi công cảng Hòn La trong quý tới."),
               ("Lễ hội pháo hoa khai mạc tối 8/6.", "Tối 5/6, các đơn vị tổng duyệt chương trình khai mạc lễ hội pháo hoa.")]
    for claim, passage in pending:
        assert khop.not_yet(claim, passage), claim
    happened = [("Phim Mưa đỏ đoạt giải Bông sen vàng.", "Phim Mưa đỏ đoạt giải Bông sen vàng tại lễ bế mạc. Đạo diễn mong phim đến được nhiều nước."),
                ("Quốc hội tăng tuổi nghỉ hưu.", "Đề xuất tăng tuổi nghỉ hưu đã được Quốc hội thông qua sáng nay."),
                ("Cử tri kiến nghị Đà Nẵng miễn vé xe buýt.", "Cử tri kiến nghị Đà Nẵng miễn vé xe buýt cho người dân."),
                ("Tập đoàn Vạn Phúc sẽ khởi công cảng Hòn La.", "Tập đoàn Vạn Phúc dự kiến khởi công cảng Hòn La trong quý tới.")]
    for claim, passage in happened:
        assert not khop.not_yet(claim, passage), claim


def test_winner_and_loser_in_any_wording():
    said = "Bayern loại Arsenal ở tứ kết sau loạt sút luân lưu."
    assert khop.same_result("Arsenal bị Bayern loại ở tứ kết.", said) is True
    assert khop.same_result("Arsenal thua Bayern ở tứ kết.", said) is True
    assert khop.same_result("Arsenal đánh bại Bayern ở tứ kết.", said) is False
    assert khop.same_result("Bayern bị Arsenal loại ở tứ kết.", said) is False
    assert khop.same_result("Arsenal ghi hai bàn.", said) is None


def test_report_before_the_end_cannot_refute_the_end():
    assert khop.earlier_stage("Brazil vô địch Copa America.", "Brazil sẽ gặp Uruguay ở trận tứ kết Copa America.")
    assert khop.earlier_stage("Hầm chui Lê Văn Lương hoàn thành.", "Hầm chui Lê Văn Lương đang thi công, vướng nhiều cột điện.")
    assert not khop.earlier_stage("Brazil vô địch Copa America.", "Uruguay vô địch Copa America sau khi thắng ở bán kết và chung kết.")


def test_scope_team_and_state():
    assert khop.other_side("Đội tuyển Thái Lan vô địch Sea Games.", "Đội U23 Thái Lan vô địch Sea Games.")
    assert not khop.other_side("U23 Thái Lan vô địch Sea Games.", "Đội U23 Thái Lan vô địch Sea Games.")
    assert not khop.other_side("Bộ Y tế tuyển 200 bác sĩ.", "Bộ Y tế tuyển 200 bác sĩ, ưu tiên bác sĩ trẻ.")
    assert khop.overreach("Toàn bộ hộ dân được đền bù.", "Các hộ dân trong khu vực được đền bù.")
    assert khop.reopened("Cầu Rồng tạm dừng đón khách.", "Cầu Rồng đã hoạt động trở lại sau khi tạm dừng đón khách.")
    assert khop.no_link("Giá xăng tăng khiến lạm phát đi lên.", "Giá xăng tăng hôm thứ Hai. Lạm phát đi lên trong tháng 5.")
    assert khop.not_yet("Microsoft mua lại Discord.", "Microsoft sẵn sàng chi 10 tỷ USD để mua lại Discord.")
    assert khop.not_yet("Vụ nổ do rò rỉ gas.", "Vụ nổ làm hai người bị thương. Rò rỉ gas là giả thiết ban đầu.")
    assert not khop.not_yet("Quốc hội thông qua luật nhà giáo.", "Sau hai lần xem xét, Quốc hội thông qua luật nhà giáo.")


def test_wish_at_the_start_and_team_written_with_a_dot():
    for word in ("Đề xuất", "Kiến nghị", "Có thể"):
        assert khop.not_yet("Lập thêm hai trường đại học y.", f"{word} lập thêm hai trường đại học y"), word
    assert not khop.not_yet("Ông Lê Minh Khôi đắc cử thị trưởng.", "Ứng viên Lê Minh Khôi đắc cử thị trưởng với 61% số phiếu.")
    assert khop.other_side("Đội tuyển Lào thắng Brunei.", "U.23 Lào thắng Brunei 2-0.")
    assert not khop.other_side("U23 Lào thắng Brunei.", "U.23 Lào thắng Brunei 2-0.")
    said = "Medvedev thua ngược Ruud ở chung kết Madrid Open."
    assert khop.same_result("Ruud thắng Medvedev ở chung kết Madrid Open.", said) is True
    assert khop.same_result("Medvedev thắng Ruud ở chung kết Madrid Open.", said) is False


def test_forecast_before_the_result_is_not_the_result():
    said = "Dù người chiến thắng Cánh diều vàng chưa được công bố, khả năng phim Mưa Đỏ thắng giải rất cao."
    assert khop.not_yet("Phim Mưa Đỏ thắng giải Cánh diều vàng.", said)
    assert not khop.not_yet("Phim Mưa Đỏ thắng giải Cánh diều vàng.", "Phim Mưa Đỏ thắng giải Cánh diều vàng tối 12/9.")


def test_later_sentence_keeps_the_place_of_the_earlier_one():
    found = khop.anchors(["Lũ quét xảy ra ở Mường Lát, Thanh Hóa.", "Hàng trăm hộ dân phải sơ tán.", "Đà Nẵng cử đoàn cứu trợ."])
    assert not khop.anchors(["Bão đổ bộ Quảng Ninh.", "Lễ hội vẫn diễn ra ở Huế."]).get("Lễ hội vẫn diễn ra ở Huế.")
    assert "Mường Lát" in found["Hàng trăm hộ dân phải sơ tán."] and "Đà Nẵng cử đoàn cứu trợ." not in found
    names = found["Hàng trăm hộ dân phải sơ tán."]
    assert khop.strayed(names, "Hàng trăm hộ dân ở Bình Định phải sơ tán vì bão.", "Bão số 5")
    assert not khop.strayed(names, "Hàng trăm hộ dân phải sơ tán.", "Lũ quét ở Thanh Hóa")
    assert not khop.strayed((), "Hàng trăm hộ dân ở Bình Định phải sơ tán.")


def test_single_support_yields_to_a_source_leaning_the_other_way():
    from backend.app.ket_luan_tin import disputed
    yes = dict(verdict="SUPPORTED", probabilities=[1], similarity=.9, calibrated=[.9, .05, .05], date="2024-10-23")
    lean = dict(verdict="NEI", probabilities=[1], similarity=.9, calibrated=[.2, .7, .1], date="2024-10-29")
    assert disputed([yes, lean]) and not disputed([yes, yes, lean]) and not disputed([yes])
    assert not disputed([yes, lean | {"similarity": .6}]) and not disputed([yes, lean | {"date": "2024-10-01"}])


def test_statistic_with_reach_wording():
    assert wdi.parse("Lạm phát Việt Nam năm 2023 lên tới 9%.")[0].relation == "eq"
    assert wdi.parse("Lạm phát Việt Nam năm 2023 không đến 9%.")[0].relation == "lt"


def test_job_word_before_a_name_is_not_the_event():
    assert khop.uncalled("Nhạc sĩ Trần Tiến nhận giải Cống hiến.") == "Trần Tiến nhận giải Cống hiến."
    assert khop.uncalled("Hội nhà văn Việt Nam họp tại Huế.") == "Hội nhà văn Việt Nam họp tại Huế."
    assert khop.uncalled("Thủ tướng Anh thăm Pháp.") == "Thủ tướng Anh thăm Pháp."


def test_job_word_mismatch_does_not_refute():
    said = "Nữ ca sĩ Lê Hồng An đoạt giải Mai Vàng năm 2025."
    item = dict(passage=said, similarity=.9, title="", date="2025-01-10", host="bao.vn", url="u", origin="web")
    row = dict(text="Diễn viên Lê Hồng An đoạt giải Mai Vàng năm 2025.", evidence=[], label="UNASSESSED")
    demo._judge_news(row, [item], lambda model, text, passage: REF if "Diễn viên" in text else SUP)
    assert row["label"] == "NEI"


def test_synonyms_follow_the_article():
    assert khop.same_words("Phi cơ của Mỹ hạ cánh.", "Máy bay của Hoa Kỳ hạ cánh.") == "Máy bay của Hoa Kỳ hạ cánh."
    assert khop.same_words("Máy bay hạ cánh.", "Máy bay, còn gọi là phi cơ, hạ cánh.") == "Máy bay hạ cánh."
    assert khop.same_words("Giải Nobel Văn học.", "Giải Nobel Văn chương 2020") == "Giải Nobel Văn chương."


def test_earlier_name_is_kept_whole():
    names = khop.anchors(["Tàu của Pacific Star mắc cạn ở Vũng Tàu.", "Mọi thuyền viên an toàn."])["Mọi thuyền viên an toàn."]
    assert "Pacific Star" in names and "Star" not in names
    assert khop.strayed(names, "Mọi thuyền viên của Ocean Star an toàn.")


def test_heading_that_only_names_a_thing_is_not_a_claim():
    from backend.app.van_ban import Candidate, classify
    for text in ("Cao tốc Bến Lức - Quốc lộ 51", "Cầu Rạch Miễu 2 và đường dẫn", "Cao tốc Tân Phú - Bảo Lộc giai đoạn 1"):
        assert classify(Candidate(text, text)) == "CONTEXT_REQUIRED", text
    for text in ("Cầu Rạch Miễu 2 thông xe ngày 19/8", "Thu nhập bình quân 8,3 triệu đồng", "Cầu Rạch Miễu 2 đã thông xe"):
        assert classify(Candidate(text, text)) == "CHECKABLE", text
    assert classify(Candidate("Bão số 3 vào Quốc lộ 51", "", alone=True)) == "CHECKABLE"


@pytest.mark.parametrize("text,label", [
    ("Kinh tế Việt Nam năm 2020 tăng trưởng âm.", "REFUTED"), ("GDP Việt Nam năm 2021 tăng trưởng âm.", "REFUTED"),
    ("Dân số Việt Nam năm 2022 tăng trưởng dương.", "SUPPORTED"), ("Kinh tế Việt Nam không tăng trưởng âm năm 2020.", None),
    ("Năm 2021, kinh tế Việt Nam tăng trưởng âm 2%.", None)])
def test_negative_growth_is_compared_with_zero(text, label):
    prop, _ = wdi.parse(text)
    assert (prop is None) == (label is None)
    if prop:
        raw = wdi.local_data()[0][prop.code][prop.year]
        assert prop.compare(raw)[0] == label and prop.phrase.startswith("tăng trưởng ")
