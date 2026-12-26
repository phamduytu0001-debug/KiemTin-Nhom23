"""H16 · S05 §35, S07 XIV. Mô tả mức khớp với nhãn nguồn.

raw_predictions của compare.evaluate dùng bằng chứng gốc, trước chỉnh sửa r1.
Mặc định chỉ đọc số đếm Git. --scores kiểm điểm đã lưu. --infer-once chạy riêng
một lượt dev, không ghi văn bản, mã mẫu, điểm từng dòng hay sửa phiếu.
"""
from collections import Counter
from hashlib import sha256
import json
from math import fsum
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "M02/lab"
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
PINS = {
    "agreement.json": "3e2d367c79a960cf0d0473de57eb6f8df6dad5d8e0d7efc46c411dfdf878b55b",
    "r1.json": "55efc9a46860643c0bf221cb320df0d6af1ba721c041994b1685366964a38a66",
    "model.json": "8434bbf22e49710d3d75812fc0850bd61ab598ff3cd3aa30cfb30ca8db47e489",
    "nli.json": "dd9913d4784b3bfa66bbc957ba0b21f12170f30984b226bfe7252cc948800f28",
}
LABELS = ("SUPPORTED", "REFUTED", "NEI")


def read(name):
    pin = PINS[name]
    path = LAB / name
    if path.resolve() != path:
        raise ValueError("INPUT_PATH")
    data = path.read_bytes()
    if sha256(data).hexdigest() != pin:
        raise ValueError("INPUT_HASH " + name)
    return json.loads(data)


def describe(raw, counts, overflow):
    """Hàng là nhãn gốc, cột là nhãn dự đoán. Dùng đủ ba lớp kể cả khi mẫu số bằng 0."""
    keys = {a + " → " + b for a in LABELS for b in LABELS}
    if set(counts) != set(LABELS) or not raw.keys() <= keys:
        raise ValueError("LABELS")
    if any(type(v) is not int or v < 0 for v in (*counts.values(), *raw.values(), overflow)):
        raise ValueError("COUNT")
    matrix = [[raw.get(a + " → " + b, 0) for b in LABELS] for a in LABELS]
    n, valid = sum(counts.values()), sum(raw.values())
    if not valid or valid + overflow != n:
        raise ValueError("COVERAGE")
    warnings = ["NO_PROBABILITIES_IN_COUNTS"]
    if overflow:
        warnings.append("INCOMPLETE_RUN")
    classes = {}
    for i, label in enumerate(LABELS):
        matches = matrix[i][i]
        support = sum(matrix[i])
        predicted = sum(row[i] for row in matrix)
        if support > counts[label]:
            raise ValueError("SOURCE_SUPPORT")
        if not support:
            warnings.append(label + ":ABSENT_IN_VALID_TARGETS")
        if not predicted:
            warnings.append(label + ":NO_PREDICTED_POSITIVE")
        classes[label] = dict(
            source_total=counts[label], missing=counts[label] - support, support=support,
            predicted=predicted, matched=matches,
            precision=matches / predicted if predicted else 0.0,
            recall=matches / support if support else 0.0,
            f1=2 * matches / (support + predicted) if support + predicted else 0.0,
        )
    matched = sum(x["matched"] for x in classes.values())
    rates = {metric + "_macro": fsum(x[metric] for x in classes.values()) / len(LABELS)
             for metric in ("precision", "recall", "f1")}
    return dict(n=n, predicted=valid, coverage=valid/n, raw_overflow=overflow,
                matched=matched, disagreed=valid-matched, labels=list(LABELS),
                source_by_prediction=matrix, per_class_on_valid=classes, warnings=warnings,
                descriptive_on_valid=dict(accuracy=matched/valid, **rates, log_loss=None),
                full_dev_metrics=None)


def summary():
    dev = read("agreement.json")["dev"]
    data, run, model = read("r1.json"), read("model.json"), read("nli.json")
    roster = data["stats"]["dev"]
    if (run["input_sha256"] != data["files"]["blind.jsonl"] or run["revision"] != model["revision"]
            or run["role"] != "triage only" or set(run["order"]) != set(LABELS)
            or run["training_allowed"] is not False or data["training_allowed"] is not False):
        raise ValueError("RUN_SCOPE")
    raw = describe(dev["raw_predictions"], roster["labels"], dev["excluded"]["raw_overflow"])
    # Một dòng vượt ngưỡng ở cả hai bản, không cộng hai lần.
    pair = dev["paired"]
    if (raw["n"] != dev["n"] or dev["n"] != roster["n"]
            or pair["n"] + dev["excluded"]["no_proposal"] != raw["predicted"]
            or pair["agree_raw"] + pair["gains"] - pair["losses"] != pair["agree_r1"]):
        raise ValueError("DEV_TOTALS")
    return dict(version="H16-NLI", scope="DESCRIPTIVE_ONLY", reference="original_label",
                input="dev.raw_predictions", source_sha256=PINS, model=model["name"],
                revision=model["revision"], role=run["role"], token_limit=run["limit"],
                split=data["split"], dev_groups=roster["groups"], held_in_dev=dev["hold"],
                training_allowed=False, official_evaluation=False, **raw,
                paired_only={k: pair[k] for k in ("n", "agree_raw", "agree_r1", "gains", "losses", "flips")},
                no_proposal=dev["excluded"]["no_proposal"], r1_overflow=dev["excluded"]["r1_overflow"])


def dev_pairs():
    """Khóa ghép như M02/lab/build.py:pairs và M02/lab/compare.py:evaluate."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    def checked(name, pin):
        path = ROOT / "runtime/lab/r1" / name
        if path.resolve() != path:
            raise ValueError("PRIVATE_PATH")
        data = path.read_bytes()
        if sha256(data).hexdigest() != pin:
            raise ValueError("PRIVATE_HASH")
        return data

    data, run, dev = read("r1.json"), read("model.json"), read("agreement.json")["dev"]
    checked("blind.jsonl", run["input_sha256"])
    old = checked("nli.jsonl", run["output_sha256"]).splitlines()
    predictions = {item["key"]: item for item in map(json.loads, old)}
    if len(predictions) != run["n"] or len(old) != run["n"]:
        raise ValueError("DUPLICATE_KEY")
    table = pq.read_table(pa.BufferReader(checked("all.parquet", data["files"]["all.parquet"])),
                          filters=[("side", "=", "dev")],
                          columns=["side", "id", "original_label", "Statement", "Evidence"])
    rows, matrix = {}, Counter()
    for row in table.to_pylist():
        if row["side"] != "dev" or row["id"] in rows:
            raise ValueError("DEV_SCOPE")
        obj = dict(claim=row["Statement"], evidence=row["Evidence"])
        key = sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()
        pred = predictions.get(key)
        if pred is None or (pred["label"] is None) != (pred["issue"] == "OVERFLOW"):
            raise ValueError("PAIR_LINK")
        if pred["label"] is not None:
            matrix[row["original_label"] + " → " + pred["label"]] += 1
        rows[row["id"]] = (row, pred)
    if (len(rows) != dev["n"] or matrix != dev["raw_predictions"]
            or Counter(r["original_label"] for r, _ in rows.values()) != data["stats"]["dev"]["labels"]):
        raise ValueError("RAW_MATRIX")
    return rows


def measure(rows, order, predict=None):
    from evaluation.chi_so import error, fingerprint, pair_metrics, EPS
    if sorted(order) != sorted(LABELS):
        raise ValueError("CLASS_ORDER")
    reference, vectors, failures = {}, {}, Counter()
    changed = comparable = 0
    for key, (row, old) in rows.items():
        if predict is None:
            if old["issue"] == "OVERFLOW":
                failures["OVERFLOW"] += 1
                continue
            scores = old.get("scores")
            if isinstance(scores, list) and len(scores) == 3:
                scores = [scores[order.index(label)] for label in LABELS]
        else:
            try:
                scores = predict(row["Statement"], row["Evidence"])
            except ValueError as exc:
                if str(exc) != "NLI_OVERFLOW":
                    raise
                failures["OVERFLOW"] += 1
                continue
        issue = error(scores)
        if issue:
            failures[issue] += 1
            continue
        label = LABELS[scores.index(max(scores))]
        if old["label"] is not None:
            comparable += 1
            changed += label != old["label"]
        vectors[key] = scores
        reference[key] = row["original_label"]
    if predict is None and changed:
        raise ValueError("STORED_LABEL")
    result = dict(n=len(rows), valid=len(reference), excluded=dict(failures),
                  comparison_n=comparable, label_changes=changed, epsilon=EPS,
                  metrics_on_valid=None, full_dev_metrics=None)
    if reference:
        out = pair_metrics(reference.items(), vectors.items(), label_order=LABELS,
                           expected_hash=fingerprint(reference))
        if out["failures"]:
            raise ValueError("SCORE_DRIFT")
        result.update(metrics_on_valid=out["metrics"], source_by_prediction=out["confusion_on_valid"],
                      per_class_on_valid=out["per_class_on_valid"], warnings=out["warnings"])
        if not failures:
            result["full_dev_metrics"] = out["metrics"]
    return result


def encode(result):
    return (json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def infer_once(info, rows):
    from backend.app import nli_demo
    path = ROOT / "TAI_NGUYEN/nghien_cuu/kiem_thu/m03/kiem-H16/doi-chieu-nli-moi.json"
    engine = nli_demo.info()
    if (path.resolve() != path or engine["revision"] != info["revision"]
            or engine["labels"] != list(LABELS) or engine["limit"] != info["token_limit"]):
        raise ValueError("INFERENCE_SCOPE")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Đặt chỗ trước khi suy luận. Nếu gián đoạn, giữ dấu vết để soát thủ công.
    with path.open("xb") as stream:
        result = measure(rows, LABELS, nli_demo.predict)
        header = {k: info[k] for k in ("model", "revision", "role", "reference", "source_sha256",
                                      "labels", "scope", "token_limit", "split", "dev_groups",
                                      "training_allowed", "official_evaluation")}
        output = dict(header, version="H16-NLI-FRESH", input="dev.original_evidence",
                      device=nli_demo.info()["device"], truncated=False, **result)
        stream.write(encode(output))
    return output


if __name__ == "__main__":
    args = sys.argv[1:]
    if args not in ([], ["--scores"], ["--infer-once"]):
        raise SystemExit("Chọn số đếm mặc định, --scores hoặc --infer-once.")
    report = summary()
    if args == ["--scores"]:
        report["stored_rounded_6dp"] = measure(dev_pairs(), read("model.json")["order"])
    elif args == ["--infer-once"]:
        report = infer_once(report, dev_pairs())
    sys.stdout.buffer.write(encode(report))
