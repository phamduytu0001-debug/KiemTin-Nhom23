"""H-36. Chất lượng bằng chứng phải làm đổi kết luận. Mỗi cặp ca giữ nguyên điểm AI, chỉ đổi một yếu tố của nguồn."""
import pytest

from backend.app import kiem_tin as demo, nguon_tin, tham_dinh, tong_hop
from tests.test_tin_truc_tuyen import SUP, live

CLAIM = "Đội tuyển Việt Nam vô địch ASEAN Cup 2024."
YES = "Đội tuyển Việt Nam vô địch ASEAN Cup 2024 sau khi thắng Thái Lan ở chung kết."
OWN = "Phóng viên có mặt tại sân ghi lại không khí sau trận đấu."
DAY = "2025-01-05"


def run(monkeypatch, pages, scores=SUP, claim=CLAIM):
    """pages là các dict host, passage, body, date, title. body là phần còn lại của bài, dùng để đọc nguồn gốc."""
    _, check = live(monkeypatch, [(DAY, YES)], scores)
    rows = [dict(host=p.get("host", f"b{n}.vn"), url=f"https://{p.get('host', f'b{n}.vn')}/{n}", title=p.get("title", ""), date=p.get("date", DAY),
                 origin="ONLINE", passage=p.get("passage", YES), similarity=.9, kind=p.get("kind", "NEWS"),
                 _origin=nguon_tin.origin(p.get("passage", YES) + " " + p.get("body", ""), p.get("host", f"b{n}.vn"))) for n, p in enumerate(pages)]
    monkeypatch.setattr(demo.bao_truc_tuyen, "find", lambda wanted, own: demo.bao_truc_tuyen.Found(
        {t: [dict(r) for r in rows] for t in wanted}, {}, len(rows), ""))
    out = check(claim)
    return out["claims"][0], out["content_score"]


# Hai bài tự viết khác câu chữ, mỗi bài có phóng viên riêng.
FIRST = dict(passage="Đội tuyển Việt Nam vô địch ASEAN Cup 2024 sau khi thắng Thái Lan ở chung kết.", body=OWN)
SECOND = dict(passage="Thắng Thái Lan ở chung kết lượt về, đội tuyển Việt Nam vô địch ASEAN Cup 2024 trong niềm vui của người hâm mộ.",
              body="PV theo chân đội bóng suốt giải kể lại hành trình.")


def test_same_probability_different_ground(monkeypatch):
    one, score = run(monkeypatch, [FIRST])
    assert one["label"] == "SUPPORTED" and one["basis"]["conclusion"] == "LIMITED_SUPPORT" and score is None
    two, score = run(monkeypatch, [FIRST, SECOND])
    assert two["basis"]["conclusion"] == "SUPPORTED_BY_EVIDENCE" and two["basis"]["independent"] and 70 < score["value"] < 80
    copied, score = run(monkeypatch, [FIRST] * 4)
    assert copied["basis"]["sufficiency"] == "LIMITED" and copied["basis"]["groups"] == 1 and score is None
    silent, score = run(monkeypatch, [FIRST, dict(SECOND, body="")])   # chưa rõ độc lập thì không coi là hai xác nhận
    assert silent["basis"]["sufficiency"] == "LIMITED" and silent["basis"]["groups"] == 2 and score is None


@pytest.mark.parametrize("change,use", [
    (dict(date="2018-01-01"), "REJECTED"),                        # đăng trước sự việc
    (dict(host="tin-la-khong-ro.com"), "REFERENCE"),              # không biết ai chịu trách nhiệm
    (dict(host="vi.wikipedia.org", kind="WIKI"), "REFERENCE"),    # bách khoa mở
    (dict(title="Thực hư thông tin Việt Nam vô địch"), "REJECTED"),   # bài bác tin, đoạn đang thuật lại tin sai
])
def test_bad_source_cannot_be_rescued_by_probability(monkeypatch, change, use):
    row, score = run(monkeypatch, [FIRST | change])
    source = row["evidence"][0]["quality"]
    assert row["label"] == "NEI" and source["use"] == use and score is None
    assert row["probabilities"][0] > .9 and "không dùng đoạn này để kết luận" in row["reason"]


def test_copies_do_not_outvote_the_other_side(monkeypatch):
    def both(text, item, *_):
        return ("REFUTED" if item["host"] == "b9.vn" else "SUPPORTED"), "", ""
    monkeypatch.setattr(demo, "examine", both)
    against = dict(host="b9.vn", passage="Đội tuyển Thái Lan vô địch ASEAN Cup 2024 trên sân nhà.")
    row, score = run(monkeypatch, [FIRST, FIRST, FIRST, against])
    assert row["conflict"] and row["label"] == "NEI" and row["basis"]["conclusion"] == "CONFLICTING_EVIDENCE" and score is None


def test_both_articles_of_one_paper_are_shown(monkeypatch):
    monkeypatch.setattr(demo, "examine", lambda text, item, *_: ("REFUTED" if "Thái Lan vô địch" in item["passage"] else "SUPPORTED", "", ""))
    row, _ = run(monkeypatch, [dict(FIRST, host="b1.vn"), dict(host="b1.vn", passage="Đội tuyển Thái Lan vô địch ASEAN Cup 2024 trên sân nhà.")])
    assert row["conflict"] and {s["verdict"] for s in row["sources"]} == {"SUPPORTED", "REFUTED"}


def test_two_articles_of_one_paper_may_disagree():
    from backend.app import ket_luan_tin as rule
    said = lambda n, verdict, near: dict(host="b1.vn", url=f"https://b1.vn/{n}", verdict=verdict, similarity=near, probabilities=[1, 0, 0])
    assert rule.weigh([said(1, "SUPPORTED", 1.), said(2, "REFUTED", .7)]) == "CONFLICT"
    assert rule.weigh([said(1, "SUPPORTED", 1.), said(1, "REFUTED", .7)]) == "SUPPORTED"


def test_published_plans_may_come_before_the_date():
    check = lambda claim, day, verdict="SUPPORTED": tham_dinh.timing(claim, claim, "", day, verdict)[0]
    assert check("Từ ngày 1/7/2025, cả nước bỏ cấp huyện.", "2025-06-12") == "PASS"
    assert check("Từ ngày 1/7/2025, cả nước bỏ cấp huyện.", "2018-06-12") == "FAIL"
    assert check("Italy dự kiến đăng cai Olympic mùa đông 2026.", "2019-06-24") == "PASS"
    assert check("Cầu mở cửa ngày 19/8/2025.", "2025-08-18") == "FAIL" and check("Cầu mở cửa ngày 19/8/2025.", "2025-08-19") == "PASS"
    assert check("Giải năm 2026 diễn ra tại Nhật Bản.", "2024-05-01") == "PASS"
    assert check("Đội A vô địch giải năm 2026 diễn ra tại Nhật Bản.", "2024-05-01") == "FAIL"
    assert tham_dinh.timing("Đội A vô địch năm 2024.", "Đội A vô địch.", "", "")[0] == "UNKNOWN"


def test_a_finished_target_is_not_a_plan():
    check = lambda claim, day="2024-05-05": tham_dinh.timing(claim, claim, "", day, "SUPPORTED")[0]
    for claim in ("Bộ Tài chính đã hoàn thành mục tiêu thu ngân sách năm 2025.", "Tỉnh A vượt kế hoạch thu hút vốn năm 2025.",
                  "Công ty A đã đạt chỉ tiêu doanh thu giai đoạn 2025.", "Đội A vô địch giai đoạn hai của giải năm 2025.",
                  "Tuyến đường đã thông xe từ tháng 3/2025.", "Kế hoạch năm 2025 đã được thực hiện xong."):
        assert check(claim) == "FAIL", claim
    for claim in ("Bộ Tài chính đặt mục tiêu hoàn thành kế hoạch thu ngân sách năm 2025.", "Chính phủ đã phê duyệt quy hoạch đến năm 2030.",
                  "Tỉnh A phấn đấu vượt kế hoạch thu hút vốn năm 2025.", "Kế hoạch hoàn thành 500 km đường vào năm 2025 đã được công bố.",
                  "Quốc hội đã đặt mục tiêu tăng trưởng đạt 8% năm 2025.", "Đội A đã giành vé dự giải vô địch thế giới năm 2026.",
                  "Đội A thua đội B ở vòng loại giải năm 2025."):
        assert check(claim) == "PASS", claim
    assert check("Đội A thua đội B ở vòng loại giải năm 2025.", "2018-05-05") == "FAIL"


def link(a, b, hosts=("b1.vn", "b2.vn")):
    rows = [dict(url=f"https://{h}/{n}", host=h, passage=t, _origin=nguon_tin.origin(t, h)) for n, (h, t) in enumerate(zip(hosts, (a, b)))]
    return nguon_tin.relation(*rows)[0]


def test_dependence_is_read_from_the_article():
    a = "Theo Reuters, hai nước đã ký thỏa thuận thương mại mới vào tối qua tại thủ đô."
    b = "Lễ ký diễn ra trong ngày hôm qua, hãng Reuters đưa tin từ hiện trường buổi lễ."
    own = "Phóng viên có mặt tại lễ ký cho biết hai bên bắt tay lúc 20 giờ."
    assert link(a, b) == "DEPENDENT" and link(a, own) == "INDEPENDENCE_SUPPORTED" and link("Hai nước đã ký thỏa thuận.", own) == "UNKNOWN"
    assert link(a, a) == "DEPENDENT"
    assert link(own, a, ("vietnamplus.vn", "baotintuc.vn")) == "DEPENDENT"     # cùng Thông tấn xã Việt Nam
    assert link("Theo báo Tuổi Trẻ, lễ ký diễn ra tối qua.", own, ("b1.vn", "tuoitre.vn")) == "DEPENDENT"
    assert link("Theo Bộ Công an, có ba người bị bắt.", "Thông tin từ Bộ Công an, ba nghi phạm bị bắt.") == "LIKELY_DEPENDENT"


def test_primary_source_only_for_its_own_field():
    rate = lambda claim, host, passage: tham_dinh.appraise(claim, dict(host=host, url="https://x/1", title="T", date=DAY, passage=passage), "SUPPORTED")
    text = "Bộ Y tế ban hành hướng dẫn mới về tiêm chủng."
    assert rate(text, "moh.gov.vn", text)["tier"] == "A" and rate(text, "tuoitre.vn", text)["tier"] == "B"
    assert rate("Đội tuyển thắng trận.", "moh.gov.vn", "Đội tuyển thắng trận.")["tier"] == "B"
    assert rate(text, "moh.gov.vn.example.com", text)["tier"] == "C"


def test_official_figures_are_sufficient(monkeypatch):
    monkeypatch.setattr(demo.nli_demo, "predict", lambda *a, **k: SUP)
    out = demo.check("Năm 2024, dân số Việt Nam là 101 triệu người.", progress=lambda *a, **k: None)
    row = out["claims"][0]
    assert row["basis"]["conclusion"] == "SUPPORTED_BY_EVIDENCE" and row["basis"]["method"] == "STATISTICS" and out["content_score"]["value"] == 100
    assert row["evidence"][0]["quality"]["type"] == "OFFICIAL_DATA"


def test_sufficiency_rule_matches_s06():
    level = lambda items, free=False: tong_hop.sufficiency(items, lambda i, j: free)[0]
    a, b, part, c = ("A", True, True), ("B", True, True), ("B", True, False), ("C", True, True)
    assert level([a]) == "SUFFICIENT" and level([b]) == level([b] * 5) == "LIMITED" and level([b, b], True) == "SUFFICIENT"
    assert level([part, b], True) == "LIMITED" and level([c]) == level([]) == "INSUFFICIENT"


def test_every_reason_code_is_a_known_check():
    from backend.app import ket_luan_tin as rule
    assert {code for table in (rule.EITHER, rule.SUPPORT, rule.REFUTE, rule.STATUS) for code, _, _ in table} <= {*tham_dinh.HC, *(c + "?" for c in tham_dinh.HC), "AI"}


def test_report_never_leaks_internal_fields(monkeypatch):
    row, _ = run(monkeypatch, [FIRST, SECOND])
    names = {k for item in (*row["evidence"], *row["sources"]) for k in item}
    assert not any(n.startswith("_") for n in names) and {"quality"} <= names


def test_another_event_of_the_same_kind_is_no_refutation():
    from backend.app import khop_tin as khop, ket_luan_tin as rule
    said = "Bộ Giáo dục và Đào tạo tổ chức hội nghị dành cho học sinh tại Hà Nội năm 2024."
    read = lambda claim, passage: rule.examine(claim, dict(passage=passage, similarity=.95, date="2025-01-06"), [.01, .98, .01], [.01, .98, .01])[0]
    for old, new in (("học sinh", "giáo viên"), ("hội nghị", "triển lãm"), ("Hà Nội", "Huế")):
        assert read(said, said.replace(old, new)) == "NEI"
    assert read(said, said.replace("tổ chức", "không tổ chức")) == "REFUTED"
    assert khop.another_time("Công an bắt nghi phạm trộm chó.", "Công an bắt nghi phạm trộm xe máy.")
    # Có số lượng trùng, tên riêng của sự việc hoặc lời giới hạn thì vẫn là cùng một việc.
    for claim, passage in (("Công ty A trao 50 suất học bổng cho sinh viên nghèo.", "Công ty A trao 50 suất học bổng cho học sinh nghèo."),
                           ("Việt Nam tổ chức Hội nghị APEC 2027 cho doanh nghiệp.", "Việt Nam tổ chức Hội nghị APEC 2027 cho nguyên thủ."),
                           ("Tập đoàn B chỉ tổ chức giải chạy cho nhân viên.", "Tập đoàn B chỉ tổ chức giải chạy cho khách hàng."),
                           ("Trận chung kết diễn ra tại Hà Nội.", "Trận chung kết diễn ra tại Huế.")):
        assert not khop.another_time(claim, passage), claim


def test_rumours_and_other_editions_are_not_evidence():
    from backend.app import khop_tin as khop, ket_luan_tin as rule
    said = "Bộ Tài chính đã hủy hội nghị tổng kết năm 2024."
    yes, no = [.98, .01, .01], [.01, .98, .01]
    read = lambda claim, passage, p: rule.examine(claim, dict(passage=passage, similarity=.95, date="2025-01-06"), p, p)[0]
    for lead in ("Theo một tài khoản ẩn danh, ", "Mạng xã hội lan truyền thông tin ", "Đây là giả định chưa được xác nhận: "):
        assert read(said, lead + said, yes) == "NEI", lead
    assert read(said, "Theo Bộ Tài chính, bộ đã hủy hội nghị tổng kết năm 2024.", yes) == "SUPPORTED"
    assert not khop.nobody_says("Tin đồn trên mạng xã hội là sai.", "Tài khoản ẩn danh tung tin.")
    won = "Nguyễn Văn An giành chức vô địch World Cup billiards tại Bogota năm 2024."
    assert khop.other_edition(won, "Bắt đầu là chức vô địch World Cup của Nguyễn Văn An tại Porto vào ngày 3.7.")
    assert not khop.other_edition(won, "Năm 2024, Nguyễn Văn An vô địch World Cup billiards tại Porto.")
    assert not khop.other_edition(won, "Trần Văn Bình vô địch World Cup billiards tại Porto.")


def test_agreeing_or_silent_passages_do_not_create_a_conflict():
    from backend.app import khop_tin as khop, ket_luan_tin as rule
    no = [.01, .98, .01]
    read = lambda claim, passage: rule.examine(claim, dict(passage=passage, similarity=.95, date="2025-05-05"), no, no)[0]
    for claim, passage in (
            ("Việt Nam vô địch AFF Cup 2024.", "Tuyển Việt Nam vô địch ASEAN Cup 2024: Oai phong và khiêm nhường"),
            ("Đội tuyển Việt Nam vô địch AFF Cup 2024.", "Tuyển Việt Nam vô địch ASEAN Cup 2024: Oai phong và khiêm nhường"),
            ("Argentina vô địch World Cup 2022.", "Real Madrid ủ mưu 'bắt cóc' nhà vô địch World Cup 2022"),
            ("Tỉnh Bắc Giang được sáp nhập với Bắc Ninh.", "Tỉnh này từng được sáp nhập với Bắc Giang, trở thành tỉnh Hà Bắc."),
            ("Bà Nguyễn Thị An trở thành nữ thủ tướng đầu tiên.", "Bà Nguyễn Thị An, người gần như chắc chắn trở thành thủ tướng tiếp theo, chọn nữ bộ trưởng đầu tiên.")):
        assert read(claim, passage) == "NEI", claim
    assert read("Pháp vô địch World Cup 2022.", "Argentina vô địch World Cup 2022.") == "REFUTED"
    assert not khop.unnamed_winner("Pháp vô địch World Cup 2022.", "Nhà vô địch World Cup 2022 Argentina về nước.")


def test_two_passages_of_one_article_count_once():
    from backend.app import tong_hop
    item = lambda n, url: dict(url=url, host="b1.vn", group="G1", passage=str(n), quality=dict(name="Báo A", tier="B", direct=True, complete=True, limits=[]))
    one = tong_hop.basis("SUPPORTED", [item(1, "https://b1.vn/x"), item(2, "https://b1.vn/x")], {(0, 1): ("DEPENDENT", "Cùng một bài.")})
    assert one["documents"] == 1 and "một nguồn thứ cấp" in one["reason"]
    three = [item(1, "https://b1.vn/x"), item(2, "https://b1.vn/x"), item(3, "https://b1.vn/y")]
    links = {(0, 1): ("DEPENDENT", "Cùng một bài."), (0, 2): ("DEPENDENT", "Cùng cơ quan chủ quản."), (1, 2): ("DEPENDENT", "Cùng cơ quan chủ quản.")}
    said = tong_hop.basis("SUPPORTED", three, links)["reason"]
    assert "2 bài" in said and "Cùng cơ quan chủ quản" in said and "Cùng một bài" not in said


def test_same_crown_is_not_refuted_and_medal_tables_are_not_plans():
    from backend.app import khop_tin as khop, ket_luan_tin as rule
    no = [.01, .98, .01]
    read = lambda claim, passage: rule.examine(claim, dict(passage=passage, similarity=.86, date="2024-03-26"), no, no)[0]
    won = "Nguyễn Văn An giành chức vô địch World Cup billiards tại Bogota năm 2024."
    assert read(won, "Ở giải World Cup đầu tiên năm 2024, Nguyễn Văn An tiếp tục lên ngôi tại Bogota (Colombia).") == "NEI"
    # Người khác vô địch, hoặc người trong mệnh đề về nhì, thì vẫn bác bỏ được.
    assert not khop.same_crown(won, "Ở World Cup Bogota 2024, Nguyễn Văn An thua để Trần Văn Bình lên ngôi.")
    assert not khop.same_crown(won, "Ở World Cup Bogota 2024, Nguyễn Văn An về nhì, Trần Văn Bình vô địch.")
    # "Tổng sắp" không phải là "sắp có".
    assert read("Đoàn Việt Nam giành tổng cộng 116 huy chương vàng tại SEA Games 32.",
                "Đoàn Việt Nam khép lại SEA Games 32 với tổng cộng 136 huy chương vàng, đứng đầu bảng tổng sắp huy chương.") == "REFUTED"
    assert khop.about_to("Bà An trở thành thủ tướng.", "Bà An sắp trở thành thủ tướng.")


def test_arranging_is_not_the_near_future():
    from backend.app import khop_tin as khop, tach_y, tham_dinh
    for text in ("Bộ Nội vụ sắp xếp đơn vị hành chính cấp tỉnh.", "Việt Nam đứng đầu bảng tổng sắp huy chương."):
        for rule in (khop.SOON, khop.COMING, khop.PLANNED, tach_y.FUTURE, tham_dinh.AHEAD):
            assert not rule.search(text), text
    for rule in (khop.SOON, khop.COMING, khop.PLANNED, tach_y.FUTURE, tham_dinh.AHEAD):
        assert rule.search("Hà Nội sắp mở tuyến đường mới.")


def test_groups_of_people_are_compared_as_phrases():
    from backend.app import khop_tin as khop, ket_luan_tin as rule
    no = [.01, .98, .01]
    read = lambda claim, passage: rule.examine(claim, dict(passage=passage, similarity=.95, date="2025-07-10"), no, no)[0]
    said = "Bộ Giáo dục và Đào tạo trao học bổng cho học sinh tại Đà Nẵng năm 2025."
    # Tiếng "học" có trong "học bổng", tiếng "sinh" có trong "sinh viên", nhưng đoạn không nói về học sinh.
    for group in ("sinh viên", "nghiên cứu sinh", "học viên", "giáo viên"):
        assert read(said, said.replace("học sinh", group)) == "NEI", group
    assert read("Công ty tổ chức khám bệnh cho người lao động.", "Công ty tổ chức khám bệnh cho người dân vùng lao động nông nghiệp.") == "NEI"
    assert read(said, said.replace("trao", "không trao")) == "REFUTED"
    assert not khop.another_time(said, "Năm 2025, tại Đà Nẵng, Bộ Giáo dục và Đào tạo trao học bổng cho học sinh nghèo.")


def test_a_similar_name_is_another_subject():
    from backend.app import khop_tin as khop, ket_luan_tin as rule
    yes = [.98, .01, .01]
    read = lambda claim, passage: rule.examine(claim, dict(passage=passage, similarity=.95, date="2025-08-01"), yes, yes)[0]
    for claim, passage in (
            ("Tỉnh Quảng Nam khánh thành cầu mới năm 2025.", "Tỉnh Quảng Ninh khánh thành cầu mới năm 2025, thuộc loại dài nhất Việt Nam."),
            ("Ông Nguyễn Văn Hùng được bầu làm Chủ tịch tỉnh.", "Ông Nguyễn Mạnh Hùng được bầu làm Chủ tịch tỉnh, thay ông Lê Văn Tám. Ông Hùng nhận nhiệm vụ từ hôm nay.")):
        assert read(claim, passage) == "NEI", claim
    for claim, passage in (
            ("Bà Takaichi Sanae làm thủ tướng Nhật Bản.", "Bà Sanae Takaichi làm thủ tướng Nhật Bản."),
            ("Tỉnh Quảng Nam khánh thành cầu mới năm 2025.", "Quảng Nam khánh thành cầu mới năm 2025, nối với Quảng Ngãi."),
            ("Ông Carlo Ancelotti dẫn dắt Brazil.", "HLV Ancelotti dẫn dắt Brazil, thay ông Carlo Mazzone."),
            ("Dự án ở Cà Mau, Việt Nam, bị chậm.", "Dự án Việt Úc ở Cà Mau bị chậm."),
            ("Trần Quyết Chiến vô địch World Cup.", "Quyết Chiến vô địch World Cup, Trần Đức Chiến về sau.")):
        assert not khop.lookalike(claim, passage), claim


def test_a_win_in_another_round_is_not_the_final():
    from backend.app import ket_luan_tin as rule
    yes = [.98, .01, .01]
    read = lambda claim, passage, title="": rule.examine(claim, dict(passage=passage, similarity=.95, date="2024-11-17", title=title), yes, yes)[0]
    won = "Tuyển Việt Nam đánh bại Myanmar ở chung kết giải futsal nữ Đông Nam Á 2024."
    early = "Tuyển Việt Nam đánh bại Myanmar 5-2 ở giải futsal nữ Đông Nam Á 2024, dẫn đầu bảng xếp hạng."
    assert read(won, early) == "NEI"
    assert read(won, early.replace("dẫn đầu bảng xếp hạng", "qua đó lên ngôi vô địch")) == "SUPPORTED"
    assert read(won.replace(" ở chung kết", " tại"), early) == "SUPPORTED"


def test_the_year_dropped_before_reading_does_not_disarm_the_edition_check(monkeypatch):
    """Đi qua cả luồng: năm trùng ngày đăng bài bị bỏ khỏi câu trước khi AI đọc."""
    won = "Nguyễn Văn An giành chức vô địch World Cup billiards tại Bogota năm 2024."
    porto = dict(passage="Mở đầu là chức vô địch World Cup billiards của Nguyễn Văn An tại Porto (Bồ Đào Nha).", date="2024-03-26")
    row, score = run(monkeypatch, [porto], scores=(.01, .98, .01), claim=won)
    assert row["label"] == "NEI" and score is None
    other = dict(passage="Trần Văn Bình giành chức vô địch World Cup billiards tại Bogota, Nguyễn Văn An về nhì.", date="2024-03-26")
    assert run(monkeypatch, [other], scores=(.01, .98, .01), claim=won)[0]["label"] == "REFUTED"


def test_the_same_owner_is_not_refuted():
    from backend.app import khop_tin as khop, ket_luan_tin as rule
    no = [.01, .98, .01]
    read = lambda claim, passage: rule.examine(claim, dict(passage=passage, similarity=.9, date="2025-06-28"), no, no)[0]
    said = "Danh hiệu cao nhất trong đêm chung kết Hoa hậu Việt Nam 2024 tại Huế thuộc về Nguyễn Thị An."
    told = "Đêm chung kết Hoa hậu Việt Nam 2024 đã kết thúc với ngôi vị cao nhất thuộc về người đẹp Nguyễn Thị An đến từ Phú Yên."
    assert read(said, told) == "NEI"
    assert read(said, told.replace("Nguyễn Thị An", "Trần Thị Bình")) == "REFUTED"
    assert not khop.same_owner(said, told.replace("2024", "2022"))
    assert not khop.same_owner(said, told.replace("thuộc về", "không thuộc về"))


def test_counts_in_words_and_fully_told_passages():
    from backend.app import khop_tin as khop, ket_luan_tin as rule
    yes, no = [.98, .01, .01], [.01, .98, .01]
    read = lambda claim, passage, p: rule.examine(claim, dict(passage=passage, similarity=.95, date="2024-12-20"), p, p)[0]
    claim = "Người lao động được nghỉ ba ngày hưởng nguyên lương dịp Ngày Văn hóa Việt Nam."
    assert read(claim, "Dịp Ngày Văn hóa Việt Nam vào thứ Ba, người lao động được nghỉ và hưởng nguyên lương.", yes) == "NEI"
    for told in ("3 ngày", "ba ngày"):
        assert read(claim, f"Dịp Ngày Văn hóa Việt Nam, người lao động được nghỉ {told} và hưởng nguyên lương.", yes) == "SUPPORTED"
    assert not khop.uncounted("Lễ hội kéo dài mười hai ngày.", "Lễ hội kéo dài 12 ngày.")
    assert not khop.uncounted("Lãnh đạo hai nước Việt Nam và Lào ký thỏa thuận.", "Lãnh đạo Việt Nam và Lào ký thỏa thuận.")
    assert not khop.uncounted("Hai người Đức đoạt giải.", "Klaus và Anna, quốc tịch Đức, đoạt giải.")
    assert khop.uncounted("Lễ hội kéo dài năm ngày.", "Lễ hội kéo dài 7 ngày.") and not khop.uncounted("Mỗi năm lần lượt có hai đoàn.", "Mỗi năm có hai đoàn.")
    # Đoạn đã có đủ nội dung thì không trái, đổi người hoặc có lời phủ định thì vẫn bác bỏ được.
    claim, told = "Ông Nguyễn Văn An nhậm chức Phó Chủ tịch.", "Ông Bình nhậm chức cùng Phó Chủ tịch Nguyễn Văn An, người từng là đối thủ."
    assert khop.all_told(claim, told) and read(claim, told, no) == "NEI"
    assert not khop.all_told(claim, told.replace("Nguyễn Văn An", "Trần Văn Cường")) and not khop.all_told(claim, told.replace("nhậm chức", "không nhậm chức"))
    # "Nhiều" không trái với "bốn", nhưng trái với "một" và không che được con số khác.
    for claim, passage, p, want in (
            ("Bão làm hỏng bốn cầu ở huyện Lâm Hà.", "Bão làm hỏng nhiều cầu ở huyện Lâm Hà.", no, "NEI"),
            ("Bão làm hỏng 4 cầu ở huyện Lâm Hà.", "Bão làm hỏng một số cầu ở huyện Lâm Hà.", no, "NEI"),
            ("Bão làm hỏng bốn cầu ở huyện Lâm Hà.", "Bão làm hỏng nhiều cầu ở huyện Lâm Hà, tổng cộng 7 cầu.", no, "REFUTED"),
            ("Bão làm hỏng một cầu ở huyện Lâm Hà.", "Bão làm hỏng nhiều cầu ở huyện Lâm Hà.", no, "REFUTED"),
            ("Bão làm hỏng 40 cầu ở huyện Lâm Hà.", "Bão làm hỏng vài cầu ở huyện Lâm Hà.", no, "REFUTED")):
        assert read(claim, passage, p) == want, (claim, passage)
    claim = "Ông Nguyễn Văn An nhậm chức Phó Chủ tịch."
    assert read(claim, "Bà Lê Thị Hoa nhậm chức sau khi nhận bàn giao từ Phó Chủ tịch Nguyễn Văn An.", no) == "REFUTED"
    for other in ("Bà Lê Thị Hoa nhậm chức Phó Chủ tịch, thay ông Nguyễn Văn An nghỉ hưu.", "Bà Lê Thị Hoa nhậm chức, kế nhiệm Phó Chủ tịch Nguyễn Văn An."):
        assert read(claim, other, no) == "REFUTED", other
    assert not khop.all_told("Ông Nguyễn Văn An tố cáo hiệu trưởng.", "Hiệu trưởng tố cáo ông Nguyễn Văn An.")
    assert not khop.all_told("Nguyễn Văn An thắng Trần Văn Bình ở vòng một.", "Trần Văn Bình thắng Nguyễn Văn An ở vòng một.")
    assert read("Hầm chui được thông xe tối 19/12.", "Hầm chui có lẽ được thông xe tối 19/12.", yes) == "NEI"


def test_faults_found_online_with_new_claims():
    """Sáu lỗi của lượt kiểm trực tuyến ngày 26/12/2026, viết lại bằng câu khác."""
    from backend.app import khop_tin as khop, ket_luan_tin as rule
    from backend.app.tach_y import ideas
    from backend.app.tham_dinh import timing
    yes, no = [.98, .01, .01], [.01, .98, .01]
    read = lambda claim, passage, p, day="2026-12-20": rule.examine(claim, dict(passage=passage, similarity=.95, date=day), p, p)[0]
    # Số lượng chung chung nhưng đoạn có chính con số, hoặc nói thẳng là không ai.
    assert read("Cháy chợ làm 15 người bị thương.", "Cháy chợ làm nhiều người bị thương, gồm 15 tiểu thương.", yes) == "SUPPORTED"
    assert read("Cháy chợ làm 15 người thiệt mạng.", "Cháy chợ không làm ai thiệt mạng, nhiều người chạy kịp ra ngoài.", no) == "REFUTED"
    # Bầu hai người vào hai chức là hai ý, mỗi khóa là một lần bầu.
    assert ideas("Quốc hội khóa XII bầu ông Lê An giữ chức Chủ tịch nước và bà Võ Bình giữ chức Phó Chủ tịch nước.") == [
        "Quốc hội khóa XII bầu ông Lê An giữ chức Chủ tịch nước.", "Quốc hội khóa XII bầu bà Võ Bình giữ chức Phó Chủ tịch nước."]
    assert len(ideas("Quốc hội bầu ông Lê An giữ chức Chủ tịch nước và Tổng Bí thư.")) == 1
    claim = "Quốc hội khóa XII bầu ông Lê An giữ chức Chủ tịch nước."
    assert read(claim, "Quốc hội khóa XI bầu bà Võ Bình giữ chức Chủ tịch nước.", no) == "NEI"
    assert read(claim, "Quốc hội khóa XII bầu bà Võ Bình, đại biểu Quốc hội khóa XI, giữ chức Chủ tịch nước.", no) == "REFUTED"
    # Khác cả người lẫn chức thì không trái. Đúng chức mà khác người, hoặc đúng người mà khác chức, thì vẫn trái được.
    other = "Quốc hội khóa XII đã bầu bà Võ Bình giữ chức Chủ tịch Quốc hội."
    assert read(claim, other, no) == "NEI" and read("Quốc hội khóa XII bầu ông Lê An giữ chức Chủ tịch Quốc hội.", other, no) == "REFUTED"
    assert read("Quốc hội khóa XII bầu bà Võ Bình giữ chức Chủ tịch nước.", other, no) == "REFUTED"
    both = "Quốc hội khóa XII bầu ông Lê An giữ chức Chủ tịch nước và bà Võ Bình giữ chức Chủ tịch Quốc hội."
    assert khop.other_seat(both, other) and not khop.other_seat(both.replace("Chủ tịch nước", "X").replace("Chủ tịch Quốc hội", "Chủ tịch nước").replace("X", "Chủ tịch Quốc hội"), other)
    # Chỉ tiêu chưa phải kết quả.
    claim = "Đoàn Hải Phòng không đạt chỉ tiêu huy chương tại Đại hội thể thao."
    assert read(claim, "Đoàn Hải Phòng đặt chỉ tiêu 30 huy chương tại Đại hội thể thao.", no) == "NEI"
    assert read(claim, "Đoàn Hải Phòng đã vượt chỉ tiêu huy chương tại Đại hội thể thao.", no) == "REFUTED"
    assert not khop.goal_only(claim, "Đoàn Hải Phòng chưa đạt chỉ tiêu 30 huy chương.")
    # Bảng tỷ số không có động từ.
    for board in ("Bồ Đào Nha - Hà Lan 2-1: Vé cho người xứng đáng", "Bồ Đào Nha 2-1 Hà Lan: Vé cho người xứng đáng"):
        assert khop.same_result("Hà Lan thắng Bồ Đào Nha 2-1.", board) is False and khop.same_result("Bồ Đào Nha thắng Hà Lan 2-1.", board) is True
        assert read("Hà Lan thắng Bồ Đào Nha 2-1.", board, yes) == "NEI" and read("Bồ Đào Nha thắng Hà Lan 2-1.", board, no) == "NEI"
    assert khop.scoreboard("Bồ Đào Nha - Hà Lan 1-1") == set()
    # Tổng tỷ số hai lượt khác tỷ số một lượt.
    claim = "Malaysia thắng Indonesia với tổng tỷ số 5-3."
    assert read(claim, "Malaysia hòa Indonesia 2-2 ở lượt về và đi tiếp với tổng tỉ số 5-3.", no) == "NEI"
    assert read(claim, "Malaysia thắng Indonesia 3-1 ở lượt đi.", no) == "NEI"
    # Tổng khác thì luật này không chặn. Luật "cùng bên thắng" vẫn có thể chặn riêng.
    assert not khop.leg_only(claim, "Malaysia thắng Indonesia với tổng tỷ số 4-1 sau hai lượt.")
    # "Ước tính tăng" là số thống kê sơ bộ, không phải mong ước. Bốc thăm có trước giải.
    assert not khop.not_yet("CPI quý II tăng 3,1%.", "Cục Thống kê cho biết CPI quý II ước tính tăng 3,1%.") and khop.not_yet("Anh An thành phi công.", "Anh An ước thành phi công.")
    group, passage = "Đội tuyển Nhật Bản cùng bảng với Iran tại Asian Cup 2031.", "Nhật Bản cùng bảng với Iran tại Asian Cup 2031."
    assert timing(group, passage, "", "2030-06-01")[0] == "PASS" and timing(group, passage, "", "2028-06-01")[0] == "FAIL"
    assert timing("Đội tuyển Nhật Bản vô địch Asian Cup 2031.", "Nhật Bản vô địch Asian Cup 2031.", "", "2030-06-01")[0] == "FAIL"


def test_new_rules_do_not_hide_a_real_contradiction():
    """Lượt kiểm NT15: luật chặn mới không được che mất chỗ trái thật, và số của vật khác không được tính nhầm."""
    from backend.app import khop_tin as khop, ket_luan_tin as rule
    from backend.app.tach_y import ideas
    yes, no = [.98, .01, .01], [.01, .98, .01]
    read = lambda claim, passage, p: rule.examine(claim, dict(passage=passage, similarity=.95, date="2026-12-20"), p, p)[0]
    claim, passage = "Bão làm sập 9 cầu ở huyện Lâm Hà.", "Bão làm sập nhiều cầu ở huyện Lâm Hà, 9 người bị thương."
    assert read(claim, passage, no) == read(claim, passage, yes) == "NEI"
    claim = "Tỉnh Hà Nam vượt chỉ tiêu trồng rừng."
    for passage in ("Diện tích trồng rừng của tỉnh Hà Nam mới bằng 65% chỉ tiêu.", "Tỉnh Hà Nam trồng rừng thấp hơn chỉ tiêu 12%."):
        assert read(claim, passage, no) == "REFUTED", passage
    # "Ít hơn mục tiêu" là không đạt: cùng chiều với câu nói không đạt, trái với câu nói vượt.
    passage = "Tỉnh Hà Nam trồng được 300 ha rừng, ít hơn mục tiêu đề ra."
    assert read(claim, passage, yes) == "NEI" and read("Tỉnh Hà Nam không đạt chỉ tiêu trồng rừng.", passage, no) == "NEI"
    for text, side in (("Tỉnh mới đạt 81% kế hoạch.", False), ("Tỉnh hoàn thành 64,5% chỉ tiêu.", False), ("Tỉnh đạt 103% kế hoạch.", True),
                       ("Tỉnh hoàn thành 100% kế hoạch.", True), ("Tỉnh vượt 12% kế hoạch.", True), ("Tỉnh hoàn thành vượt 5% kế hoạch.", True), ("Tỉnh hoàn thành kế hoạch.", True),
                       ("GRDP của tỉnh đạt 7,8%, vượt kế hoạch.", True), ("GRDP của tỉnh đạt 7,8% và vượt kế hoạch.", True), ("GRDP của tỉnh đạt 7,8%, thấp hơn kế hoạch.", False),
                       ("GRDP của tỉnh đạt 7,8%, không đạt kế hoạch.", False), ("Thu ngân sách đạt 72% so với kế hoạch.", False), ("Thu 900 tỷ đồng, bằng 106% kế hoạch.", True)):
        assert khop.goal_side(text) is side, text
    assert read("Tỉnh Hà Nam hoàn thành chỉ tiêu trồng rừng.", "Tỉnh Hà Nam mới đạt 72% chỉ tiêu trồng rừng.", yes) == "NEI"
    assert read("Tỉnh Hà Nam không đạt kế hoạch trồng rừng.", "Tỉnh Hà Nam mới đạt 72% kế hoạch trồng rừng.", no) == "NEI"
    assert khop.goal_side("Thu bằng 104% kế hoạch.") is True and khop.goal_side("Thu bằng 98% kế hoạch.") is False and khop.goal_side("Tỉnh thu 20 tỷ đồng.") is None
    claim = "Đội tuyển Iran cùng bảng với Nhật Bản tại giải châu Á."
    assert read(claim, "Tại giải châu Á, Iran ở bảng C, còn Nhật Bản ở bảng D.", no) == "REFUTED"
    assert read(claim, "Tại giải châu Á, Iran nằm ở bảng C với Nhật Bản.", no) == "NEI"
    # Mùa giải viết 2027/28 là một mốc, không phải năm 2027.
    assert ideas("Nam Định vô địch V-League 2027/28, còn Hải Phòng về nhì.")[1] == "Hải Phòng về nhì tại V-League 2027/28."
    assert read("Hải Phòng về nhì tại V-League 2027/28.", "Thanh Hóa về nhì V-League 2026 - 2027.", no) == "NEI"
    assert not khop.other_season("Hải Phòng về nhì tại V-League 2027/28.", "Thanh Hóa về nhì V-League 2027-2028.")
    # Đúng người vào đúng chức thì không trái, kể cả khi viết tắt hoặc tái cử. Thôi chức hoặc chức khác thì vẫn trái.
    claim = "HĐND tỉnh Lào Cai bầu bà Lê Thu Hà giữ chức Chủ tịch UBND tỉnh."
    for passage in ("HĐND tỉnh Lào Cai đã bầu bà Lê Thu Hà tiếp tục giữ chức vụ Chủ tịch UBND tỉnh.",
                    "Bà Lê Thu Hà, 50 tuổi, được bầu làm Chủ tịch Ủy ban nhân dân tỉnh, thay ông Trần Văn Bình."):
        assert read(claim, passage, no) == "NEI", passage
    for passage in ("Bà Lê Thu Hà thôi giữ chức Chủ tịch UBND tỉnh Lào Cai.", "HĐND tỉnh Lào Cai bầu bà Lê Thu Hà giữ chức Phó Chủ tịch UBND tỉnh.",
                    "Bà Lê Thu Hà dự lễ, ông Trần Văn Bình giữ chức Chủ tịch UBND tỉnh Lào Cai."):
        assert not khop.same_seat(claim, passage), passage
    assert khop.leg_only("Sevilla thắng Benfica với tổng tỷ số 4-3.", "Sevilla thua Benfica 0-1 ở lượt về nhưng đi tiếp với tổng tỷ số 4-3.")
    # Đúng tổng tỷ số nhưng của đội kia.
    passage = "Sevilla hòa Benfica 1-1 ở lượt về. Sevilla thắng tổng tỷ số 4-3 sau hai lượt."
    assert not khop.leg_only("Benfica thắng Sevilla với tổng tỷ số 4-3.", passage) and khop.leg_only("Sevilla thắng Benfica với tổng tỷ số 4-3.", passage)
