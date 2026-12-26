"""H-32. Ghi M03/so_lieu_nso.json từ các số đã đọc trên trang Cục Thống kê (nso.gov.vn) ngày 26/12/2026.

Mỗi dòng: chỉ tiêu, năm, giá trị, đơn vị, trang, ghi chú, còn hiệu lực. Chỉ ghi số đọc được trên trang gốc.
Năm hoặc chỉ tiêu không đọc được thì để trống, không suy ra.
"""
import json
from pathlib import Path

ROOT = "https://www.nso.gov.vn/"
SOURCES = {
    "2019": ("Thông cáo kinh tế - xã hội năm 2019", "du-lieu-va-so-lieu-thong-ke/2019/12/thong-cao-bao-chi-ve-tinh-hinh-kinh-te-xa-hoi-quy-iv-va-nam-2019/"),
    "2019en": ("Socio-economic situation 2019", "en/data-and-statistics/2020/01/socio-economic-situation-in-the-fourth-quarter-and-the-whole-year-2019/"),
    "TDT": ("Kết quả Tổng điều tra dân số và nhà ở 2019", "du-lieu-va-so-lieu-thong-ke/2019/12/thong-cao-bao-chi-ket-qua-tong-dieu-tra-dan-so-va-nha-o-nam-2019/"),
    "2020en": ("Socio-economic situation 2020", "en/data-and-statistics/2021/01/socio-economic-situation-in-the-fourth-quarter-and-the-whole-year-2020/"),
    "GIA2020": ("Thông cáo giá năm 2020", "du-lieu-va-so-lieu-thong-ke/2020/12/thong-cao-bao-chi-ve-tinh-hinh-gia-thang-12-quy-iv-va-nam-2020/"),
    "2021en": ("Socio-economic situation 2021", "en/data-and-statistics/2022/01/socio-economic-situation-in-the-fourth-quarter-and-2021/"),
    "2022": ("Thông cáo kinh tế - xã hội năm 2022", "tin-tuc-thong-ke/2022/12/thong-cao-bao-chi-ve-tinh-hinh-kinh-te-xa-hoi-quy-iv-va-nam-2022/"),
    "2022en": ("Socio-economic situation 2022", "en/data-and-statistics/2023/01/socio-economic-situation-in-the-fourth-quarter-and-2022/"),
    "2023": ("Thông cáo kinh tế - xã hội năm 2023", "tin-tuc-thong-ke/2023/12/thong-cao-bao-chi-ve-tinh-hinh-kinh-te-xa-hoi-quy-iv-va-nam-2023/"),
    "2024": ("Báo cáo kinh tế - xã hội năm 2024", "du-lieu-va-so-lieu-thong-ke/2025/01/bao-cao-tinh-hinh-kinh-te-xa-hoi-quy-iv-va-nam-2024/"),
}
POP, RATE, URBAN, LIFE = "SP.POP.TOTL", "SP.POP.GROW", "SP.URB.TOTL.IN.ZS", "SP.DYN.LE00.IN"
CPI, GROWTH, GDP = "FP.CPI.TOTL.ZG", "NY.GDP.MKTP.KD.ZG", "NY.GDP.MKTP.CD"
AVERAGE, CENSUS = "dân số trung bình, ước tính cuối năm", "Tổng điều tra ngày 1/4/2019"
FIRST, REVISED = "ước tính công bố cuối năm, sau đó được điều chỉnh", "số đã điều chỉnh, công bố đầu năm 2025"
ROWS = [
    (POP, 2019, "96.48", "triệu người", "2019", AVERAGE, True), (POP, 2019, "96.208984", "triệu người", "TDT", CENSUS, False),
    (POP, 2020, "97.58", "triệu người", "2020en", AVERAGE, True), (POP, 2021, "98.51", "triệu người", "2021en", AVERAGE, True),
    (POP, 2022, "99.46", "triệu người", "2022", AVERAGE, True), (POP, 2023, "100.3", "triệu người", "2023", AVERAGE, True),
    (POP, 2024, "101.3", "triệu người", "2024", AVERAGE, True),
    (RATE, 2020, "1.14", "%", "2020en", "", True), (RATE, 2022, "0.97", "%", "2022", "", True),
    (RATE, 2023, "0.84", "%", "2023", "", True), (RATE, 2024, "1.03", "%", "2024", "", True),
    (URBAN, 2019, "34.7", "%", "2019", "ước tính cuối năm", True), (URBAN, 2019, "34.4", "%", "TDT", CENSUS, False),
    (URBAN, 2020, "36.8", "%", "2020en", "", True), (URBAN, 2022, "37.3", "%", "2022", "", True), (URBAN, 2023, "38.1", "%", "2023", "", True),
    (LIFE, 2019, "73.6", "tuổi", "TDT", CENSUS, True), (LIFE, 2022, "73.6", "tuổi", "2022", "", True), (LIFE, 2023, "73.7", "tuổi", "2023", "", True),
    (CPI, 2019, "2.79", "%", "2019en", "", True), (CPI, 2020, "3.23", "%", "GIA2020", "", True), (CPI, 2021, "1.84", "%", "2021en", "", True),
    (CPI, 2022, "3.15", "%", "2022", "", True), (CPI, 2023, "3.25", "%", "2023", "", True), (CPI, 2024, "3.63", "%", "2024", "", True),
    (GROWTH, 2019, "7.36", "%", "2024", REVISED, True), (GROWTH, 2019, "7.02", "%", "2019", FIRST, False),
    (GROWTH, 2020, "2.87", "%", "2024", REVISED, True), (GROWTH, 2020, "2.91", "%", "2020en", FIRST, False),
    (GROWTH, 2021, "2.55", "%", "2024", REVISED, True), (GROWTH, 2021, "2.58", "%", "2021en", FIRST, False),
    (GROWTH, 2022, "8.54", "%", "2024", REVISED, True), (GROWTH, 2022, "8.02", "%", "2022", FIRST, False),
    (GROWTH, 2023, "5.07", "%", "2024", REVISED, True), (GROWTH, 2023, "5.05", "%", "2023", FIRST, False),
    (GROWTH, 2024, "7.09", "%", "2024", "ước tính công bố đầu năm 2025", True),
    (GDP, 2022, "409", "tỷ USD", "2022en", "", True), (GDP, 2023, "430", "tỷ USD", "2023", "", True), (GDP, 2024, "476.3", "tỷ USD", "2024", "", True),
]

if __name__ == "__main__":
    table = dict(publisher="Cục Thống kê (nso.gov.vn)", read_on="2026-12-26",
                 sources={k: dict(title=t, url=ROOT + u) for k, (t, u) in SOURCES.items()},
                 rows=[dict(zip(("code", "year", "value", "unit", "source", "note", "current"), r, strict=True)) for r in ROWS])
    Path(__file__).with_name("so_lieu_nso.json").write_text(json.dumps(table, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
