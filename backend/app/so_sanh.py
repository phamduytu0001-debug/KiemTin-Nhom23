"""H-32. Quan hệ số trong câu: "hơn 5", "không quá 10", "chưa đến 2.000", "từ 5 đến 10", "khoảng 98".

Hai mô hình AI phản ứng với số trùng hay khác chứ không so độ lớn (168/168 cặp trên và dưới nhận cùng nhãn,
xem DECISIONS H-32). Vì vậy quan hệ số được đọc và so bằng phép toán, dùng chung cho số liệu thống kê và bài báo.
"""
from dataclasses import dataclass
from decimal import Decimal
import re

RELATIONS = {
    "ge": "không dưới|không ít hơn|không thấp hơn|không kém|ít nhất là|ít nhất|tối thiểu là|tối thiểu",
    "le": "không vượt quá|không vượt|không quá|không hơn|không trên|không cao hơn|không nhiều hơn|chưa vượt quá|chưa vượt|"
          "tối đa là|tối đa|nhiều nhất là|nhiều nhất",
    "lt": "chưa đến|chưa tới|chưa đầy|chưa đạt|chưa được|không đến|không tới|không đầy|không đạt|dưới|ít hơn|thấp hơn|nhỏ hơn",
    "gt": "vượt quá|vượt mốc|vượt ngưỡng|vượt mức|vượt|cao hơn|lớn hơn|nhiều hơn|hơn|trên|quá",
    "near": "gần|ngót",
    "about": "vào khoảng|khoảng|xấp xỉ|ước chừng|chừng|tương đương",
    "ne": "không phải là|không phải|không là",
}
OPPOSITE = {"gt": "le", "le": "gt", "ge": "lt", "lt": "ge"}
_BY_CUE = {cue: rel for rel, cues in RELATIONS.items() for cue in cues.split("|")}
_CUES = "|".join(sorted(map(re.escape, _BY_CUE), key=len, reverse=True))
BEFORE = re.compile(rf"(?<!\w)(?P<no>không phải (?:là )?)?(?P<cue>{_CUES})\s+$", re.I)
AFTER = re.compile(r"\s*(?P<cue>trở lên|trở xuống|đổ lại)(?!\w)", re.I)
# "Trên 2 tuyến đường", "dưới 3 cây cầu" có thể chỉ nơi chốn chứ không phải so sánh.
PLACE = ("trên", "dưới")


def cue_before(text):
    """(quan hệ, vị trí bắt đầu, từ dùng) của cụm so sánh nằm sát trước một con số, hoặc None."""
    m = BEFORE.search(text)
    if not m:
        return None
    relation = _BY_CUE[re.sub(r"\s+", " ", m["cue"].lower())]
    if m["no"] and relation != "ne":
        relation = OPPOSITE.get(relation, "ne")
    return relation, m.start(), text[m.start():].strip().lower()


def cue_after(text):
    m = AFTER.match(text)
    return (("ge" if m["cue"].lower() == "trở lên" else "le"), m.end(), m["cue"].lower()) if m else None


def holds(relation, low, value, high=None, tolerance=Decimal(".02")):
    """True, False, hoặc None khi số quá sát mức để quyết định."""
    if relation in ("gt", "lt"):
        return None if value == low else (value > low) == (relation == "gt")
    if relation == "ge":
        return value >= low
    if relation == "le":
        return value <= low
    if relation == "range":
        return low <= value <= high
    if relation == "ne":
        return value != low
    if not low:
        return value == low
    off = (value - low) / abs(low)
    if relation == "about":
        return True if abs(off) <= tolerance else False if abs(off) > Decimal(".1") else None
    if relation == "near":
        return True if -Decimal(".05") <= off < 0 else False if abs(off) > Decimal(".15") else None
    raise ValueError("Quan hệ số không hợp lệ.")


def meets(relation, low, value, said="", high=None):
    """Như holds, nhưng số trong đoạn báo cũng có thể chỉ là một cận: "hơn 50 người", "ít nhất 19 người"."""
    if said in ("gt", "ge"):       # thực tế từ value trở lên
        if relation in ("gt", "ge"):
            return True if value >= low else None
        if relation in ("lt", "le"):
            return False if value >= low else None
        # "Hơn 31 km" là một cách nói của "khoảng 31 km".
        return True if relation == "about" and low and abs(value - low) <= abs(low) * Decimal(".02") else None
    if said in ("lt", "le"):
        if relation in ("lt", "le"):
            return True if value <= low else None
        if relation in ("gt", "ge"):
            return False if value <= low else None
        return None
    answer = holds(relation, low, value, high, Decimal(".05"))
    if said in ("about", "near") and low and abs(value - low) <= abs(low) * Decimal(".05"):
        return True if relation in ("about", "near") else None
    return answer


@dataclass(frozen=True)
class Bound:
    """Một quan hệ số trong câu. start, end là cả cụm "hơn 5" để có thể thay bằng số khác."""
    relation: str
    low: Decimal
    high: Decimal | None
    unit: str
    start: int
    end: int
    phrase: str
    cue: str
