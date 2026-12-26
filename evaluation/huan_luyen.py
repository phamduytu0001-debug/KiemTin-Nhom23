"""Huấn luyện cặp S05/S07 ngoại tuyến. Lệnh thu chỉ dùng dữ liệu tự tạo trong mã."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import gc
from hashlib import file_digest, sha256
from importlib.metadata import distributions
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Literal
from unicodedata import normalize
from zipfile import ZipFile

from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from backend.app.hop_dong import Contract, LABELS, Text
from backend.app.tong_hop import pair_hash
from evaluation.chi_so import METRICS, error, fingerprint, index, pair_metrics
from evaluation.thuc_nghiem import Hash, Manifest, MODELS, Run, compare_dev

# Chỉ quản lý phê duyệt bản cụ thể theo HUAN_LUYEN.md. Không nhận cờ thay thế.
# H-20. Chỉ hồ sơ C2-H20-v1 theo 491e4696, phạm vi CONTROLLED_DEV_ONLY.
APPROVED_PLAN_SHA256 = "1d37814ca23feda9eed33c89d6929c369f72edd24334ebd6442dd1e80226f9c3"
WORK = ROOT / "runtime" / "huan-luyen-H19"
INPUT = WORK / "dau-vao"
SIDES = ("train", "calibration", "dev")
SEED = 42


class Pair(Contract):
    pair_id: Text
    group_id: Text
    source_id: Text
    split: Literal["train", "calibration", "dev"]
    claim: Text
    evidence: Text
    label: Literal["SUPPORTED", "REFUTED", "NEI"]

    def texts(self):
        return self.claim, self.evidence


class Plan(Contract):
    dataset: Literal["ViFactCheck"]
    dataset_version: Text
    evidence_mode: Text
    data_gate: Literal["PASS"]
    data_approval_ref: Text
    training_approval_ref: Text
    split_approval_ref: Text
    train_sha256: Hash
    calibration_sha256: Hash
    dev_sha256: Hash
    M09_sha256: Hash
    M10_sha256: Hash


def synthetic():
    """15 hội hư cấu, mỗi nhóm 3 cặp, không lấy mẫu từ kho của dự án."""
    names = ("Hoa Sen", "Hoa Mai", "Bình Minh", "Hướng Dương", "Hoa Đào", "Mùa Xuân",
             "Lá Xanh", "Mặt Trời", "Mây Trắng", "Ánh Sao", "Sao Mai", "Hoa Cúc",
             "Mặt Trăng", "Hoa Hồng", "Vườn Xanh")
    data = {side: [] for side in SIDES}
    for i, name in enumerate(names):
        side = "train" if i < 9 else "calibration" if i < 12 else "dev"
        org = "Hội " + name
        examples = [
            (f"{org} quyên góp đúng {i+12} cuốn sách.", f"{org} đã quyên góp {i+12} cuốn sách."),
            (f"{org} trồng đúng {i+20} cây.", f"{org} chỉ trồng {i+10} cây."),
            (f"{org} có {i+8} thành viên.", f"{org} họp vào thứ hai."),
        ]
        for j, (claim, evidence) in enumerate(examples):
            data[side].append(Pair(pair_id=f"SIM-{i}-{j}", group_id=f"GROUP-{i}",
                source_id=f"SOURCE-{i}", split=side, claim=claim, evidence=evidence, label=LABELS[j]))
    return data


def _key(text):
    return " ".join(normalize("NFC", text).casefold().split())


def check_splits(data):
    """Không thay thế duyệt gần trùng, quyền, hoặc giao test của người giữ tập kín."""
    if set(data) != set(SIDES):
        raise ValueError("INVALID_SPLITS")
    roster, counts, owners, pairs = {}, {}, {}, set()
    for side in SIDES:
        for pair in data[side]:
            if pair.split != side or _key(pair.pair_id) in roster:
                raise ValueError("INVALID_SPLIT_OR_DUPLICATE_ID")
            texts = [_key(s) for s in pair.texts()]
            if any(t in {"nei", "none", "n/a", "null", "[nei]", "no evidence", "không có bằng chứng"}
                   or not any(c.isalnum() for c in t) for t in texts):
                raise ValueError("EMPTY_OR_MARKER")
            group = _key(pair.group_id)
            for item in (("group", group), ("source", _key(pair.source_id)),
                         ("text", texts[0]), ("text", texts[1])):
                if owners.setdefault(item, side) != side:
                    raise ValueError("SPLIT_OVERLAP_" + item[0].upper())
            if tuple(texts) in pairs:
                raise ValueError("DUPLICATE_PAIR")
            pairs.add(tuple(texts))
            roster[_key(pair.pair_id)] = [side, pair.source_id, pair.group_id]
        counts[side] = dict(Counter(pair.label for pair in data[side]))
        if set(counts[side]) != set(LABELS):
            raise ValueError("MISSING_CLASS")
    if min(counts["calibration"].values()) < 3 or len(data["train"]) < 5:
        raise ValueError("INSUFFICIENT_FOR_CALIBRATION_OR_KNN")
    return dict(counts=counts, split_manifest_hash=fingerprint(roster))


def _sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _read(name, expected):
    path = INPUT / name
    if path.resolve() != path:
        raise ValueError("REDIRECTED_INPUT")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError("INPUT_HASH_MISMATCH")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=index)


def _approved():
    # Chặn trước mọi thao tác đọc. Đường dẫn đầu vào cố định và không nhận tệp test.
    if not APPROVED_PLAN_SHA256:
        raise ValueError("TRAINING_NOT_APPROVED")
    plan = Plan.model_validate(_read("ke-hoach.json", APPROVED_PLAN_SHA256))
    for mid in ("M09", "M10"):
        folder = INPUT / mid
        files = [folder / n for n in ("model.safetensors", "pytorch_model.bin")
                 if (folder / n).is_file()]
        if (len(files) != 1 or files[0].resolve() != files[0]
                or _sha(files[0]) != getattr(plan, mid + "_sha256")):
            raise ValueError("WEIGHTS_MISSING_OR_MISMATCH_" + mid)
    data = {}
    for side in SIDES:
        items = _read(side + ".json", getattr(plan, side + "_sha256"))
        if not isinstance(items, list):
            raise ValueError("INVALID_SPLIT_FORMAT")
        data[side] = [Pair.model_validate(row) for row in items]
    return data, plan


def _protocol(data, plan):
    split = check_splits(data)
    reference = [dict(pair_id=p.pair_id, pair_hash=pair_hash(*p.texts()), label=p.label)
                 for p in data["dev"]]
    hashes = {s: fingerprint([p.model_dump() for p in data[s]]) for s in SIDES}
    protocol = dict(side="dev" if plan else "synthetic_dev",
                    task="CONTROLLED" if plan else "SYNTHETIC",
                    evidence_mode=plan.evidence_mode if plan else "SIMULATED",
                    dataset_version=plan.dataset_version if plan else "H19-SYNTHETIC-v1",
                    processed_data_hash=fingerprint(hashes), split_manifest_hash=split["split_manifest_hash"],
                    data_gate=plan.data_gate if plan else "NOT_APPLICABLE",
                    data_approval_ref=plan.data_approval_ref if plan else None,
                    reference_hash=fingerprint({p["pair_id"]: p["label"] for p in reference}),
                    inputs_hash=fingerprint({p["pair_id"]: p["pair_hash"] for p in reference}))
    return protocol, reference, split["counts"], hashes


def _write(path, obj):
    raw = json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8")
    digest = sha256(raw).hexdigest()
    if path.is_dir():
        path = path / (digest + ".json")
    with path.open("xb") as stream:
        stream.write(raw)
    return digest


def _xy(rows):
    return [p.texts() for p in rows], [LABELS.index(p.label) for p in rows]


def _fit(mid, data, plan):
    train, labels = _xy(data["train"])
    if mid <= "M07":
        from evaluation.dac_trung import fit_classic
        calibration = _xy(data["calibration"]) if mid == "M03" else None
        return fit_classic(mid, train, labels, seed=SEED, smoke=plan is None, calibration=calibration)
    from evaluation.mang import train_neural
    base = plan is not None and mid in ("M09", "M10")
    return train_neural(mid, train, labels, seed=SEED, smoke=plan is None,
                        model_dir=INPUT / mid if base else None,
                        plan_sha256=APPROVED_PLAN_SHA256 if plan else None,
                        weights_sha256=getattr(plan, mid + "_sha256") if base else None)


def _checkpoint(folder, model, mid, pairs, probabilities, scope):
    """Chỉ nạp lại tệp vừa tự tạo trong thư mục riêng, không nạp checkpoint do CLI chỉ định."""
    import numpy as np
    with TemporaryDirectory(dir=folder) as tmp:
        path = Path(tmp)
        model.save(path)
        if mid <= "M07":
            import joblib
            restored = joblib.load(path / "classic.joblib")
        else:
            from evaluation.mang import load_neural
            restored = load_neural(path)
        again = restored.predict_proba(pairs)
        if (again.shape != (len(pairs), len(LABELS))
                or not np.array_equal(np.argmax(probabilities, axis=1), again.argmax(axis=1))
                or not np.allclose(probabilities, again, rtol=1e-4, atol=1e-6)):
            raise ValueError("CHECKPOINT_RELOAD_MISMATCH")
        _write(path / "schema.json", dict(scope=scope, model_id=mid, label_order=LABELS,
                                           adapter=model.config["adapter"]))
        archive = path / "checkpoint.bin"
        files = sorted(path.iterdir())
        with ZipFile(archive, "x") as bundle:
            for item in files:
                bundle.write(item, item.name)
        digest = _sha(archive)
        archive.rename(folder / "checkpoints" / (digest + ".bin"))
        return digest


def _trial(folder, mid, data, plan, scope, protocol_hash, hashes, env_hash):
    import psutil
    config = dict(scope=scope, plan_sha256=APPROVED_PLAN_SHA256 if plan else None,
                  input_hashes=hashes)
    run = dict(model_id=mid, architecture=MODELS[mid], run_id=folder.name + "-" + mid,
               protocol_hash=protocol_hash, label_order=list(LABELS), seed=SEED,
               started_at=datetime.now(timezone.utc).isoformat(), environment_lock_hash=env_hash,
               adapter="UNAVAILABLE", config=config, status="FAILED")
    pairs = [p.texts() for p in data["dev"]]
    try:
        if mid >= "M08":
            import torch
            if torch.cuda.is_initialized():
                torch.cuda.reset_peak_memory_stats()
        before = perf_counter()
        model = _fit(mid, data, plan)
        train_seconds = perf_counter() - before
        config.update(model.config)
        run["adapter"] = config["adapter"]
        if mid >= "M08":
            config["train_tokenization"] = model.last_inputs
            if len(model.last_inputs) != len(data["train"]) or any(t["truncated"] for t in model.last_inputs):
                raise ValueError("INPUT_INTEGRITY_LOST")
        before = perf_counter()
        output = model.predict_proba(pairs).tolist()
        elapsed = perf_counter() - before
        if len(output) != len(pairs) or any(error(row) for row in output):
            raise ValueError("INVALID_PREDICTIONS")
        ram = psutil.Process().memory_info()
        vram = torch.cuda.max_memory_allocated() if model.device.startswith("cuda") else 0
        run["resources"] = dict(train_seconds=train_seconds, inference_seconds=elapsed,
                                peak_ram_bytes=getattr(ram, "peak_wset", ram.rss),
                                peak_vram_bytes=vram, device=model.device)
        if mid >= "M08":
            config["dev_tokenization"] = model.last_inputs
            if len(model.last_inputs) != len(pairs) or any(t["truncated"] for t in model.last_inputs):
                raise ValueError("INPUT_INTEGRITY_LOST")
        digest = _checkpoint(folder, model, mid, pairs, output, scope)
        calibration = dict(method="native" if mid <= "M06" else "softmax")
        if mid == "M03":
            calibration = dict(method="platt", fit="separate_calibration",
                               fit_manifest_hash=hashes["calibration"])
        predictions = [dict(pair_id=p.pair_id, pair_hash=pair_hash(*p.texts()),
                            integrity_preserved=True, value=value)
                       for p, value in zip(data["dev"], output, strict=True)]
        run.update(status="SUCCESS", calibration=calibration, predictions=predictions,
                   checkpoint_version=folder.name, checkpoint_sha256=digest)
    except Exception as exc:
        # Giữ mẫu số và lỗi từng kiến trúc, không in dữ liệu hoặc đường dẫn trong ngoại lệ.
        code = str(exc)
        run["error"] = code if re.fullmatch(r"[A-Z][A-Z0-9_]{1,90}", code) else type(exc).__name__
        run["predictions"] = [dict(pair_id=p.pair_id, pair_hash=pair_hash(*p.texts()),
                                   integrity_preserved=False, value=run["error"]) for p in data["dev"]]
    return Run.model_validate(dict(run, config_hash=fingerprint(config))).model_dump()


def _table(folder, report):
    path = folder / "bang.csv"
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["scope", "model_id", "architecture", "status", "dev_n", *METRICS])
        for row in report["models"]:
            metrics = row["evaluation"]["metrics"] if "evaluation" in row else row["metrics"]
            writer.writerow([report["scope"], row["model_id"], row["architecture"], row["status"],
                             report["n"], *(metrics[m] for m in METRICS)])
    return _sha(path)


def execute(*, smoke):
    from threadpoolctl import threadpool_limits
    data, plan = (synthetic(), None) if smoke else _approved()
    protocol, reference, counts, hashes = _protocol(data, plan)
    scope = "SYNTHETIC_ONLY" if smoke else "CONTROLLED_DEV_ONLY"
    folder = WORK / (scope + "-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    if folder.resolve() != folder:
        raise ValueError("REDIRECTED_OUTPUT")
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "runs").mkdir()
    (folder / "checkpoints").mkdir()
    env = dict(python=sys.version, packages={d.name: d.version for d in distributions()},
               files={n: _sha(Path(__file__).with_name(n)) for n in
                      ("huan_luyen.py", "dac_trung.py", "mang.py", "chi_so.py", "thuc_nghiem.py")})
    env_hash = _write(folder / "moi-truong.json", env)
    info_hash = _write(folder / "giao-thuc.json", dict(scope=scope, models=MODELS, seed=SEED, counts=counts,
          protocol=protocol, reference=reference, input_hashes=hashes,
          plan_sha256=APPROVED_PLAN_SHA256 if plan else None))
    entries, models, warnings = [], [], {}
    truth = [(p["pair_id"], p["label"]) for p in reference]
    for mid in MODELS:
        with threadpool_limits(limits=1):
            run = _trial(folder, mid, data, plan, scope, fingerprint(protocol), hashes, env_hash)
        digest = _write(folder / "runs", run)
        if run["config"].get("warnings"):
            warnings[mid] = run["config"]["warnings"]
        entries.append(dict(model_id=mid, run_id=run["run_id"], run_sha256=digest, compare=True))
        if smoke:
            score = pair_metrics(truth, [(p["pair_id"], p["value"]) for p in run["predictions"]],
                                 label_order=run["label_order"], expected_hash=protocol["reference_hash"])
            models.append(dict(model_id=mid, architecture=MODELS[mid], run_sha256=digest,
                               status=run["status"], error=run["error"], evaluation=score))
        gc.collect()
    if smoke:
        report = dict(scope=scope, official_runs=0, eligible=[], n=len(reference), models=models,
                      completed=sum(m["status"] == "SUCCESS" for m in models))
    else:
        manifest = Manifest(protocol=protocol, reference=reference, runs=entries,
                            approvals={}, default_model_id=None)
        path = folder / "manifest.json"
        digest = _write(path, manifest.model_dump())
        report = compare_dev(path, expected_hash=digest)
    report.update(table_sha256=_table(folder, report), input_summary_sha256=info_hash,
                  environment_lock_hash=env_hash, warnings=warnings)
    digest = _write(folder / "ket-qua.json", report)
    return dict(scope=scope, completed=report["completed"], total=len(MODELS),
                report=str(folder / "ket-qua.json"), sha256=digest, warnings=warnings,
                errors={m["model_id"]: m.get("error") or m.get("reason") for m in report["models"]
                        if m["status"] not in ("SUCCESS", "COMPLETE_DEV")})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("thu", "mau", "kiem-tra", "chay-dev"))
    args = parser.parse_args(argv)
    try:
        if args.command == "mau":
            result = {"ke-hoach.json": Plan.model_json_schema(), "pair": Pair.model_json_schema(),
                      "splits": SIDES, "metrics": METRICS, "models": MODELS}
        elif args.command == "kiem-tra":
            data, _ = _approved()
            result = check_splits(data)
        else:
            result = execute(smoke=args.command == "thu")
    except (ValueError, OSError) as exc:
        if isinstance(exc, ValidationError):
            parser.error("INVALID_SCHEMA")
        code = str(exc)
        parser.error(code if code.isidentifier() else type(exc).__name__)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
    return int(bool(result.get("errors")))


if __name__ == "__main__":
    raise SystemExit(main())
