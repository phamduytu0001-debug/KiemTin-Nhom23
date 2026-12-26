"""H-25. ViFactCheck chia theo bài báo, nhãn nguồn, đoạn bằng chứng gốc.

dung  dựng gói học, hiệu chỉnh, phát triển và khóa giao thức. Không đọc nội dung test.
kiem  đối chiếu gói với giao thức đã khóa.
thu   đo thời gian và bộ nhớ trên mẫu nhỏ lấy từ phần học. Không chấm điểm, không đọc dev.
chay  huấn luyện đầy đủ theo H-26. Chỉ nhận ke-hoach.json khớp APPROVED.

Mã huấn luyện, cấu hình mười mô hình và gói H20 giữ nguyên. Gói H25 nằm ở thư mục riêng.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")

from backend.app.hop_dong import LABELS
from evaluation import huan_luyen as hl

VERSION = "VF-BAI-BAO-v1"
WORK = ROOT / "runtime" / "huan-luyen-H25"
INPUT = WORK / "dau-vao"
LOCK = Path(__file__).with_name("giao_thuc_h25.json")
CALIBRATION = ROOT / "runtime/dual-v1/calibration-plan.json"
CALIBRATION_SHA256 = "8b285f801a287ed67ae5349e9398076a36e60ecd83e04407c419dd7e0f2a0e34"
# H-26. Dấu của ke-hoach.json, không mở test.
APPROVED = "d2dd00119d1ab46e9100cd77f2dae41a97397d831c05fab28fe6d5bd05baa540"
# H-25 cho phép chạy thử. Giới hạn số cặp nằm trong mã, không nhận tham số dòng lệnh.
TRIAL_SMALL, TRIAL_LARGE, TRIAL_PROBE = 200, 1200, 705


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=1) + "\n").encode()


def digest(raw):
    return sha256(raw).hexdigest()


def publish(path, raw):
    """Giữ bản đã có. Nội dung khác phải thành phiên bản mới."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        require(path.read_bytes() == raw, "VERSION_FIRST")
        return
    with path.open("xb") as stream:
        stream.write(raw)


def assign(rows, calibration_groups):
    """Giữ nguyên dev theo nhóm bài. Tách hiệu chỉnh từ phần học theo nhóm đã khóa ở QD04."""
    data = {side: [] for side in hl.SIDES}
    for r in rows:
        side = r["side"]
        require(side in ("train", "dev"), "UNEXPECTED_SIDE")
        if side == "train" and r["group_id"] in calibration_groups:
            side = "calibration"
        data[side].append(hl.Pair(pair_id=r["sample_id"], group_id=r["group_id"], source_id=r["Url"],
                                  split=side, claim=r["Statement"], evidence=r["Evidence"],
                                  label=LABELS[r["labels"]]))
    return data


def screen(pairs, check):
    """Loại theo khả năng mã hóa trọn vẹn, trước khi có dự đoán. Không xét nhãn hay độ khó."""
    return {p.pair_id: reason for p in pairs if (reason := check(p.texts()))}


def without(data, dropped):
    return {side: [p for p in rows if p.pair_id not in dropped] for side, rows in data.items()}


def near_overlap(data, near):
    """Cặp gần trùng chữ giữa các phần. Bỏ ở phần học trước, giữ nguyên phần dùng để đo."""
    dropped = {}
    for keep, lose in (("dev", "train"), ("dev", "calibration"), ("calibration", "train")):
        for field in ("claim", "evidence"):
            texts = [[hl._key(getattr(p, field)) for p in data[s]] for s in (keep, lose)]
            hits = {b for _, b in near(*texts)}
            dropped.update({p.pair_id: f"NEAR_{keep}_{field}".upper() for p in data[lose]
                            if hl._key(getattr(p, field)) in hits})
    return dropped


def _source_rows():
    import pyarrow.parquet as pq
    sys.path.insert(0, str(ROOT / "M02/data"))
    import source
    info = source.manifest()  # Kiểm dấu tệp gốc và phần chia. Tệp test chỉ được băm byte.
    rows = []
    for side in ("train", "dev"):
        table = pq.read_table(ROOT.parent / f"V1/data/processed/{side}.parquet",
                              columns=["sample_id", "group_id", "Url", "Statement", "Evidence", "labels",
                                       "original_split"])
        require(table["sample_id"].to_pylist() == info["splits"][side]["sample_ids"], "ID_ORDER")
        rows.extend(dict(r, side=side) for r in table.to_pylist())
    raw = CALIBRATION.read_bytes()
    require(digest(raw) == CALIBRATION_SHA256, "CALIBRATION_PLAN")
    parts = {}
    for m in json.loads(raw)["mapping"]:
        require(parts.setdefault(m["group"], m["part"]) == m["part"], "CALIBRATION_GROUP")
    return rows, {g for g, part in parts.items() if part == "calibration_candidate"}


def _checker(pairs):
    """Dùng đúng hai bộ mã hóa của M09 và M10, không cắt và không nới điều kiện."""
    from evaluation import mang
    phobert, xlmr = mang._Tokenizer("M09"), mang._Tokenizer("M10")
    texts = list(dict.fromkeys(x for p in pairs for x in p.texts()))
    segments, drift = {}, set()

    def split(batch):
        try:
            segments.update(mang._segment(batch, phobert.vnc))
        except ValueError as exc:
            require(str(exc) == "SEGMENTATION_DRIFT", str(exc))
            if len(batch) == 1:
                drift.add(batch[0])
            else:
                half = len(batch) // 2
                split(batch[:half])
                split(batch[half:])

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(split, (texts[i:i + 1000] for i in range(0, len(texts), 1000))))

    def check(pair):
        if drift & set(pair):
            return "M09_SEGMENTATION_DRIFT"
        with patch.object(mang, "_segment", lambda items, _: {x: segments[x] for x in items}):
            for mid, tokenizer in (("M09", phobert), ("M10", xlmr)):
                try:
                    tokenizer.encode([pair])
                except ValueError as exc:
                    return f"{mid}_{exc}"
        return None
    return check


def _weights():
    pins = json.loads((ROOT / "evaluation/trong_so_h20.json").read_bytes())
    for mid, pin in pins.items():
        target = INPUT / mid / pin["file"]
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            os.link(hl.INPUT / mid / pin["file"], target)  # Cùng byte trên đĩa, không nhân bản.
        require(hl._sha(target) == pin["sha256"], "WEIGHTS_" + mid)
    return {mid + "_sha256": pin["sha256"] for mid, pin in pins.items()}


def _plan(files, weights, training_ref):
    return dict(dataset="ViFactCheck", dataset_version=VERSION,
                evidence_mode="ViFactCheck Evidence gốc, nhãn nguồn, không cắt",
                data_gate="PASS", data_approval_ref="M02/dual/DECISIONS.md H-25 CHG-25A",
                training_approval_ref=training_ref,
                split_approval_ref="M02/dual/DECISIONS.md H-25 CHG-25B",
                **{side + "_sha256": files[side + ".json"] for side in hl.SIDES}, **weights)


def protocol(data, dropped, files, weights, counts):
    rows = {side: len(data[side]) for side in hl.SIDES}
    lost = {side: dict(Counter(reason for s, reason in dropped.values() if s == side)) for side in hl.SIDES}
    return dict(
        version=VERSION, decision="H-25", status="LOCKED_NOT_TRAINED", training_approved=False,
        test=dict(opened=False, rule="Mở một lần sau khi khóa mô hình và được duyệt riêng. Áp dụng cùng "
                  "quy tắc mã hóa, báo cả số cặp bị loại. Chưa kiểm gần trùng với phần học."),
        source=dict(split="V1 article_group_v1", fingerprint="2e7d333476a3d11f41dcb6e6c177b5fa3ea832fbc571a26178d44924d8dc4659",
                    calibration_plan_sha256=CALIBRATION_SHA256, labels="Nhãn ViFactCheck, nhóm chưa kiểm toàn bộ"),
        rows=rows, labels=counts, groups={s: len({p.group_id for p in data[s]}) for s in hl.SIDES},
        dropped=lost, dropped_ids=sorted(dropped),
        dev_coverage=[rows["dev"], rows["dev"] + sum(lost["dev"].values())],
        files=files, weights=weights, seed=hl.SEED, models=hl.MODELS,
        code={n: hl._sha(ROOT / "evaluation" / n) for n in
              ("huan_luyen.py", "dac_trung.py", "mang.py", "chi_so.py", "thuc_nghiem.py")},
        analysis=dict(
            metrics=list(hl.METRICS), primary="f1_macro trên dev, hòa thì xét log_loss thấp hơn",
            runs="Một cấu hình cố định cho mỗi mô hình, seed 42, một lượt. Giữ cả lượt lỗi.",
            baseline="Luôn đoán lớp đông nhất của phần học",
            uncertainty="Bootstrap 2.000 lần theo nhóm bài trên dev, khoảng 95% cho f1_macro, seed 42",
            sensitivity="Báo thêm kết quả dev khi bỏ các dòng HOLD_C của C2. Không thay kết quả chính.",
            limits=["Dev từng được dùng khi rà nhãn và quy tắc cắt đoạn, không thay test độc lập",
                    "Không so trực tiếp với kết quả bài báo gốc vì cách chia khác",
                    "Đo phân loại cặp có sẵn bằng chứng, không đo tìm nguồn hay độ tin cậy cả bài"]))


def build():
    sys.path.insert(0, str(ROOT / "M02/lab"))
    from build import near
    rows, groups = _source_rows()
    data = assign(rows, groups)
    everything = [p for side in hl.SIDES for p in data[side]]
    side_of = {p.pair_id: p.split for p in everything}
    reasons = screen(everything, _checker(everything))
    reasons.update(near_overlap(without(data, reasons), near))
    dropped = {k: (side_of[k], v) for k, v in reasons.items()}
    data = without(data, dropped)
    counts = hl.check_splits(data)["counts"]
    files = {}
    for side in hl.SIDES:
        raw = encode([p.model_dump() for p in data[side]])
        publish(INPUT / (side + ".json"), raw)
        files[side + ".json"] = digest(raw)
    lock = protocol(data, dropped, files, _weights(), counts)
    publish(LOCK, encode(lock))
    return lock


def load():
    lock = json.loads(LOCK.read_bytes())
    require(lock["version"] == VERSION and not lock["test"]["opened"], "LOCK")
    data = {}
    for side in hl.SIDES:
        raw = (INPUT / (side + ".json")).read_bytes()
        require(digest(raw) == lock["files"][side + ".json"], "INPUT_HASH_MISMATCH")
        data[side] = [hl.Pair.model_validate(r) for r in json.loads(raw)]
    for name, pin in lock["code"].items():
        require(hl._sha(ROOT / "evaluation" / name) == pin, "CODE_CHANGED_" + name)
    require(hl.check_splits(data)["counts"] == lock["labels"], "COUNTS")
    return lock, data


def sample(rows, size, *, skip=()):
    """Lấy trọn nhóm bài theo thứ tự băm, dừng khi đủ số cặp. Không xét nhãn hay nội dung."""
    chosen = []
    order = sorted({p.group_id for p in rows} - set(skip), key=lambda g: digest(f"H25-{g}".encode()))
    for group in order:
        chosen += [p for p in rows if p.group_id == group]
        if len(chosen) >= size:
            break
    return chosen[:size]


@contextmanager
def same_device():
    """Đối chiếu tệp lưu trên đúng thiết bị đã học, giữ nguyên ngưỡng của _checkpoint.

    LSTM trên CPU và GPU lệch xác suất tới 3,1e-4 dù trọng số giống hệt, nên nạp lại ở CPU
    làm M08 hỏng sai sau khi học xong. Chọn thiết bị theo đúng cách của train_neural.
    """
    import torch
    from evaluation import mang
    original = mang.load_neural

    def load_neural(folder):
        model = original(folder)
        if torch.cuda.is_available():
            model.device = "cuda:0"
            model.network.to(model.device)
        return model
    with patch.object(mang, "load_neural", load_neural):
        yield


def trial(mid, size):
    """Một mô hình trong một tiến trình. Chỉ trả thời gian, tài nguyên và tính hợp lệ."""
    from threadpoolctl import threadpool_limits
    require(mid in hl.MODELS and size in (TRIAL_SMALL, TRIAL_LARGE), "TRIAL_SCOPE")
    require(size == TRIAL_SMALL or mid <= "M07", "TRIAL_SCOPE")
    lock, data = load()
    probe = sample(data["train"], TRIAL_PROBE)
    train = sample(data["train"], size, skip={p.group_id for p in probe})
    data = dict(train=train, calibration=data["calibration"], dev=[])
    raw = encode(dict(_plan(lock["files"], lock["weights"], "H-25 chỉ chạy thử"), scope="TRIAL"))
    pin = digest(raw)
    plan = hl.Plan.model_validate({k: v for k, v in json.loads(raw).items() if k != "scope"})
    with patch.object(hl, "INPUT", INPUT), patch.object(hl, "APPROVED_PLAN_SHA256", pin), \
            same_device(), threadpool_limits(limits=1):
        start = perf_counter()
        model = hl._fit(mid, data, plan)
        fit = perf_counter() - start
        start = perf_counter()
        output = model.predict_proba([p.texts() for p in probe]).tolist()
        infer = perf_counter() - start
        # Đúng bước lưu, nạp lại và đối chiếu của lượt chính thức. Tệp thử tự xóa.
        start = perf_counter()
        with TemporaryDirectory(dir=WORK) as folder:
            (Path(folder) / "checkpoints").mkdir()
            try:
                hl._checkpoint(Path(folder), model, mid, [p.texts() for p in probe], output, "TRIAL")
                reload = "OK"
            except ValueError as exc:
                reload = str(exc)
        reload_seconds = perf_counter() - start
    require(len(output) == len(probe) and not any(hl.error(row) for row in output), "INVALID_PREDICTIONS")
    import psutil
    report = dict(model_id=mid, n=len(train), fit_seconds=round(fit, 2), infer_seconds=round(infer, 2),
                  probe=len(probe), reload=reload, reload_seconds=round(reload_seconds, 2),
                  device=model.device, ram_gb=round(psutil.Process().memory_info().peak_wset / 2**30, 2),
                  warnings=len(model.config.get("warnings", [])), initialization=model.config.get("initialization"))
    if mid >= "M08":
        import torch
        report["vram_gb"] = round(torch.cuda.max_memory_allocated() / 2**30, 2) if model.device != "cpu" else 0
    return report


def run():
    require(APPROVED is not None, "TRAINING_NOT_APPROVED")
    load()
    with patch.object(hl, "WORK", WORK), patch.object(hl, "INPUT", INPUT), \
            patch.object(hl, "APPROVED_PLAN_SHA256", APPROVED), same_device():
        return hl.execute(smoke=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("dung", "kiem", "thu", "chay"))
    parser.add_argument("--model", choices=tuple(hl.MODELS))
    parser.add_argument("--n", type=int, default=TRIAL_SMALL)
    args = parser.parse_args(argv)
    try:
        if args.command == "thu":
            result = trial(args.model, args.n)
        elif args.command == "chay":
            result = run()
        else:
            lock = build() if args.command == "dung" else load()[0]
            result = {k: lock[k] for k in ("version", "status", "rows", "labels", "groups", "dropped", "dev_coverage")}
    except (ValueError, OSError) as exc:
        parser.error(str(exc) if str(exc).isidentifier() else type(exc).__name__ + " " + str(exc)[:160])
    print(json.dumps(result, ensure_ascii=False))
    return int(bool(result.get("errors")))


if __name__ == "__main__":
    raise SystemExit(main())
