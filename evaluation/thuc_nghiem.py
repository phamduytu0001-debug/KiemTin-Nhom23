"""S05 §30–37, S07 §28 và D216. Đối soát ngoại tuyến, chỉ nhận Controlled Verification dev.

Không tham số chỉ in khung trống. --manifest <tệp JSON> --sha256 <SHA-256 byte từ sổ độc lập>
đọc Manifest, runs/<sha256>.json và checkpoints/<sha256>.bin bên cạnh manifest. Checkpoint
là một gói có thể gồm nhiều thành phần, chỉ băm byte, không giải nén hay chạy. Manifest
ấn định trước một lần chạy để so sánh cho mỗi model, giữ cả lần thử khác và lần hỏng.

protocol_hash = fingerprint(protocol), config_hash = fingerprint(config) bằng chi_so.
reference_hash ghim ánh xạ ID → nhãn, inputs_hash ghim ID → pair_hash của hai chuỗi trước
adapter. Ví dụ dựng gói ở tests/test_thuc_nghiem.py. Bên giữ sổ phải kiểm tra quyền,
nội dung, giao tập và nguồn phê duyệt độc lập. Đối soát không cấp quyền hay cập nhật registry.
"""
import argparse
from collections import Counter
from datetime import datetime
from hashlib import file_digest, sha256
import json
from pathlib import Path
import sys
from typing import Annotated, Literal

from pydantic import Field, ValidationError

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.hop_dong import Contract, Text, LABELS
from evaluation.chi_so import METRICS, fingerprint, index, pair_metrics


MODELS = {
    "M01": "Logistic Regression", "M02": "Multinomial Naive Bayes", "M03": "Linear SVM",
    "M04": "Decision Tree", "M05": "Random Forest", "M06": "K-Nearest Neighbors",
    "M07": "Multi-Layer Perceptron", "M08": "BiLSTM", "M09": "PhoBERT-base",
    "M10": "XLM-RoBERTa-base",
}

Hash = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
ModelID = Annotated[str, Field(pattern=r"^M(0[1-9]|10)$")]


class Protocol(Contract):
    side: Literal["dev"]
    task: Literal["CONTROLLED"]
    evidence_mode: Text
    dataset_version: Text
    processed_data_hash: Hash
    split_manifest_hash: Hash
    reference_hash: Hash
    inputs_hash: Hash
    data_gate: Literal["PASS"]
    data_approval_ref: Text


class Reference(Contract):
    pair_id: Text
    pair_hash: Hash
    label: Literal["SUPPORTED", "REFUTED", "NEI"]


class Entry(Contract):
    model_id: ModelID
    run_id: Text
    run_sha256: Hash
    compare: bool


class Approval(Contract):
    deployment_status: Literal["APPROVED"]
    run_sha256: Hash
    checkpoint_sha256: Hash
    approval_ref: Text
    calibration_review_ref: Text
    devices: list[Text] = Field(min_length=1)


class Manifest(Contract):
    protocol: Protocol
    reference: list[Reference] = Field(min_length=1)
    runs: list[Entry]
    approvals: dict[ModelID, Approval]
    default_model_id: ModelID | None


class Prediction(Contract):
    pair_id: Text
    pair_hash: Hash
    integrity_preserved: bool
    value: object  # Xác suất hoặc mã lỗi, giữ nguyên kiểu số để chi_so kiểm.


class Calibration(Contract):
    method: Literal["native", "softmax", "platt", "isotonic", "temperature"]
    fit: Literal["train_group_oof", "separate_calibration"] | None = None
    fit_manifest_hash: Hash | None = None


class Resources(Contract):
    train_seconds: float = Field(ge=0)
    inference_seconds: float = Field(ge=0)
    peak_ram_bytes: int = Field(ge=0)
    peak_vram_bytes: int = Field(ge=0)
    device: Text


class Run(Contract):
    model_id: ModelID
    architecture: Text
    run_id: Text
    protocol_hash: Hash
    label_order: list[str]
    seed: int
    started_at: Text
    environment_lock_hash: Hash
    adapter: Text
    config: dict[Text, object] = Field(min_length=1)
    config_hash: Hash
    status: Literal["SUCCESS", "FAILED"]
    error: Text | None = None
    checkpoint_version: Text | None = None
    checkpoint_sha256: Hash | None = None
    resources: Resources | None = None
    calibration: Calibration | None = None
    predictions: list[Prediction] = Field(default_factory=list)


def _read(path, expected, schema):
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ValueError("UNREADABLE_" + schema.__name__.upper()) from exc
    if sha256(data).hexdigest() != expected:
        raise ValueError(schema.__name__.upper() + "_HASH_MISMATCH")
    try:
        # Chặn khóa lặp trong JSON, kể cả bên trong cấu hình và bảng phê duyệt.
        return schema.model_validate(json.loads(data, object_pairs_hook=index))
    except (ValidationError, ValueError, RecursionError) as exc:
        raise ValueError("INVALID_" + schema.__name__.upper()) from exc


def _artifact(folder, relative):
    path = folder / relative
    if path.resolve() != path or not path.is_file():
        raise ValueError("MISSING_OR_REDIRECTED_" + relative.parts[0].upper())
    return path


def _checkpoint(folder, digest):
    path = _artifact(folder, Path("checkpoints") / (digest + ".bin"))
    with path.open("rb") as stream:
        size = path.stat().st_size
        if not size or file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError("CHECKPOINT_HASH_MISMATCH")
        return size


def _calibrated(model_id, calibration):
    if not calibration:
        return False
    if calibration.method in ("native", "softmax"):
        baseline = "softmax" if model_id >= "M07" else "native"
        return (model_id != "M03" and calibration.method == baseline
                and not calibration.fit and not calibration.fit_manifest_hash)
    return bool(calibration.fit and calibration.fit_manifest_hash)


def _evaluate(folder, entry, protocol, truth, inputs):
    record = entry.model_dump()
    try:
        path = _artifact(folder, Path("runs") / (entry.run_sha256 + ".json"))
        run = _read(path, entry.run_sha256, Run)
        if (run.run_id != entry.run_id or run.model_id != entry.model_id
                or run.architecture != MODELS[entry.model_id]):
            raise ValueError("RUN_IDENTITY_MISMATCH")
        if run.protocol_hash != fingerprint(protocol.model_dump()):
            raise ValueError("PROTOCOL_MISMATCH")
        if tuple(run.label_order) != LABELS:
            raise ValueError("CLASS_ORDER")
        if run.config_hash != fingerprint(run.config):
            raise ValueError("CONFIG_MISMATCH")
        if datetime.fromisoformat(run.started_at).tzinfo is None:
            raise ValueError("MISSING_TIMEZONE")
        record.update(run.model_dump(exclude={"config", "predictions", "status"}))
        if run.status == "FAILED":
            return dict(record, status="FAILED", reason=run.error or "UNSPECIFIED_FAILURE")
        if run.error or not run.resources or not run.checkpoint_version or not run.checkpoint_sha256:
            raise ValueError("INCOMPLETE_METADATA")
        if not _calibrated(run.model_id, run.calibration):
            raise ValueError("CALIBRATION_REQUIRED")
        record["checkpoint_bytes"] = _checkpoint(folder, run.checkpoint_sha256)
        predictions = []
        for p in run.predictions:
            if inputs.get(p.pair_id) != p.pair_hash:
                raise ValueError("PAIR_MISMATCH")
            value = p.value
            if not p.integrity_preserved and not (isinstance(value, str) and value.strip()):
                value = "INPUT_INTEGRITY_LOST"
            predictions.append((p.pair_id, value))
        result = pair_metrics(truth.items(), predictions, label_order=run.label_order,
                              expected_hash=protocol.reference_hash)
        record["evaluation"] = result
        if result["failures"]:
            raise ValueError("INCOMPLETE_PREDICTIONS")
        if not result["full_three_class"]:
            raise ValueError("MISSING_CLASS")
        return dict(record, status="COMPLETE_DEV")
    except OSError:
        return dict(record, status="BLOCKED", reason="ARTIFACT_IO")
    except ValueError as exc:
        code = str(exc)
        return dict(record, status="BLOCKED", reason=code if code.isidentifier() else "INVALID_METADATA")


def _report(attempts, approvals, default):
    selected = {a["model_id"]: a for a in attempts if a["compare"]}
    attempted = {a["model_id"] for a in attempts}
    # Một gói checkpoint cho một model. Tránh đếm cùng artifact cho hai kiến trúc.
    checkpoints = Counter(a["checkpoint_sha256"] for a in selected.values() if a["status"] == "COMPLETE_DEV")
    rows = []
    eligible = []
    for model_id, architecture in MODELS.items():
        run = selected.get(model_id, {})
        approval = approvals.get(model_id)
        status, reason = run.get("status", "NOT_RUN"), run.get("reason")
        if not run and model_id in attempted:
            status, reason = "BLOCKED", "NO_SELECTED_RUN"
        if status == "COMPLETE_DEV" and checkpoints[run["checkpoint_sha256"]] > 1:
            status, reason = "BLOCKED", "SHARED_CHECKPOINT"
        complete = status == "COMPLETE_DEV"
        deployment = "NO_APPROVAL"
        if approval:
            deployment = "APPROVAL_MISMATCH"
            if (complete and run["run_sha256"] == approval.run_sha256
                    and run["checkpoint_sha256"] == approval.checkpoint_sha256):
                deployment = "MATCHED_APPROVAL"
                eligible.append(model_id)
        rows.append(dict(model_id=model_id, architecture=architecture, run_id=run.get("run_id"),
                         status=status, reason=reason,
                         metrics=run["evaluation"]["metrics"] if complete else dict.fromkeys(METRICS),
                         deployment=deployment))
    count = sum(row["status"] == "COMPLETE_DEV" for row in rows)
    return dict(scope="CONTROLLED_DEV_ONLY", models=rows, completed=count, attempts=attempts,
                d216=dict(eligible=eligible, shortfall=max(0, 4-len(eligible)),
                          default_model_id=default, default_eligible=default in eligible,
                          selection_covered=len(eligible) >= 4 and default in eligible,
                          approvals={k: v.model_dump() for k, v in approvals.items()}))


def compare_dev(manifest_path, *, expected_hash):
    """Kiểm từng run riêng. Lỗi sổ chung chặn toàn bộ, lỗi run giữ các model còn lại."""
    path = Path(manifest_path).resolve()
    m = _read(path, expected_hash, Manifest)
    truth = index((p.pair_id, p.label) for p in m.reference)
    inputs = {p.pair_id: p.pair_hash for p in m.reference}
    if fingerprint(truth) != m.protocol.reference_hash or fingerprint(inputs) != m.protocol.inputs_hash:
        raise ValueError("REFERENCE_MISMATCH")
    index((r.run_id, r) for r in m.runs)
    index((r.run_sha256, r) for r in m.runs)
    index((r.model_id, r) for r in m.runs if r.compare)
    attempts = [_evaluate(path.parent, r, m.protocol, truth, inputs) for r in m.runs]
    report = _report(attempts, m.approvals, m.default_model_id)
    report.update(manifest_sha256=expected_hash, protocol=m.protocol.model_dump(),
                  protocol_hash=fingerprint(m.protocol.model_dump()), n=len(truth))
    return report


def deployment_catalog(manifest_path, *, expected_hash):
    """Chỉ xuất danh mục ứng viên từ các dòng đã đối soát. Không tự cài hay tự duyệt."""
    from backend.app.xac_minh import Catalog, Deployment
    result = compare_dev(manifest_path, expected_hash=expected_hash)
    selection = result["d216"]
    models = []
    for run in result["attempts"]:
        mid = run["model_id"]
        if not run["compare"] or mid not in selection["eligible"]:
            continue
        protocol = result["protocol"]
        approval = selection["approvals"][mid]
        models.append(Deployment(
            model_id=mid, architecture=run["architecture"], run_sha256=run["run_sha256"],
            checkpoint_sha256=run["checkpoint_sha256"], checkpoint_version=run["checkpoint_version"],
            adapter=run["adapter"], calibration=run["calibration"]["method"],
            dataset_version=protocol["dataset_version"], split_manifest_hash=protocol["split_manifest_hash"],
            approval_ref=approval["approval_ref"], calibration_review_ref=approval["calibration_review_ref"],
            devices=tuple(approval["devices"]), deployment_status=approval["deployment_status"],
            is_default=mid == selection["default_model_id"]))
    if not models:
        raise ValueError("NO_DEPLOYABLE_MODELS")
    return Catalog(manifest_sha256=expected_hash, protocol_hash=result["protocol_hash"], models=tuple(models))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--sha256", type=str.lower)
    args = parser.parse_args(argv)
    if (args.manifest is None) != (args.sha256 is None):
        parser.error("Cần cả --manifest và --sha256")
    try:
        report = compare_dev(args.manifest, expected_hash=args.sha256) if args.manifest else _report([], {}, None)
    except (ValueError, OSError) as exc:
        parser.error(str(exc) if isinstance(exc, ValueError) else "ARTIFACT_IO")
    print(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2))
    return int(args.manifest is not None and report["completed"] != len(MODELS))


if __name__ == "__main__":
    raise SystemExit(main())
