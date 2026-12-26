"""Đối chiếu H17 với bảng WDI ghim. Chỉ chạy thủ công, không dùng làm đầu vào demo."""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
from backend.app import kiem_tin, so_lieu_mo

PIN = "ba572f747acdc79466b6a566f2ba334dbefab45ff5e0f10c8cee9f6c0c9fc93f"


def run():
    raw = Path(__file__).with_name("wdi_h17.json").read_bytes()
    if sha256(raw).hexdigest() != PIN:
        raise ValueError("Bộ câu đã thay đổi.")
    protocol = json.loads(raw)
    source = so_lieu_mo.FILE.read_bytes()
    if sha256(source).hexdigest() != protocol["source"]:
        raise ValueError("Phiên bản WDI khác với phương án đã chốt.")
    ref = json.loads(source, parse_float=Decimal)
    results = []
    for key, code, year, expected, text in protocol["cases"]:
        row = {}
        error = None
        ok = False
        try:
            output = kiem_tin.check(text, online=False)
            row, = output["claims"]
            if expected == "UNASSESSED":
                valid = not row["evidence"] and row["model_label"] is None
            else:
                e, = row["evidence"]
                valid = (e["indicator"] == code and e["origin"] == "OFFLINE" and
                         e["date"] == ref["updated"] and str(year) in e["title"] and
                         Decimal(e["raw"]) == ref["series"][code][ref["years"].index(year)])
            ok = valid and output["mode"] == "OFFLINE" and row["label"] == expected
        except Exception as exc:
            error = type(exc).__name__
        results.append(dict(case=key, expected=expected, actual=row.get("label"), match=ok,
                            ai=row.get("model_label"), error=error, reason=row.get("reason")))
    judged = [r for r in results if r["expected"] != "UNASSESSED"]
    return dict(version="H17-v1", case_sha256=PIN, source_sha256=protocol["source"],
                model=kiem_tin.info()["model"], n=len(results),
                counts=Counter(r["expected"] for r in results), match=sum(r["match"] for r in results),
                ai_eligible=len(judged), ai_count=sum(r["ai"] is not None for r in judged),
                ai_match=sum(r["ai"] == r["expected"] for r in judged), cases=results)


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
