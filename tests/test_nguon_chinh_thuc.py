"""H-38. Nguồn chính thức, thẩm quyền công bố và hai bài báo viết riêng."""
from datetime import date

import pytest

from backend.app import chi_muc_bao, khop_tin, nguon_tin, tham_dinh, than_bai, tong_hop

DAY = "2026-12-01"


def tier(claim, host, passage=None):
    item = dict(host=host, url=f"https://{host}/1", title="Thông báo", date=DAY, passage=passage or claim)
    return tham_dinh.appraise(claim, item, "SUPPORTED")["tier"]


@pytest.mark.parametrize("claim,host,expected", (
    ("Quốc hội thông qua Luật Đất đai năm 2024.", "daibieunhandan.vn", "A"),
    ("Luật Đất đai được Quốc hội thông qua năm 2024.", "quochoi.vn", "A"),
    ("Quốc hội Mỹ thông qua dự luật ngân sách.", "daibieunhandan.vn", "B"),
    ("Thủ tướng ký công điện về bão số 3.", "baochinhphu.vn", "A"),
    ("Thủ tướng Nhật Bản ký công điện về bão số 3.", "baochinhphu.vn", "B"),
    ("VTV sở hữu bản quyền World Cup 2026.", "vtv.vn", "A"),
    ("VTV sở hữu bản quyền World Cup 2026.", "tuoitre.vn", "B"),
    ("Theo VTV, đội tuyển Việt Nam giành chiến thắng.", "vtv.vn", "B"),
    ("Đội tuyển Việt Nam giành chiến thắng.", "vtv.vn", "B"),
    ("Bộ Công an khởi tố ba bị can.", "bocongan.gov.vn", "A"),
    ("Hà Nội cấm xe máy ở phố cổ.", "sotuphap.gov.vn", "B"),
    ("Bộ Công an khởi tố ba bị can.", "bocongan.gov.vn.example.com", "C"),
))
def test_grade_a_follows_authority_not_the_site_name(claim, host, expected):
    assert tier(claim, host) == expected


def test_official_page_that_reprints_a_newspaper_is_secondary():
    claim = "Bộ Công an khởi tố ba bị can."
    assert tier(claim, "bocongan.gov.vn", claim + " Theo báo Tuổi Trẻ, vụ việc xảy ra tuần trước.") == "B"


def report(host, text, passage):
    return dict(url=f"https://{host}/1", host=host, passage=passage, _origin=nguon_tin.origin(text, host),
                quality=dict(tier="B", direct=True, complete=True, limits=[], name=host))


def text(word):
    return " ".join(f"{word}{n}" for n in range(200))


def test_two_newsrooms_with_separate_articles_are_enough():
    a, b = report("tuoitre.vn", text("một"), "Đội A thắng đội B."), report("vietnamnet.vn", text("hai"), "Đội B thua đội A trên sân nhà.")
    assert nguon_tin.relation(a, b)[0] == "SEPARATE_REPORTS"
    out = tong_hop.basis("SUPPORTED", [a, b], {(0, 1): nguon_tin.relation(a, b)})
    assert out["sufficiency"] == "SUFFICIENT" and "viết hai bài riêng" in out["reason"]


def test_reprints_shared_sources_and_short_texts_are_not_separate_reports():
    status = lambda x, y, hosts=("tuoitre.vn", "vietnamnet.vn"): nguon_tin.relation(report(hosts[0], x, "Đội A thắng."), report(hosts[1], y, "Đội B đã thua."))[0]
    assert status(text("một"), text("một")) == "DEPENDENT"
    assert status(text("một") + " Theo Reuters.", text("hai") + " Theo Reuters.") == "DEPENDENT"
    assert status(text("một") + " Theo Bộ Công an.", text("hai") + " Theo Bộ Công an.") == "LIKELY_DEPENDENT"
    assert status(text("một"), text("hai"), ("vietnamplus.vn", "baotintuc.vn")) == "DEPENDENT"
    assert status(text("một"), text("hai"), ("tuoitre.vn", "blog.example")) == "UNKNOWN"
    assert status("Đội A thắng đội B.", "Trận đấu kết thúc với phần thắng của A.") == "UNKNOWN"


def test_day_shown_on_the_page_is_read():
    body = "<p>" + "Kinh tế tiếp tục tăng trưởng trong tháng qua. " * 12 + "</p>"
    html = f'<h1>Báo cáo</h1><article>{body}</article><div class="date-of-issue">Ngày đăng: <span>03/12/2026</span></div>'
    assert than_bai.read_body(html).published.date() == date(2026, 12, 3)


def test_index_reads_sites_without_monthly_files(tmp_path, monkeypatch):
    site = "https://www.nso.gov.vn"
    page = f"<url><loc>{site}/bai-top/2025/01/bao-cao-tinh-hinh-kinh-te-xa-hoi/</loc><lastmod>2026-05-02</lastmod></url>"
    files = {f"{site}/sitemap.xml": f"<loc>{site}/wp-sitemap-posts-post-1.xml</loc><loc>{site}/wp-sitemap-users-1.xml</loc>", f"{site}/wp-sitemap-posts-post-1.xml": page}
    monkeypatch.setattr(chi_muc_bao, "SITES", {"www.nso.gov.vn": f"{site}/sitemap.xml"})
    file = tmp_path / "chi_muc.sqlite"
    assert chi_muc_bao.update(date(2026, 1, 1), file=file, get=files.__getitem__, pause=0, report=lambda *_: None) == {"www.nso.gov.vn": 1}
    assert chi_muc_bao.search("báo cáo tình hình kinh tế", file=file)[0]["date"] == "2025-01-15"


NSO = "Kim ngạch xuất khẩu hàng hóa tháng Mười Một đạt 65,32 tỷ USD, tăng 1,0% so với tháng trước và tăng 66,1% so với cùng kỳ năm trước."
IIP = ("Chỉ số sản xuất công nghiệp (IIP) ước tăng 3,6% so với tháng trước và tăng 18,6% so với cùng kỳ năm trước. "
       "Tính chung mười một tháng năm 2026, chỉ số IIP tăng 13,0% so với cùng kỳ năm trước.")
CPI = "Chỉ số giá tiêu dùng (CPI) tháng Mười Một giảm 1,41% so với tháng trước. Bình quân mười một tháng năm 2026, CPI tăng 4,44%; lạm phát cơ bản tăng 4,19%."
YEAR_END = "xã hội tháng Mười Một và 11 tháng năm 2026"


@pytest.mark.parametrize("claim,passage,expected", (
    ("Kim ngạch xuất khẩu hàng hóa của Việt Nam tháng 11/2026 đạt 65,32 tỷ USD.", NSO, True),
    ("Kim ngạch xuất khẩu hàng hóa của Việt Nam tháng 11/2026 đạt 48,7 tỷ USD.", NSO, False),
    ("Kim ngạch xuất khẩu điện thoại của Việt Nam tháng 11/2026 đạt 65,32 tỷ USD.", NSO, None),      # phạm vi hẹp hơn
    ("Kim ngạch xuất khẩu của Việt Nam tháng 11/2026 đạt 65,32 tỷ USD.", NSO.replace("hàng hóa", "điện thoại"), None),
    ("Kim ngạch xuất khẩu hàng hóa tháng 11/2025 đạt 65,32 tỷ USD.", NSO, None),                     # năm khác
    ("Kim ngạch xuất khẩu tháng 11/2026 tăng 1,0% so với cùng kỳ năm trước.", NSO, False),           # đúng số, sai gốc so sánh
    ("Tính chung 11 tháng năm 2026, chỉ số sản xuất công nghiệp cả nước tăng 13,0% so với cùng kỳ năm trước.", IIP, True),
    ("Tính chung 11 tháng năm 2026, chỉ số sản xuất công nghiệp cả nước giảm 13,0% so với cùng kỳ năm trước.", IIP, None),
    ("Bình quân 11 tháng năm 2026, CPI tăng 4,44%.", CPI, True),
    ("Bình quân 11 tháng năm 2026, CPI tăng 3,12%.", CPI, False),
    ("Bình quân 11 tháng năm 2026, CPI tăng 4,3%.", CPI, None),                                      # lệch ít, để AI đọc
    ("Bình quân 11 tháng năm 2026, CPI tăng 4,4%.", CPI, True),                                       # làm tròn đúng
    ("Bình quân 11 tháng năm 2026, lạm phát cơ bản tăng 4,1%.", CPI, None),                           # cắt bớt
    ("Bình quân 11 tháng năm 2026, CPI tăng hơn 4%.", CPI, None),
    ("Bình quân 11 tháng năm 2026, CPI không tăng 4,44%.", CPI, None),
    ("CPI năm 2026 dự báo tăng 4,44%.", CPI, None),
))
def test_figures_are_compared_only_when_everything_matches(claim, passage, expected):
    found = khop_tin.same_figure(claim, passage, YEAR_END, "2026-12-03")
    assert (found and found[0]) == expected


def test_another_holder_of_a_shared_post_is_no_contradiction():
    claim = "Thủ tướng bổ nhiệm ông Lương Văn Bình làm Thứ trưởng Bộ Công Thương."
    assert khop_tin.shared_post(claim, "Trước đó, Thủ tướng bổ nhiệm ông Nguyễn Hữu An giữ chức Thứ trưởng Bộ Công thương.")
    assert khop_tin.shared_post(claim, "Lãnh đạo Bộ Công Thương gồm Bộ trưởng Lê Hải và 4 Thứ trưởng: Phan An, Lương Văn Bình.")
    assert not khop_tin.shared_post(claim, "Ông Lương Văn Bình không giữ chức Thứ trưởng Bộ Công Thương.")
    assert not khop_tin.shared_post(claim.replace("Công Thương", "Tài chính"), "Ông Lương Văn Bình giữ chức Thứ trưởng Bộ Công Thương.")
    assert not khop_tin.shared_post(claim, "Bà Lê Thị Hoa giữ chức Thứ trưởng Bộ Công Thương, thay ông Lương Văn Bình nghỉ hưu.")
    assert not khop_tin.shared_post("Ông Lương Văn Bình nhậm chức Phó Chủ tịch.", "Bà Lê Thị Hoa nhậm chức Phó Chủ tịch.")
    assert not khop_tin.shared_post("Quốc hội bầu ông Lương Văn Bình làm Chủ tịch nước.", "Quốc hội bầu ông Nguyễn Hữu An làm Chủ tịch nước.")


def test_year_in_a_law_name_is_not_a_quantity():
    assert not khop_tin.unmatched("Luật Đất đai 2026 có hiệu lực từ ngày 1/7/2027.", "Luật Đất đai (sửa đổi) có hiệu lực từ ngày 1/7/2027.")
    assert khop_tin.unmatched("Có 2026 người tham dự.", "Nhiều người tham dự.")


@pytest.mark.parametrize("claim,expected", (("Kim ngạch xuất khẩu của Việt Nam tháng 11/2026 đạt 65 tỷ USD.", True), ("GDP quý III năm 2026 tăng 8%.", True),
                                           ("GDP Hà Nội năm 2025 tăng 8%.", False), ("GDP Mỹ năm 2025 tăng 2%.", False), ("Kim ngạch xuất khẩu của Samsung năm 2025 đạt 54 tỷ USD.", False)))
def test_only_national_figures_belong_to_the_statistics_office(claim, expected):
    assert tham_dinh.national(claim) == expected


@pytest.mark.parametrize("passage,title,compared", (
    ("Bình quân 11 tháng năm 2026, CPI tăng 3,1%.", "CPI tháng 11 tăng nhẹ", True),
    ("Theo Cục Thống kê, bình quân 11 tháng năm 2026, CPI tăng 3,1%.", "Cục Thống kê công bố CPI tháng Mười Một", True),
    ("Bình quân 11 tháng năm 2026, CPI tăng 3,1%.", "CPI Hà Nội tháng 11 tăng nhẹ", False),
    ("Bình quân 11 tháng năm 2026, CPI tăng 3,1%.", "CPI Đồng Nai tháng 11 tăng nhẹ", False),
    ("Tại Hà Nội, giá cả ổn định. Bình quân 11 tháng năm 2026, CPI tăng 3,1%.", "", False),
    ("Kinh tế của Đồng Nai khởi sắc. Bình quân 11 tháng năm 2026, CPI tăng 3,1%.", "", False),
    ("Kinh tế Mỹ khởi sắc. Bình quân 11 tháng năm 2026, CPI tăng 3,1%.", "", False),
))
def test_figures_of_one_place_are_not_the_national_figure(passage, title, compared):
    assert bool(khop_tin.same_figure("Bình quân 11 tháng năm 2026, CPI tăng 4,44%.", passage, title, "2026-12-06")) == compared


@pytest.mark.parametrize("still,verdict", (("NEI", "NEI"), ("SUPPORTED", "NEI"), ("REFUTED", "REFUTED")))
def test_a_typing_slip_does_not_refute_the_claim(monkeypatch, still, verdict):
    """Đoạn chỉ trái với chữ gõ nhầm thì không bác bỏ. Trái với cả câu đã sửa thì vẫn bác bỏ."""
    from backend.app import kiem_tin
    items = [dict(host=h, url=h, title=t, date="2026-07-20", passage=t, verdict="REFUTED", number=None, probabilities=[.1, .8, .1], _read="", _second=[.1, .8, .1], similarity=.9)
             for h, t in (("a.vn", "Sao Biển vô địch Cúp Vàng 2026"), ("b.vn", "Sao Biển vô địch Cúp Vàng 2026 sau loạt luân lưu"))]
    seen = []
    monkeypatch.setattr(kiem_tin, "examine", lambda claim, *a: (seen.append(claim) or still, "", ""))
    monkeypatch.setattr(kiem_tin, "_settle", lambda *a: None)
    kiem_tin._typed(items, "Sao Biển vô định Cúp Vàng 2026", lambda *a: [.1, .8, .1])
    assert {i["verdict"] for i in items} == {verdict} and all("vô địch" in c for c in seen) and len(seen) == 2


def test_a_claim_without_a_slip_is_not_read_again(monkeypatch):
    from backend.app import kiem_tin
    items = [dict(host=h, url=h, title="", date=None, passage="Sao Biển vô địch Cúp Vàng 2026", verdict="REFUTED", number=None) for h in ("a.vn", "b.vn")]
    kiem_tin._typed(items, "Mặt Trời vô địch Cúp Vàng 2026", lambda *a: pytest.fail("không được đọc lại"))
    assert all(i["verdict"] == "REFUTED" for i in items)


@pytest.mark.parametrize("text,month", (("CPI tháng Tám tăng nhẹ.", {8}), ("Tình hình tháng tám và 8 tháng năm 2026", {8}), ("Tháng Mười Một đạt 65 tỷ USD.", {11}), ("Ngày 5 tháng Tám năm 2026", {8}),
                                        ("Trong 8 tháng năm 2026", set()), ("Tám tháng năm 2026", set()), ("Mỗi tháng ba lần", set()), ("Tháng ba người dân góp quỹ", set())))
def test_month_names_written_in_words(text, month):
    assert khop_tin.months(text)[0] == month and len(khop_tin.month_digits(text)) == len(text)


def test_a_tournament_name_is_not_a_claim_about_the_winner():
    told = "Giải diễn ra từ ngày 16 đến 29/7 tại Gia Lai với 12 đội."
    assert not khop_tin.undecided("Vòng chung kết Giải bóng đá Vô địch U17 Quốc gia 2026 diễn ra tại Gia Lai.", told)
    assert khop_tin.undecided("Đội Sao Biển vô địch vòng chung kết U17 Quốc gia 2026.", told)


COUNTED = "2026-10-03"
EXPORT = "Kim ngạch xuất khẩu hàng hóa của Việt Nam 9 tháng năm 2026 đạt 434,3 tỷ USD."
PARTS = ("Tính chung chín tháng năm 2026, kim ngạch xuất khẩu hàng hóa đạt 434,30 tỷ USD, tăng 24,5% so với cùng kỳ năm trước. Trong đó, khu vực kinh tế trong nước đạt 83,89 tỷ USD, "
         "tăng 7,5%; khu vực có vốn đầu tư nước ngoài (kể cả dầu thô) đạt 350,41 tỷ USD, tăng 29,4%.")
JOBS = ("Tỷ lệ thất nghiệp trong độ tuổi lao động chín tháng năm 2026 là 2,22%, tương đương so với cùng kỳ năm trước, trong đó khu vực thành thị là 2,55%, khu vực nông thôn là 1,99%.")


@pytest.mark.parametrize("claim, passage", [
    (EXPORT, "Kim ngạch xuất khẩu dịch vụ chín tháng năm 2026 ước đạt 26,10 tỷ USD, tăng 18,5% so với cùng kỳ năm trước."),
    (EXPORT, "Về sử dụng GDP chín tháng năm 2026, xuất khẩu hàng hóa và dịch vụ đạt 460,4 tỷ USD."),
    (EXPORT, "Kim ngạch xuất khẩu hàng hóa 9 tháng năm 2026 đạt 120 tỷ USD sang thị trường Hoa Kỳ."),
    ("Kim ngạch xuất khẩu 9 tháng năm 2026 tăng 24,5% so với cùng kỳ năm trước.", "Chỉ số giá xuất khẩu hàng hóa chín tháng năm 2026 tăng 2,38% so với cùng kỳ năm trước."),
    ("CPI tháng 9/2026 tăng 5,08% so với cùng kỳ năm trước.", "CPI tháng 9/2026 tăng 5,6% so với cùng kỳ năm trước ở khu vực thành thị."),
    ("GDP năm 2026 tăng 9,2%.", "Trong quý đầu năm 2026, GDP tăng 8,15%."),
])
def test_figure_of_another_quantity_never_decides(claim, passage):
    assert khop_tin.same_figure(claim, passage, "", COUNTED) is None


@pytest.mark.parametrize("claim, passage, holds", [
    (EXPORT, PARTS, True),
    (EXPORT.replace("434,3", "350,4"), PARTS, False),
    ("Tỷ lệ thất nghiệp khu vực thành thị 9 tháng năm 2026 là 2,55%.", JOBS, True),
    ("Tỷ lệ thất nghiệp khu vực nông thôn 9 tháng năm 2026 là 2,55%.", JOBS, False),
    ("Tỷ lệ thất nghiệp 9 tháng năm 2026 là 2,55%.", JOBS, False),
])
def test_figure_is_read_with_its_scope(claim, passage, holds):
    assert khop_tin.same_figure(claim, passage, "", COUNTED)[0] is holds


def test_the_whole_does_not_refute_a_part():
    ours = "Kim ngạch xuất khẩu khu vực có vốn đầu tư nước ngoài 9 tháng năm 2026 tăng 29,4% so với cùng kỳ năm trước."
    assert khop_tin.scoped_out(ours, PARTS) and khop_tin.refigured(ours, PARTS) is None
    assert khop_tin.scoped_out("Tỷ lệ thất nghiệp khu vực thành thị 9 tháng năm 2026 là 2,55%.", "Tỷ lệ thất nghiệp 9 tháng năm 2026 là 2,22%.")
    assert not khop_tin.scoped_out("Kim ngạch xuất khẩu 9 tháng năm 2026 tăng 12% so với cùng kỳ năm trước.", PARTS)


def test_a_part_does_not_speak_for_the_whole():
    ours = "CPI tháng 9/2026 tăng 5,08% so với cùng kỳ năm trước."
    assert khop_tin.part_only(ours, "CPI tháng 9/2026 tăng 5,6% so với cùng kỳ năm trước ở khu vực thành thị.")
    assert khop_tin.part_only("GDP năm 2026 của Việt Nam tăng 9,2%.", "ADB: GDP Việt Nam năm 2026 tăng 7,1%.")
    assert not khop_tin.part_only(ours, "CPI tháng 9/2026 tăng 5,08% so với cùng kỳ năm trước, trong đó khu vực thành thị tăng 5,6%.")
    assert not khop_tin.part_only("Tỷ lệ thất nghiệp khu vực thành thị 9 tháng năm 2026 là 2,55%.", JOBS)


@pytest.mark.parametrize("host, claim, ours", [
    ("baoquocte.vn", "Bộ Ngoại giao Kazakhstan thông báo mở lại đại sứ quán.", False),
    ("baoquocte.vn", "Bộ Ngoại giao Việt Nam thông báo mở lại đại sứ quán.", True),
    ("chinhphu.vn", "Thủ tướng Modi thăm chính thức Nga.", False),
    ("chinhphu.vn", "Thủ tướng Lý Cường công bố gói kích cầu.", False),
    ("chinhphu.vn", "Thủ tướng Chính phủ Lê Minh Hưng bổ nhiệm Thứ trưởng Bộ Y tế.", True),
    ("chinhphu.vn", "Thủ tướng cho biết xuất khẩu của doanh nghiệp Sao Mai tăng 40%.", False),
    ("moh.gov.vn", "Bộ Y tế bị một công ty kiện vì ban hành quy định mới.", False),
    ("moet.gov.vn", "Bộ Giáo dục và Đào tạo ban hành quy chế thi.", True),
    ("sbv.gov.vn", "Ngân hàng Nhà nước giảm lãi suất điều hành.", True),
])
def test_authority_needs_our_own_body_as_the_actor(host, claim, ours):
    assert nguon_tin.authority(nguon_tin.publisher(host), claim, khop_tin.ABROAD) is ours


@pytest.mark.parametrize("first, second, lead", [
    ("vov.vn", "vtcnews.vn", ("", "")),
    ("cand.vn", "bocongan.gov.vn", ("", "")),
    ("tuoitre.vn", "dantri.com.vn", ("Công ty Sao Mai thông báo đã xong. ", "Đại diện Công ty Sao Mai cho biết đã xong. ")),
])
def test_same_owner_or_same_teller_is_not_two_reports(first, second, lead):
    pages = []
    for n, (host, start) in enumerate(((first, lead[0]), (second, lead[1]))):
        text = start + " ".join(f"chữ{n}x{i} ý{n}y{i}" for i in range(90)) + "."
        pages.append(dict(url=f"https://{host}/{n}", host=host, passage=text[-300:], _origin=nguon_tin.origin(text, host)))
    assert nguon_tin.relation(*pages)[0] in ("DEPENDENT", "LIKELY_DEPENDENT")


def test_eleven_is_not_ten_and_a_few():
    assert khop_tin.months("Tháng Mười một số doanh nghiệp mở cửa lại.")[0] == {10}
    assert khop_tin.months("Tháng Mười một tăng 3%.")[0] == {11}


URBAN = "CPI tháng 11/2026 tăng 3,95%{} so với cùng kỳ năm trước{}."


@pytest.mark.parametrize("passage", (
    URBAN.format(" (khu vực thành thị)", ""), URBAN.format("", ", tính riêng khu vực thành thị"), URBAN.format("", " – phần của khu vực nông thôn"),
    URBAN.format("", ", theo Ngân hàng Thế giới"), URBAN.format("", ", chỉ tính nhóm lương thực")))
def test_scope_written_after_the_number_still_limits_it(passage):
    for claim in ("CPI tháng 11/2026 tăng 3,14% so với cùng kỳ năm trước.", "CPI tháng 11/2026 tăng 3,95% so với cùng kỳ năm trước."):
        assert khop_tin.same_figure(claim, passage) is None and khop_tin.part_only(claim, passage)


def test_plain_notes_after_the_number_do_not_limit_it():
    claim = "CPI tháng 11/2026 tăng 3,14% so với cùng kỳ năm trước."
    for tail in (", mức cao nhất từ đầu năm", ", theo Cục Thống kê", ", trong đó giá lương thực tăng mạnh"):
        assert khop_tin.same_figure(claim, claim[:-1] + tail + ".")[0] is True
    assert khop_tin.same_figure(claim, claim, "CPI khu vực thành thị tháng 11/2026") is None


def test_each_area_keeps_its_own_number():
    text = ("Tỷ lệ thiếu việc làm chín tháng năm 2026 là 1,53%; trong đó tỷ lệ thiếu việc làm khu vực thành thị là 1,05%; khu vực nông thôn là 1,86%.")
    assert khop_tin.same_figure("Tỷ lệ thiếu việc làm khu vực nông thôn 9 tháng năm 2026 là 1,05%.", text)[0] is False
    assert khop_tin.same_figure("Tỷ lệ thiếu việc làm khu vực thành thị 9 tháng năm 2026 là 1,05%.", text)[0] is True


def test_whole_index_does_not_refute_one_sector():
    assert khop_tin.scoped_out("Chỉ số sản xuất ngành khai khoáng 9 tháng năm 2026 tăng 8,0% so với cùng kỳ năm trước.",
                               "9 tháng năm 2026, chỉ số sản xuất công nghiệp (IIP) ước tăng 12,3% so với cùng kỳ năm trước.")


@pytest.mark.parametrize("host,claim,ours", (
    ("baochinhphu.vn", "Phó Thủ tướng Hà Lập Phong hội đàm với Bộ trưởng Tài chính Mỹ.", False),
    ("baoquocte.vn", "Bộ Ngoại giao và Thương mại Úc thông báo đóng cửa đại sứ quán.", False),
    ("baochinhphu.vn", "Chính phủ lâm thời Syria thông báo bầu cử sớm.", False),
    ("qdnd.vn", "Bộ Quốc phòng nước này thông báo bắn thử tên lửa.", False),
    ("baochinhphu.vn", "Phó Thủ tướng Nguyễn Hoà Bình yêu cầu rà soát quy hoạch.", True),
    ("baochinhphu.vn", "Thủ tướng đã ký công điện về bão số 3.", True),
    ("quochoi.vn", "Quốc hội Khóa XVI thông qua 38 luật.", True),
    ("sbv.gov.vn", "Ngân hàng Nhà nước điều chỉnh tỷ giá với đồng đô la Mỹ.", True)))
def test_foreign_bodies_are_not_our_authority(host, claim, ours):
    assert nguon_tin.authority(nguon_tin.publisher(host), claim, khop_tin.ABROAD) is ours


@pytest.mark.parametrize("first,second,shared", (
    ("Ông Lâm Khải Vỹ, giám đốc nhà máy, cho biết", "Theo lời ông Lâm Khải Vỹ,", True),
    ("Công ty Sao Khuê cho biết", "Công ty Cổ phần Sao Khuê vừa thông báo", True),
    ("Sở Y tế Hà Nội thông báo", "Sở Y tế Đồng Nai thông báo", False)))
def test_same_speaker_is_one_origin(first, second, shared):
    body = lambda n: " ".join(f"chữ{n}{i}" for i in range(120))
    rows = [dict(url=f"https://{h}/1", host=h, passage=f"Đoạn {n}", _origin=nguon_tin.origin(f"{lead} dây chuyền đã chạy. {body(n)}", h))
            for n, (h, lead) in enumerate((("tuoitre.vn", first), ("dantri.com.vn", second)))]
    assert (nguon_tin.relation(*rows)[0] == "LIKELY_DEPENDENT") is shared


def test_two_awards_are_two_ideas():
    from backend.app.tach_y import ideas
    assert ideas("Nobel Văn học 2026 được trao cho Anne Carson và Nobel Hòa bình 2026 được trao cho Navi Pillay.") == [
        "Nobel Văn học 2026 được trao cho Anne Carson.", "Nobel Hòa bình 2026 được trao cho Navi Pillay."]
    assert len(ideas("Mỹ tạo cơ hội cho Nga và Trung Quốc gây ảnh hưởng ở châu Âu.")) == 1


def test_one_lost_connection_does_not_drop_a_site(monkeypatch):
    import asyncio
    from backend.app import bao_truc_tuyen as web
    calls = []

    class Http:
        async def get(self, url):
            calls.append(url)
            if len(calls) == 1:
                raise web.httpx.ConnectError("x")
            return web.httpx.Response(200, text="User-agent: *\nDisallow: /cam", headers={"content-type": "text/plain"})

    monkeypatch.setattr(web, "_robots", {})
    monkeypatch.setattr(web, "_down", {})
    monkeypatch.setattr(web, "PAUSES", (.001, 0))
    assert asyncio.run(web.permitted("https://www.nso.gov.vn/a", Http())) and not web._down
