"""H-28. Mở tập kiểm tra một lần và chấm các gói mô hình đã khóa. Không học, không chọn lại.

thu   chạy đúng đường chấm trên dev, phải tái tạo dự đoán đã lưu của cả 11 gói. Không đọc test.
khoa  ghi giao thức, chỉ khi lượt thử đạt.
mo    ghi dấu đã mở, đọc test, lọc theo quy tắc đã khóa, chấm và ghi kết quả.

Nếu lỗi kỹ thuật giữa chừng, `mo` dùng lại dấu mở, dữ liệu và dự đoán đã ghi. Mọi tệp chỉ ghi một lần.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from backend.app.hop_dong import LABELS
from evaluation import huan_luyen as hl, phan_tich_h25 as pt, toan_bo as tb

HERE = Path(__file__).parent
LOCK, RESULT = HERE / "giao_thuc_h28.json", HERE / "ket_qua_h28.json"
H25, H27 = HERE / "ket_qua_h25.json", HERE / "ket_qua_h27.json"
WORK = ROOT / "runtime/test-H28"
SOURCE = ROOT.parent / "V1/data/processed"
EXTRA = "M10_H27"


def packages():
    """Tên, dấu và đường dẫn của mười gói H25 cùng gói bổ sung H27."""
    old, new = json.loads(H25.read_bytes()), json.loads(H27.read_bytes())
    out = {mid: (row["checkpoint_sha256"], tb.WORK / old["run"] / "checkpoints") for mid, row in old["runs"].items()}
    out[EXTRA] = (new["checkpoint_sha256"], ROOT / "runtime/xlmr-H27/checkpoints")
    return {name: (pin, folder / (pin + ".bin")) for name, (pin, folder) in out.items()}


def predict(name, pin, path, texts):
    """Kiểm dấu trước khi nạp. Suy luận trên đúng thiết bị đã học."""
    tb.require(hl._sha(path) == pin, "PACKAGE_" + name)
    with TemporaryDirectory(dir=WORK) as tmp:
        with ZipFile(path) as bundle:
            bundle.extractall(tmp)
        tb.require(json.loads((Path(tmp) / "schema.json").read_bytes())["label_order"] == list(LABELS), "LABELS")
        if (Path(tmp) / "classic.joblib").is_file():
            import joblib
            model = joblib.load(Path(tmp) / "classic.joblib")
        else:
            from evaluation import mang
            with tb.same_device():
                model = mang.load_neural(Path(tmp))
        values = model.predict_proba(texts).tolist()
    tb.require(len(values) == len(texts) and not any(hl.error(v) for v in values), "INVALID_" + name)
    if name >= "M08":
        import torch
        del model
        torch.cuda.empty_cache()
    return values


def saved_dev():
    old = json.loads(H25.read_bytes())
    out = {}
    for path in (tb.WORK / old["run"] / "runs").glob("*.json"):
        run = json.loads(path.read_bytes())
        out[run["model_id"]] = {p["pair_id"]: p["value"] for p in run["predictions"]}
    out[EXTRA] = json.loads((ROOT / "runtime/xlmr-H27/du-doan-dev.json").read_bytes())
    return out


def rehearse():
    import numpy as np
    dev, saved = tb.load()[1]["dev"], saved_dev()
    report = {}
    for name, (pin, path) in packages().items():
        now = np.array(predict(name, pin, path, [p.texts() for p in dev]))
        before = np.array([saved[name][p.pair_id] for p in dev])
        report[name] = dict(different_labels=int((now.argmax(1) != before.argmax(1)).sum()),
                            max_difference=float(abs(now - before).max()))
        print(name, report[name], flush=True)
    tb.require(all(r["different_labels"] == 0 and r["max_difference"] < 1e-4 for r in report.values()), "REHEARSAL")
    tb.publish(WORK / f"thu-{hl._sha(Path(__file__))[:12]}.json", tb.encode(report))
    return report


def protocol():
    info = json.loads((SOURCE / "manifest.json").read_bytes())["splits"]["test"]
    old = json.loads(H25.read_bytes())
    return dict(
        version="H28-TEST-v1", decision="H-28", parent_sha256=hl._sha(tb.LOCK),
        code_sha256={n: hl._sha(HERE / n) for n in ("cham_test.py", "phan_tich_h25.py", "toan_bo.py")},
        test=dict(sha256=info["sha256"], rows=info["rows"], groups=info["groups"], labels="Nhãn ViFactCheck"),
        packages={name: pin for name, (pin, _) in packages().items()},
        chosen=old["chosen_on_dev"],
        screening=["Loại cặp mà bộ mã hóa M09 hoặc M10 không đọc trọn vẹn, cùng quy tắc H25",
                   "Loại cặp có mệnh đề hoặc bằng chứng gần trùng chữ (cosine 4-gram ký tự từ 0,90) với phần học, "
                   "hiệu chỉnh hoặc phát triển", "Không xét nhãn hay dự đoán khi loại"],
        primary="f1_macro trên các cặp còn lại sau hai bước lọc",
        secondary="Cùng độ đo trên mọi cặp mã hóa được, gồm cả cặp gần trùng",
        analysis="Năm độ đo, ma trận, khoảng 95% theo nhóm bài và hiệu M09 trừ từng mô hình, 2.000 lần, seed 42",
        rules=["Mở một lần. Không học, chỉnh hay chọn lại sau khi thấy điểm", "M09 giữ nguyên dù thứ hạng thay đổi",
               EXTRA + " là dòng bổ sung", "Giữ và báo mọi kết quả, kể cả thấp hơn dev",
               "Chỉ đo phân loại cặp có sẵn bằng chứng"])


def read_test(lock):
    import pyarrow.parquet as pq
    path = SOURCE / "test.parquet"
    tb.require(hl._sha(path) == lock["test"]["sha256"], "TEST_HASH")
    rows = pq.read_table(path, columns=["sample_id", "group_id", "Statement", "Evidence", "labels"]).to_pylist()
    ids = json.loads((SOURCE / "manifest.json").read_bytes())["splits"]["test"]["sample_ids"]
    tb.require([r["sample_id"] for r in rows] == ids and len(rows) == lock["test"]["rows"], "ID_ORDER")
    return [dict(pair_id=r["sample_id"], group_id=r["group_id"], claim=r["Statement"], evidence=r["Evidence"],
                 label=LABELS[r["labels"]]) for r in rows]


class Pair:
    """Cặp test. hl.Pair cố ý không nhận phần test nên không dùng lại."""

    def __init__(self, row):
        self.__dict__.update(row)

    def texts(self):
        return self.claim, self.evidence


def near_ids(pairs, data, near):
    """pair_id của cặp test gần trùng chữ, kèm phần bị trùng."""
    found = {}
    for side in hl.SIDES:
        for field in ("claim", "evidence"):
            hits = {b for _, b in near([hl._key(getattr(p, field)) for p in data[side]],
                                       [hl._key(getattr(p, field)) for p in pairs])}
            for p in pairs:
                if hl._key(getattr(p, field)) in hits:
                    found.setdefault(p.pair_id, []).append(f"{side}_{field}")
    return found


def summarise(pairs, near, outputs, majority):
    """Kết quả chính trên cặp sạch, kết quả phụ trên mọi cặp mã hóa được."""
    clean = [p for p in pairs if p.pair_id not in near]
    rows, samples = pt.analyse(clean, outputs, majority)
    for name in rows:
        if name != "M09":
            rows[name]["m09_minus_this_f1_interval"] = pt.interval(samples["M09"] - samples[name])
    return clean, rows, {n: r["metrics"] for n, r in pt.analyse(pairs, outputs, majority)[0].items()}


def locked():
    raw = LOCK.read_bytes()
    tb.require(json.loads(raw) == json.loads(tb.encode(protocol())), "PROTOCOL_CHANGED")
    return json.loads(raw), tb.digest(raw)


def open_test():
    lock, pin = locked()
    tb.require(not RESULT.exists(), "ALREADY_SCORED")
    mark = WORK / "da-mo.json"
    if mark.exists():
        tb.require(json.loads(mark.read_bytes())["protocol_sha256"] == pin, "OPENED_UNDER_OTHER_PROTOCOL")
    else:
        tb.publish(mark, tb.encode(dict(protocol_sha256=pin, opened_at=datetime.now(timezone.utc).isoformat())))
    _, data = tb.load()
    screened = WORK / "loc.json"
    everything = [Pair(r) for r in read_test(lock)]
    if not screened.exists():
        sys.path.insert(0, str(ROOT / "M02/lab"))
        from build import near
        unreadable = tb.screen(everything, tb._checker(everything))
        pairs = [p for p in everything if p.pair_id not in unreadable]
        tb.publish(screened, tb.encode(dict(unreadable=unreadable, near=near_ids(pairs, data, near))))
    screen = json.loads(screened.read_bytes())
    pairs = [p for p in everything if p.pair_id not in screen["unreadable"]]
    known = {p.group_id for side in hl.SIDES for p in data[side]}
    tb.require(known.isdisjoint(p.group_id for p in pairs), "GROUP_LEAK")
    print(len(everything), "cặp, đọc được", len(pairs), ", gần trùng", len(screen["near"]), flush=True)
    outputs = {}
    for name, (checkpoint, path) in packages().items():
        target = WORK / f"du-doan-{name}.json"
        if not target.exists():
            values = predict(name, checkpoint, path, [p.texts() for p in pairs])
            tb.publish(target, tb.encode({p.pair_id: v for p, v in zip(pairs, values, strict=True)}))
        outputs[name] = json.loads(target.read_bytes())
        print("Đã dự đoán", name, flush=True)
    majority = Counter(p.label for p in data["train"]).most_common(1)[0][0]
    clean, rows, everyone = summarise(pairs, screen["near"], outputs, majority)
    result = dict(
        scope="TEST", labels="Theo nhãn ViFactCheck", test_opened=True, protocol_sha256=pin,
        opened_at=json.loads(mark.read_bytes())["opened_at"], chosen_on_dev=lock["chosen"], majority=majority,
        source_rows=len(everything), unreadable=dict(Counter(screen["unreadable"].values())),
        near_duplicates=len(screen["near"]), near_by_side=dict(Counter(x for v in screen["near"].values() for x in v)),
        n=len(clean), groups=len({p.group_id for p in clean}), label_counts=dict(Counter(p.label for p in clean)),
        bootstrap=dict(rounds=pt.ROUNDS, seed=pt.SEED, unit="group_id"), metrics=list(pt.METRICS), results=rows,
        all_readable=dict(n=len(pairs), metrics=everyone))
    tb.publish(RESULT, tb.encode(result))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("thu", "khoa", "mo"))
    command = parser.parse_args().command
    WORK.mkdir(parents=True, exist_ok=True)
    if command == "thu":
        rehearse()
    elif command == "khoa":
        tb.require((WORK / f"thu-{hl._sha(Path(__file__))[:12]}.json").is_file(), "REHEARSE_FIRST")
        tb.publish(LOCK, tb.encode(protocol()))
        print(tb.digest(LOCK.read_bytes()))
    else:
        done = open_test()
        for name, row in done["results"].items():
            print(name, {k: round(v, 4) for k, v in row["metrics"].items()}, [round(v, 3) for v in row["f1_interval"]])
