"""Số liệu World Bank và Cục Thống kê. Truy hồi theo chỉ tiêu, năm và phạm vi, tách khỏi dự đoán NLI.

H-32: hai cơ quan công bố số khác nhau cho cùng chỉ tiêu. Câu chỉ bị bác bỏ khi không khớp nguồn nào.
Khi hai nguồn đứng hai phía của ngưỡng trong câu thì không kết luận.
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata

import httpx

from . import so_sanh
from .truy_hoi import rankings

FILE = Path(__file__).resolve().parents[2] / "M03" / "so_lieu_vn.json"
PIN = "52a5be74f07528d03e681e1b81600354ab79b6f3b5e33fca51336b43916d708a"
NSO_FILE = FILE.with_name("so_lieu_nso.json")
NSO_PIN = "63060d9f6203e8312bf7ac09cecfebbef38c139f4e292cfefa48f2b4303cf5d8"
API = "https://api.worldbank.org/v2/country/VNM/indicator/{code}?format=json&date=2019:2024"
YEARS = tuple(range(2019, 2025))
POP, GROWTH, CPI, LIFE = "SP.POP.TOTL", "NY.GDP.MKTP.KD.ZG", "FP.CPI.TOTL.ZG", "SP.DYN.LE00.IN"
GDP, URBAN, POP_RATE, LAND = "NY.GDP.MKTP.CD", "SP.URB.TOTL.IN.ZS", "SP.POP.GROW", "AG.LND.TOTL.K2"
METRICS = {
    POP: ("Dân số", "người"), GROWTH: ("Tăng trưởng GDP thực", "%"),
    CPI: ("Lạm phát theo chỉ số giá tiêu dùng", "%"), LIFE: ("Tuổi thọ trung bình khi sinh", "năm"),
    GDP: ("GDP theo giá hiện hành", "USD"), URBAN: ("Tỷ lệ dân số thành thị", "%"),
    POP_RATE: ("Tốc độ tăng dân số", "%"), LAND: ("Diện tích đất liền", "km²"),
}
UNITS = {POP: {"người":1, "triệu người":10**6, "nghìn người":1000},
         LIFE: {"năm":1, "tuổi":1}, GDP: {"usd":1, "tỷ usd":10**9, "triệu usd":10**6},
         LAND: {"km2":1, "km²":1, "ki lô mét vuông":1}}
YEARMATCH = re.compile(r"\b(?:19|20)\d{2}\b(?!\s*(?:usd|km|người|%|\.\d))")
VN = re.compile(r"\b(?:việt nam|việt-nam|vn|nước ta)\b")
_AMOUNT = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?"
_UNIT = r"(?:nghìn |triệu )?người|(?:triệu |tỷ )?usd|km[²2]|ki lô mét vuông|tuổi|năm|%"
NUMBER = re.compile(rf"(?<![\w.,])(?P<num>{_AMOUNT})\s*(?P<unit>{_UNIT})(?!\w)")
# "từ 7 đến 8%", "95-98 triệu người", "từ 7% đến 8%".
RANGE = re.compile(rf"(?<![\w.,])(?:(?:nằm )?(?:trong khoảng|khoảng|giữa)\s+)?(?:từ\s+)?(?P<low>{_AMOUNT})\s*(?P<first>{_UNIT})?"
                   rf"\s*(?:-|–|đến|tới|và)\s*(?P<high>{_AMOUNT})\s*(?P<unit>{_UNIT})(?!\w)")
# Cách viết khác của cùng một đơn vị.
SAME = ((r"tỉ\b", "tỷ"), (r"phần trăm\b", "%"), (r"\bđô[ -]?la(?: mỹ)?\b", "usd"), (r"\bngàn\b", "nghìn"),
        (r"(?<=\d) ?(nghìn |triệu )(?:người )?dân\b", r" \1người"), (r"(?<=\d) người dân\b", " người"),
        (r"\b(dân số\b.*\d) ?(triệu|nghìn)(?=\s*(?:[.!]|$))", r"\1 \2 người"))
SIGN = re.compile(r"(?<!không )(?<!chưa )(?<!phải )tăng trưởng (?:(?:gdp|kinh tế)(?: thực)? )?(?:là |ở mức )?(âm|dương)(?!\w)")
SAID_BY = ((re.compile(r"\btheo (?:số liệu (?:của|từ) |thống kê (?:của |từ )?|báo cáo của )?(?:ngân hàng thế giới|world bank|wb)\b(?:\s*\((?:wb|world bank)\))?"), "World Bank"),
           (re.compile(r"\btheo (?:số liệu (?:của|từ) |thống kê (?:của |từ )?|báo cáo của )?(?:tổng cục thống kê|cục thống kê|gso|nso)\b"), "Cục Thống kê"))
# Chỉ chấp nhận đối chiếu con số khi phần còn lại có cấu trúc đơn nghĩa.
FILLER = re.compile(r"\b(?:của|là|tại|ở|đạt|mức|mốc|ngưỡng|con số|có|vào|trong|năm|người|với|được|ghi nhận|"
                    r"tổng cộng|cả nước|ước tính|ước đạt|đã|bằng|tỷ lệ|tốc độ|chỉ|lên|tới|đến)\b")
ALIASES = {
    LIFE: r"tuổi thọ(?: (?:trung bình|bình quân))?(?: khi sinh)?",
    URBAN: r"(?:dân số|dân cư) (?:thành thị|đô thị)",
    POP_RATE: r"(?:tăng trưởng|gia tăng|tăng) dân số|dân số (?:tăng trưởng|tăng)",
    POP: r"(?:tổng )?dân số",
    LAND: r"diện tích đất liền",
    GROWTH: r"(?:tăng trưởng|tăng) (?:gdp|tổng sản phẩm trong nước)(?: thực)?|gdp (?:thực )?(?:tăng trưởng|tăng)|(?:tăng trưởng|tăng) kinh tế|(?:nền )?kinh tế (?:tăng trưởng|tăng)",
    GDP: r"(?:quy mô )?(?:gdp|tổng sản phẩm trong nước)(?: (?:danh nghĩa|theo giá hiện hành))?",
    CPI: r"lạm phát(?: (?:bình quân|trung bình))?(?: theo (?:cpi|chỉ số giá tiêu dùng))?|(?:cpi|chỉ số giá tiêu dùng)(?: \(cpi\))?(?: (?:bình quân|trung bình))? tăng",
}


def local_data():
    raw = FILE.read_bytes()
    if sha256(raw).hexdigest() != PIN:
        raise ValueError("Kho số liệu đã thay đổi. Hãy kiểm tra phiên bản trước khi chạy.")
    data = json.loads(raw, parse_float=Decimal, parse_int=Decimal)
    return {k:dict(zip(YEARS, data["series"][k], strict=True)) for k in METRICS}, data["updated"]


def current(code):
    """URL cố định, không đưa văn bản người dùng, cookie hay khóa ra mạng."""
    if code not in METRICS:
        raise ValueError("Chỉ tiêu không thuộc danh mục.")
    with httpx.stream("GET", API.format(code=code), timeout=6.0, follow_redirects=False,
                      trust_env=False, headers={"Accept":"application/json","Accept-Encoding":"identity"}) as response:
        if response.status_code != 200 or response.headers.get("content-encoding","identity") != "identity":
            raise ValueError("Phản hồi nguồn không hợp lệ.")
        buf = bytearray()
        for chunk in response.iter_raw():
            buf.extend(chunk)
            if len(buf)>120_000:
                raise ValueError("Phản hồi quá lớn.")
    data = json.loads(buf, parse_float=Decimal, parse_int=Decimal)
    if not isinstance(data,list) or len(data)!=2 or not isinstance(data[0],dict) or not isinstance(data[1],list):
        raise ValueError("Thiếu thông tin nguồn.")
    stamp = date.fromisoformat(data[0]["lastupdated"])
    if str(data[0]["sourceid"]) != "2" or stamp > date.today():
        raise ValueError("Phiên bản nguồn không hợp lệ.")
    values = {}
    for item in data[1]:
        if not isinstance(item,dict) or item["indicator"]["id"] != code or item["countryiso3code"]!="VNM":
            raise ValueError("Sai chỉ tiêu hoặc quốc gia.")
        if str(item["date"]) not in {str(year) for year in YEARS}:
            raise ValueError("Năm quan sát không hợp lệ.")
        y = int(item["date"])
        v = item["value"]
        if (y not in YEARS or y in values or not isinstance(v,Decimal) or not v.is_finite()
                or v.adjusted()>15 or v.as_tuple().exponent < -30 or
                (code not in (CPI, GROWTH, POP_RATE) and v<0)):
            raise ValueError("Số liệu trực tuyến không hợp lệ.")
        values[y] = v
    if set(values)!=set(YEARS):
        raise ValueError("Thiếu năm quan sát.")
    return values, stamp.isoformat()


def display(value):
    v = format(value, ",f")
    if "." in v:
        v = v.rstrip("0").rstrip(".")
    return v.translate(str.maketrans({",":".",".":","}))


def official():
    """Số của Cục Thống kê theo (chỉ tiêu, năm). Bảng ghi tay từ trang gốc, có liên kết từng dòng."""
    raw = NSO_FILE.read_bytes()
    if sha256(raw).hexdigest() != NSO_PIN:
        raise ValueError("Bảng số Cục Thống kê đã thay đổi. Hãy kiểm tra trước khi chạy.")
    table = json.loads(raw)
    found = {}
    for row in table["rows"]:
        name = METRICS[row["code"]][0]
        value = Decimal(row["value"])
        source = table["sources"][row["source"]]
        note = f" ({row['note']})" if row["note"] else ""
        found.setdefault((row["code"], row["year"]), []).append(Figure(
            "Cục Thống kê", value * UNITS.get(row["code"], {"%": 1})[row["unit"].lower()], row["current"], row["note"],
            dict(title=f"Cục Thống kê · {source['title']}", url=source["url"], origin="OFFLINE", date="", license="",
                 passage=f"{name} của Việt Nam năm {row['year']} theo Cục Thống kê là {display(value)}{'' if row['unit'] == '%' else ' '}{row['unit']}{note}.")))
    return found


@dataclass(frozen=True)
class Figure:
    """Một con số đã công bố, tính theo đơn vị gốc của chỉ tiêu."""
    source: str
    value: Decimal
    current: bool
    note: str
    evidence: dict


@dataclass(frozen=True)
class Proposition:
    code: str
    year: int
    number: Decimal
    unit: str
    multiplier: int
    relation: str
    high: Decimal | None = None
    phrase: str = ""
    source: str = ""

    def holds(self, raw):
        """True, False, hoặc None khi con số quá sát mức nêu trong câu."""
        value = raw / self.multiplier
        if self.relation not in ("eq", "ne", "about"):
            return so_sanh.holds(self.relation, self.number, value, self.high)
        step = Decimal(1).scaleb(self.number.as_tuple().exponent)
        same = value.quantize(step, rounding=ROUND_HALF_UP) == self.number
        # Bỏ bớt chữ số cuối, như 97,17 viết thành 97,1, chỉ nhận khi lệch không quá 0,5%.
        same |= value.quantize(step, rounding=ROUND_DOWN) == self.number and abs(value - self.number) <= abs(value) / 200
        if self.relation == "about":
            return same or so_sanh.holds("about", self.number, value)
        return same == (self.relation == "eq")

    def shown(self, raw):
        unit = self.unit.replace("usd", "USD").replace("km2", "km²")
        value = (raw / self.multiplier).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
        return f"{display(value)}{'' if unit == '%' else ' '}{unit}"

    def verify(self, figures):
        """(nhãn, lý do, số quyết định, các số còn lại). figures xếp World Bank trước."""
        name = METRICS[self.code][0]
        pool = [f for f in figures if not self.source or f.source == self.source]
        if not pool:
            return ("NEI", f"Câu dẫn số của {self.source} nhưng bảng trên máy chưa có {name[0].lower() + name[1:]} năm {self.year} "
                    "của nguồn này. Số bên dưới của nguồn khác chỉ để tham khảo.", figures[0], figures[1:])
        answers = [self.holds(f.value) for f in pool]
        exact = self.relation in ("eq", "about", "near")
        # Câu nêu một con số thì khớp một công bố là đủ. Câu nêu ngưỡng thì các số còn hiệu lực phải cùng phía.
        weigh = answers if exact else [a for f, a in zip(pool, answers) if f.current]
        if exact and True in weigh:
            ok = True
        else:
            ok = weigh[0] if len(set(weigh)) == 1 else None
        chosen = next((f for f, a in zip(pool, answers) if a is ok and (f.current or exact)), pool[0])
        rest = [f for f in figures if f is not chosen]
        by = {}
        for f in (chosen, *rest):
            by.setdefault(f.source, []).append(self.shown(f.value) + (f" ({f.note})" if f.note else ""))
        told = "; ".join(f"{source} ghi " + " và ".join(items) for source, items in by.items())
        start = f"{name} của Việt Nam năm {self.year}: {told}. "
        if ok is None:
            split = {True, False} <= set(weigh)
            why = (f"Hai nguồn chính thức đứng hai phía của mức “{self.phrase}” nên hệ thống không kết luận." if split else
                   f"Con số quá sát mức “{self.phrase}” để kết luận.")
            return "NEI", start + why, chosen, rest
        if ok:
            others = [f for f, a in zip(pool, answers) if a is False]
            whole = not exact and len({f.source for f in pool}) > 1
            why = f"Câu nêu “{self.phrase}”, " + ("đúng với số của cả hai nguồn." if whole else f"khớp với số của {chosen.source}.") + (
                " Các số khác do cách tính hoặc thời điểm công bố khác nhau." if others else "")
            return "SUPPORTED", start + why, chosen, rest
        return "REFUTED", start + f"Câu nêu “{self.phrase}”, không khớp " + (
            "nguồn nào." if len({f.source for f in pool}) > 1 else f"số của {chosen.source}."), chosen, rest

    def compare(self, raw):
        label, reason, *_ = self.verify([Figure("World Bank", raw, True, "", {})])
        return label, reason


def amount(text, unit):
    """Giá trị của số viết kiểu Việt Nam. None khi dấu chấm có thể hiểu hai cách, như 97.174 triệu người."""
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", text):
        if text.count(".") == 1 and unit in ("triệu người", "tỷ usd", "%", "tuổi", "năm"):
            return None
        text = text.replace(".", "")
    return Decimal(text.replace(",", ".")) if len(text) <= 21 else None


def parse(text):
    value = unicodedata.normalize("NFC",text).casefold()
    value = re.sub(r"\s+"," ",value).strip()
    for pattern, word in SAME:
        value = re.sub(pattern, word, value)
    if "?" in value or "？" in value:
        return None,"Hãy nhập một nhận định thay vì câu hỏi."
    if not VN.search(value):
        return None,"Cần câu nêu rõ Việt Nam. Kho hiện chỉ có số liệu cấp quốc gia."
    years = YEARMATCH.findall(value)
    if len(years)!=1 or int(years[0]) not in YEARS:
        return None,"Cần một năm cụ thể trong giai đoạn 2019–2024."
    source = ""
    for pattern, name in SAID_BY:
        if pattern.search(value):
            source, value = name, pattern.sub(" ", value)
    clean = VN.sub(" ",re.sub(r"(?:\b(?:vào |trong )?năm\s+)?\b"+years[0]+r"\b[,]?", " ",value))
    clean = re.sub(r"\s+"," ",clean)
    if (sign := SIGN.search(clean)) and not NUMBER.search(clean):
        # "Tăng trưởng âm" là so với mức 0.
        clean = clean[:sign.start(1)] + ("dưới" if sign[1] == "âm" else "trên") + " 0%" + clean[sign.end(1):]
    ranges, match = list(RANGE.finditer(clean)), list(NUMBER.finditer(clean))
    span = ranges[0] if len(ranges) == 1 and all(ranges[0].start() <= m.start() < ranges[0].end() for m in match) else None
    if not span and len(match)!=1:
        return None,"Cần đúng một giá trị có đơn vị rõ ràng, chẳng hạn 7,04% hoặc 101 triệu người."
    m = span or match[0]
    unit = m["unit"]
    if re.search(r"[-−+]\s*$",clean[:m.start()]) or span and m["first"] not in (None, unit):
        return None,"Chưa hỗ trợ giá trị có dấu hoặc khoảng giá trị khác đơn vị."
    start, end, relation, high = m.start(), m.end(), "range" if span else "eq", None
    if cue := so_sanh.cue_before(clean[:start]):
        if span:
            return None,"Giới hạn so sánh chưa rõ."
        relation, start, _ = cue
    if after := so_sanh.cue_after(clean[end:]):
        if relation != "eq":
            return None,"Giới hạn so sánh chưa rõ."
        relation, end = after[0], end + after[1]
    phrase = f"tăng trưởng {sign[1]}" if sign and m["num"] == "0" else clean[start:end].strip().replace("usd", "USD")
    # Gỡ phụ từ chỉ vị trí sau khi đã nhận diện chủ thể quốc gia.
    body = (clean[:start]+" "+clean[end:]).strip(" ,.!?;:")
    body = re.sub(r"\b(?:của|tại|ở)\b"," ",body)
    body = re.sub(r"\s+"," ",body).strip()
    if body == "có" and "người" in unit:
        body = "dân số"  # "Năm 2019, Việt Nam có hơn 97 triệu dân"
    for code, pattern in ALIASES.items():
        subject = re.search(r"\b(?:"+pattern+r")\b",body)
        if subject:
            break
    else:
        return None,"Chưa có chỉ tiêu phù hợp trong kho số liệu."
    scale = UNITS.get(code,{"%":1}).get(unit)
    if not scale:
        return None,"Đơn vị không phù hợp với chỉ tiêu. Hệ thống không tự quy đổi tiền tệ hay tỷ lệ."
    rest = body[:subject.start()]+" "+body[subject.end():]
    if FILLER.sub(" ",rest).strip(" ,.!;:"):
        return None,"Câu có thêm điều kiện, đối tượng hoặc phạm vi chưa đối chiếu được. Hãy tách thành một nhận định."
    number = amount(m["low"] if span else m["num"], unit)
    if span:
        high = amount(m["high"], unit)
    if number is None or span and (high is None or high <= number):
        return None,"Cách ghi con số có thể hiểu theo nhiều cách, chẳng hạn 97.174 triệu. Hãy viết 97,174 triệu nếu là số thập phân."
    return Proposition(code,int(years[0]),number,unit,scale,relation,high,phrase,source),""


def about(text):
    """Câu nói về một chỉ tiêu trong kho nhưng chưa đủ dạng để đối chiếu số."""
    value = unicodedata.normalize("NFC", text).casefold()
    return bool(VN.search(value) and re.search(r"\d", value) and any(re.search(r"\b(?:"+p+r")\b", value) for p in ALIASES.values()))


def retrieve(claim, prop, data, stamp, live):
    """Giữ ràng buộc cứng về mã và năm trước khi công bố đoạn nguồn."""
    rows = []
    for year, raw in data.items():
        name, unit = METRICS[prop.code]
        shown = raw.quantize(Decimal("0.000001"),rounding=ROUND_HALF_UP)
        rows.append((year,raw,f"{name} của Việt Nam năm {year} là {display(shown)} {unit}."))
    scores = rankings(claim,[row[2] for row in rows])
    i = max((i for i,row in enumerate(rows) if row[0]==prop.year), key=lambda j:scores[j][0])
    year, raw, passage = rows[i]
    link = "https://data.worldbank.org/indicator/"+prop.code+"?locations=VN"
    return raw,dict(title=f"World Bank · {METRICS[prop.code][0]} · {year}",url=link,passage=passage,
                    origin="ONLINE" if live else "OFFLINE",date=stamp,indicator=prop.code,
                    license="CC BY 4.0",raw=str(raw),similarity=round(scores[i][0],5))
