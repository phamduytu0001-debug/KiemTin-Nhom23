"""Phép kiểm chức năng WDI-H22-v1, không dùng ViFactCheck hoặc fit."""
from collections import Counter
from decimal import Decimal
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import gc
import json
import os
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                      OMP_NUM_THREADS="2", MKL_NUM_THREADS="2", OPENBLAS_NUM_THREADS="1",
                      TOKENIZERS_PARALLELISM="false", CUDA_VISIBLE_DEVICES="")
from backend.app.hop_dong import LABELS
from evaluation.chi_so import fingerprint, pair_metrics

SOURCE = "52a5be74f07528d03e681e1b81600354ab79b6f3b5e33fca51336b43916d708a"
LEDGER = "2f712fb39b49a10815fe50dcfcc733379059983d4707488234ec7adbaccf5f89"
WORK = ROOT / "TAI_NGUYEN/nghien_cuu/thu_nghiem/phan-ung-H22"
VERSION = "WDI-H22-v1"
ROSTER = "f297a8b614bb90034f6385d013ef4c5043e01f63e146202603ccad96a687db0d"
UNITS = {
    "SP.POP.TOTL": ("Dân số", 10**6, "triệu người"),
    "NY.GDP.MKTP.KD.ZG": ("Tăng trưởng GDP thực", 1, "%"),
    "FP.CPI.TOTL.ZG": ("Lạm phát theo chỉ số giá tiêu dùng", 1, "%"),
    "SP.DYN.LE00.IN": ("Tuổi thọ trung bình khi sinh", 1, "năm"),
    "NY.GDP.MKTP.CD": ("GDP theo giá hiện hành", 10**9, "tỷ USD"),
    "SP.URB.TOTL.IN.ZS": ("Tỷ lệ dân số thành thị", 1, "%"),
    "SP.POP.GROW": ("Tốc độ tăng dân số", 1, "%"),
    "AG.LND.TOTL.K2": ("Diện tích đất liền", 1, "km²"),
}


def pinned(file, expected):
    data = file.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError("Sai dấu " + file.name)
    return json.loads(data, parse_float=Decimal)


def cases():
    src = pinned(ROOT / "M03/so_lieu_vn.json", SOURCE)
    rows = []
    for code, values in src["series"].items():
        name, divisor, unit = UNITS[code]
        for i, raw in enumerate(values):
            year = src["years"][i]
            value = Decimal(raw) / divisor
            threshold = int(value) + Decimal("0.5")
            if threshold == value:
                threshold += Decimal("0.25")
            sep = "" if unit == "%" else " "
            amount = format(value, "f").replace(".", ",")
            fact = f"{name} của Việt Nam năm {year} là {amount}{sep}{unit}."
            group = f"{code}/{year}"
            for j in range(3):
                when = year if j < 2 else src["years"][(i+1) % 6]
                above = (j == 0 if j < 2 else i % 2 == 0)
                word = "trên" if above else "dưới"
                text = f"{name} của Việt Nam năm {when} {word} {str(threshold).replace('.', ',')}{sep}{unit}."
                label = "NEI" if j == 2 else ("SUPPORTED" if above == (value > threshold) else "REFUTED")
                rows.append(dict(id=f"{group}/{j}", label=label, claim=text, evidence=fact))
    if len({(r["claim"], r["evidence"]) for r in rows}) != 144 or Counter(
            r["label"] for r in rows) != dict.fromkeys(LABELS, 48):
        raise ValueError("Sai số cặp hoặc nhãn")
    if fingerprint(rows) != ROSTER:
        raise ValueError("Sai phiên bản bộ kiểm chức năng")
    return rows


def summary(rows, proba):
    truth = {r["id"]: r["label"] for r in rows}
    values = list(zip(truth, proba, strict=True))
    score = pair_metrics(truth.items(), values, label_order=LABELS, expected_hash=fingerprint(truth))
    if score["failures"] or len(values) != 144:
        raise ValueError("Thiếu dự đoán hoặc xác suất sai")
    labels = [LABELS[p.index(max(p))] for p in proba]
    hits = [r["label"] == x for r, x in zip(rows, labels, strict=True)]
    starts = range(0, len(rows), 3)
    return dict(metrics=score["metrics"], confusion=score["confusion_on_valid"],
                both=sum(all(hits[k:k+2]) for k in starts), triple=sum(all(hits[k:k+3]) for k in starts),
                unchanged=sum(labels[k] == labels[k+1] for k in starts))


def infer(folder, record, pairs):
    mid, key = record["model_id"], record["checkpoint_sha256"]
    names = {"classic.joblib"} if mid <= "M07" else {"neural.safetensors", "neural.json"}
    # Chỉ mở đúng gói có dấu trong sổ H20 ghim trong mã. Kiểm cùng handle trước giải nén.
    with TemporaryDirectory(dir=WORK) as td, (folder / (key + ".bin")).open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != key:
            raise ValueError("Sai gói " + mid)
        stream.seek(0)
        with ZipFile(stream) as z:
            if sorted(z.namelist()) != sorted(names | {"schema.json"}):
                raise ValueError("Thành phần gói khác H20")
            meta = json.loads(z.read("schema.json"))
            if (meta["scope"], meta["model_id"], tuple(meta["label_order"])) != ("CONTROLLED_DEV_ONLY", mid, LABELS):
                raise ValueError("Sai phạm vi hoặc thứ tự nhãn")
            for name in names:
                with z.open(name) as src, (Path(td) / name).open("xb") as dest:
                    shutil.copyfileobj(src, dest)
        if mid <= "M07":
            import joblib
            model = joblib.load(Path(td) / "classic.joblib")
        else:
            from evaluation.mang import load_neural
            model = load_neural(Path(td))
        return model.predict_proba(pairs).tolist()


def export(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def demo():
    """Kiểm riêng 96 câu cùng năm. Demo tự tra năm trong câu, không nhận cặp NEI."""
    from backend.app import kiem_tin, so_lieu_mo
    target = WORK / "demo.json"
    if target.exists():
        raise FileExistsError("Giữ lần chạy demo đã có")
    WORK.mkdir(parents=True, exist_ok=True)
    data, stamp = so_lieu_mo.local_data()
    results = []
    for r in cases():
        if r["label"] == "NEI":
            continue
        code, year, _ = r["id"].split("/")
        item = dict(id=r["id"], expected=r["label"], matched=False, ai=None)
        try:
            response = kiem_tin.check(r["claim"], online=False)
            row, = response["claims"]
            item.update(label=row["label"], ai=row["model_label"], reason=row["reason"])
            if row["evidence"]:
                ev, = row["evidence"]
                item["matched"] = (response["mode"] == "OFFLINE" and ev["origin"] == "OFFLINE"
                                   and ev["indicator"] == code and ev["date"] == stamp
                                   and year in ev["title"] and Decimal(ev["raw"]) == data[code][int(year)]
                                   and row["label"] == r["label"])
        except Exception as exc:
            item["error"] = type(exc).__name__
        results.append(item)
    report = dict(version=VERSION, roster=ROSTER, scope="OFFLINE_DEMO_ONLY", n=len(results),
                  matched=sum(r["matched"] for r in results), model=kiem_tin.info()["model"],
                  ai_count=sum(r["ai"] is not None for r in results),
                  ai_matched=sum(r["ai"] == r["expected"] for r in results))
    export(target, dict(**report, cases=results))
    print(report)


def main():
    rows = cases()
    ledger = pinned(ROOT / "evaluation/ket_qua_h20.json", LEDGER)
    pairs = [(r["claim"], r["evidence"]) for r in rows]
    folder = ROOT / "runtime/huan-luyen-H19" / ledger["experiment"] / "checkpoints"
    WORK.mkdir(parents=True, exist_ok=True)
    output = dict(version=VERSION, scope="FUNCTIONAL_ONLY", test_opened=False, deployment=False,
                  source=SOURCE, ledger=LEDGER, roster=fingerprint(rows), labels=LABELS,
                  groups=48, pairs=144, models=[])
    raw = WORK / "cases.json"
    if not raw.exists():
        export(raw, rows)
    if json.loads(raw.read_bytes()) != rows:
        raise ValueError("Sai lô")
    for rec in ledger["models"]:
        mid = rec["model_id"]
        path = WORK / (mid + ".json")
        public = ROOT / "evaluation/ket_qua_h22.json"
        if public.exists():
            stored, = (m for m in json.loads(public.read_bytes())["models"] if m["id"] == mid)
            if not path.exists() or sha256(path.read_bytes()).hexdigest() != stored["evidence"]:
                raise ValueError("Khôi phục từ bản sao H22 trước khi đối chiếu " + mid)
        key = dict(checkpoint=rec["checkpoint_sha256"], roster=output["roster"])
        if not path.exists():
            proba = infer(folder, rec, pairs)
            summary(rows, proba)
            export(path, dict(**key, probabilities=proba))
        data = json.loads(path.read_bytes())
        proba = data.pop("probabilities")
        if data != key:
            raise ValueError("Sai dấu kết quả")
        output["models"].append(dict(id=mid, evidence=sha256(path.read_bytes()).hexdigest(),
                                     **summary(rows, proba)))
        print(mid, len(proba), flush=True)
        gc.collect()
    target = WORK / "tong_hop.json"
    if not target.exists():
        export(target, output)
    if json.loads(target.read_bytes()) != json.loads(json.dumps(output)):
        raise ValueError("Lệch kết quả")
    print(output["roster"])


if __name__ == "__main__":
    if sys.argv[1:] == ["--demo"]:
        demo()
    elif len(sys.argv) == 1:
        main()
    else:
        raise SystemExit("Chỉ nhận --demo hoặc không đối số")
