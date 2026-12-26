"""H16. Thử phát triển từ danh sách đã chốt. Không đọc tập test hoặc dữ liệu pilot."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.app import kiem_tin, so_lieu_mo

PIN = "0ca60bbbe4f0358a36006f04df11781cd197d6b908b1fd5edb8e48e816d87d07"


def run():
    raw=Path(__file__).with_name("ca_demo.json").read_bytes()
    if sha256(raw).hexdigest()!=PIN:
        raise ValueError("Danh sách phát triển đã thay đổi.")
    cases=json.loads(raw)["cases"]
    results=[]
    for n,(expected, text) in enumerate(cases,1):
        output=kiem_tin.check(text)
        row=output["claims"][0]
        guess=row["label"]
        results.append(dict(case=n,expected=expected,actual=guess,match=guess==expected and len(output["claims"])==1,
                            ai=row["model_label"],ms=output["elapsed_ms"],reason=row["reason"]))
    scored=[r for r in results if r["ai"] is not None]
    return dict(mode="offline-dev",case_sha256=PIN,source_sha256=so_lieu_mo.PIN,
                n=len(cases),counts=Counter(r["expected"] for r in results),
                match=sum(r["match"] for r in results),ai_count=len(scored),
                ai_match=sum(r["ai"]==r["expected"] for r in scored),
                model=kiem_tin.info()["model"],cases=results)


if __name__=="__main__":
    if Path.cwd().resolve()!=ROOT:
        raise SystemExit("Chạy tại V2.")
    result=run()
    print(json.dumps(result,ensure_ascii=False,indent=2))
