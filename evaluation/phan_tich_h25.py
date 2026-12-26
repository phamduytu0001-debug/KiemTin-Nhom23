"""H-25. Phân tích dev theo giao thức đã khóa. Chỉ xuất số tổng hợp, không có câu gốc.

Mỗi mô hình gồm năm độ đo, ma trận nhầm lẫn, khoảng 95% của f1_macro khi lấy mẫu lại theo
nhóm bài (2.000 lần, seed 42) và kết quả khi bỏ các dòng nghi nhãn HOLD_C của C2.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from backend.app.hop_dong import LABELS
from evaluation import toan_bo
from evaluation.chi_so import METRICS, fingerprint, pair_metrics
from evaluation.thuc_nghiem import MODELS, compare_dev

C2 = ROOT / "runtime/phan_xu/A-min-C2.parquet"
ROUNDS, SEED = 2000, 42


def f1_from(matrices):
    """f1_macro theo quy ước của chi_so cho một hoặc nhiều ma trận (..., 3, 3)."""
    m = np.asarray(matrices, dtype=float)
    hit = np.diagonal(m, axis1=-2, axis2=-1)
    size = m.sum(-1) + m.sum(-2)
    return np.divide(2 * hit, size, out=np.zeros_like(hit), where=size > 0).mean(-1)


def group_matrices(truth, guess, groups):
    names = sorted(set(groups))
    at = {g: i for i, g in enumerate(names)}
    out = np.zeros((len(names), 3, 3))
    for t, p, g in zip(truth, guess, groups, strict=True):
        out[at[g], t, p] += 1
    return out


def draws(n):
    """Cùng một bộ lần lấy mẫu cho mọi mô hình để so sánh theo cặp."""
    return np.random.default_rng(SEED).integers(0, n, size=(ROUNDS, n))


def interval(values):
    return [float(v) for v in np.percentile(values, [2.5, 97.5])]


def flagged():
    """sample_id của dòng HOLD_C. Bảng C2 không bao phủ toàn bộ dev H-25."""
    import pyarrow.parquet as pq
    sys.path.insert(0, str(ROOT / "M02/data"))
    import source
    ids = {r["id"] for r in pq.read_table(C2, columns=["id", "status"]).to_pylist() if r["status"] == "HOLD_C"}
    return {r["sample_id"] for r in source.selected_rows() if r["id"] in ids}


def score(pairs, values):
    truth = [(p.pair_id, p.label) for p in pairs]
    m = pair_metrics(truth, [(p.pair_id, values[p.pair_id]) for p in pairs], label_order=LABELS,
                     expected_hash=fingerprint(dict(truth)))
    if m["failures"]:
        raise ValueError("INCOMPLETE_PREDICTIONS")
    return m


def analyse(pairs, outputs, majority, hold=frozenset()):
    """outputs là {tên: {pair_id: ba xác suất}}. majority là nhãn đông nhất của phần học."""
    truth = [LABELS.index(p.label) for p in pairs]
    groups = [p.group_id for p in pairs]
    pick = draws(len(set(groups)))
    clean = [p for p in pairs if p.pair_id not in hold]
    constant = [float(label == majority) for label in LABELS]
    outputs = dict(BASELINE={p.pair_id: constant for p in pairs}, **outputs)
    rows, samples = {}, {}
    for name, values in outputs.items():
        m = score(pairs, values)
        guess = [int(np.argmax(values[p.pair_id])) for p in pairs]
        cells = group_matrices(truth, guess, groups)
        if cells.sum(0).astype(int).tolist() != m["confusion_on_valid"]:
            raise ValueError("CONFUSION_MISMATCH")
        samples[name] = f1_from(cells[pick].sum(1))
        rows[name] = dict(metrics=m["metrics"], confusion=m["confusion_on_valid"],
                          per_class=m["per_class_on_valid"], f1_interval=interval(samples[name]))
        if len(clean) < len(pairs):
            rows[name]["without_flagged"] = dict(n=len(clean), metrics=score(clean, values)["metrics"])
    return rows, samples


def choose(rows):
    """f1_macro cao nhất, hòa thì log_loss thấp hơn. Chỉ xét mười mô hình."""
    return min((m for m in rows if m in MODELS),
               key=lambda m: (-rows[m]["metrics"]["f1_macro"], rows[m]["metrics"]["log_loss"]))


def run(folder):
    folder = Path(folder).resolve()
    if folder.parent != toan_bo.WORK.resolve() or not folder.name.startswith("CONTROLLED_DEV_ONLY-"):
        raise ValueError("WRONG_RUN")
    raw = (folder / "ket-qua.json").read_bytes()
    report = json.loads(raw)
    again = compare_dev(folder / "manifest.json", expected_hash=report["manifest_sha256"])
    if any(report[k] != v for k, v in json.loads(json.dumps(again)).items()):
        raise ValueError("REPORT_DRIFT")
    lock, data = toan_bo.load()
    outputs, info = {}, {}
    for attempt in report["attempts"]:
        mid = attempt["model_id"]
        info[mid] = dict(status=attempt["status"], reason=attempt.get("reason"),
                         checkpoint_sha256=attempt.get("checkpoint_sha256"), resources=attempt.get("resources"))
        if attempt["status"] == "COMPLETE_DEV":
            saved = json.loads((folder / "runs" / (attempt["run_sha256"] + ".json")).read_bytes())
            outputs[mid] = {p["pair_id"]: p["value"] for p in saved["predictions"]}
    majority = Counter(p.label for p in data["train"]).most_common(1)[0][0]
    hold = flagged() & {p.pair_id for p in data["dev"]}
    rows, samples = analyse(data["dev"], outputs, majority, hold)
    best = choose(rows)
    for name in rows:
        if name != best:
            rows[name]["best_minus_this_f1_interval"] = interval(samples[best] - samples[name])
    return dict(scope="DEV_ONLY", version=lock["version"], run=folder.name, report_sha256=sha256(raw).hexdigest(),
                labels="Theo nhãn ViFactCheck", n=len(data["dev"]), groups=len({p.group_id for p in data["dev"]}),
                flagged=len(hold), majority=majority, bootstrap=dict(rounds=ROUNDS, seed=SEED, unit="group_id"),
                chosen_on_dev=best, test_opened=False, metrics=list(METRICS), runs=info, results=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder")
    parser.add_argument("--ghi", action="store_true", help="Ghi ket_qua_h25.json, không thay bản khác nội dung")
    args = parser.parse_args()
    result = run(args.folder)
    if args.ghi:
        toan_bo.publish(Path(__file__).with_name("ket_qua_h25.json"), toan_bo.encode(result))
    for name, row in result["results"].items():
        print(name, {k: round(v, 4) for k, v in row["metrics"].items()}, [round(v, 3) for v in row["f1_interval"]])
    print("Chọn trên dev:", result["chosen_on_dev"])
