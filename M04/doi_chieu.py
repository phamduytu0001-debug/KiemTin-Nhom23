"""Kiểm phần tổng hợp UI06. Chỉ --ghi mới cập nhật đoạn dữ liệu của trang."""
import argparse
import json
from pathlib import Path
import re


PAGE = Path(__file__).resolve().with_name("kiem_tin.html")
RESULT = PAGE.parents[1] / "evaluation/ket_qua_h25.json"
TEST = PAGE.parents[1] / "evaluation/ket_qua_h28.json"
LOCK = PAGE.parents[1] / "evaluation/giao_thuc_h25.json"


def render():
    data, lock = json.loads(RESULT.read_bytes()), json.loads(LOCK.read_bytes())
    if data["scope"] != "DEV_ONLY" or data["test_opened"] or data["version"] != lock["version"]:
        raise ValueError("Sai phạm vi số liệu H25")
    final = json.loads(TEST.read_bytes())
    if final["scope"] != "TEST" or final["chosen_on_dev"] != data["chosen_on_dev"]:
        raise ValueError("Sai phạm vi số liệu H28")

    def view(result):
        scores, details = {}, {}
        for code, run in data["runs"].items():
            row = result["results"][code]
            scores[code] = [row["metrics"][m] for m in data["metrics"]]
            details[code] = [row["confusion"], run["resources"]["device"], run["checkpoint_sha256"][:12]]
        if len(scores) != 10:
            raise ValueError("Thiếu mô hình")
        return scores, details
    (scores, details), (last, last_details) = view(data), view(final)
    info = dict(train=lock["rows"]["train"], n=data["n"], groups=data["groups"], best=data["chosen_on_dev"])
    last_info = dict(n=final["n"], groups=final["groups"], source=final["source_rows"])
    return "\n".join(
        f"const {name} = {json.dumps(obj, separators=(',', ':'))};"
        for name, obj in (("devScores", scores), ("devDetail", details), ("devInfo", info),
                          ("testScores", last), ("testDetail", last_details), ("testInfo", last_info))
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ghi", action="store_true")
    args = parser.parse_args()
    page = PAGE.read_text(encoding="utf-8")
    updated, count = re.subn(r"(?m)^const devScores = .*;\nconst devDetail = .*;\nconst devInfo = .*;$"
                             r"(?:\nconst testScores = .*;\nconst testDetail = .*;\nconst testInfo = .*;$)?",
                             lambda _: render(), page)
    if count != 1:
        raise SystemExit("Không xác định được vùng UI06 duy nhất")
    if updated != page:
        if not args.ghi:
            raise SystemExit("Sai lệch UI06. Đối chiếu trước khi dùng --ghi.")
        PAGE.write_bytes(updated.encode("utf-8"))
    print("UI06 H25 và H28 OK · 100 chỉ số · 180 ô ma trận · 10 dấu gói mô hình")
