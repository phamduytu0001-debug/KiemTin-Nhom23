"""H19 · S05, S07, QD04, Q5. Chỉ dùng câu tự tạo trong bộ nhớ và tmp_path."""
import csv
from hashlib import sha256
import json
from pathlib import Path
from unicodedata import normalize
from zipfile import ZipFile

import numpy as np
import pytest
from pydantic import ValidationError
from scipy.sparse import isspmatrix_csr

from backend.app.hop_dong import LABELS
from backend.app.tong_hop import pair_hash
from evaluation import huan_luyen as hl
from evaluation.chi_so import METRICS, fingerprint, pair_metrics
from evaluation.dac_trung import PairFeatures
from evaluation.thuc_nghiem import Protocol, compare_dev


def test_smoke_labels_and_splits_not_accepted_as_dev():
    data = hl.synthetic()
    protocol, reference, counts, hashes = hl._protocol(data, None)
    assert [sum(counts[s].values()) for s in hl.SIDES] == [27, 9, 9]
    assert len(set(hashes.values())) == 3
    assert len(reference) == 9 and protocol["data_gate"] == "NOT_APPLICABLE"
    assert reference[0]["pair_hash"] == pair_hash(*data["dev"][0].texts())
    with pytest.raises(ValidationError):
        Protocol.model_validate(protocol)


@pytest.mark.parametrize("side,field,reason", [
    ("dev", "claim", "OVERLAP_TEXT"), ("calibration", "evidence", "OVERLAP_TEXT"),
    ("dev", "source_id", "OVERLAP_SOURCE"), ("calibration", "group_id", "OVERLAP_GROUP"),
    ("dev", "pair_id", "DUPLICATE_ID"),
])
def test_disjoint_splits_after_unicode_normalization(side, field, reason):
    data = hl.synthetic()
    value = normalize("NFD", getattr(data["train"][0], field).upper())
    data[side][0] = data[side][0].model_copy(update={field: "  " + value + " "})
    with pytest.raises(ValueError, match=reason):
        hl.check_splits(data)


def test_no_test_side_or_duplicate_inputs():
    data = hl.synthetic()
    with pytest.raises(ValidationError):
        hl.Pair.model_validate(dict(data["train"][0].model_dump(), split="test"))
    with pytest.raises(ValueError, match="INVALID_SPLITS"):
        hl.check_splits(dict(data, test=[]))
    data["dev"][2] = data["dev"][0].model_copy(update={"pair_id": "new", "label": "NEI"})
    with pytest.raises(ValueError, match="DUPLICATE_PAIR"):
        hl.check_splits(data)


def test_missing_label_marker_and_insufficient_calibration_stop_before_fit():
    data = hl.synthetic()
    data["dev"][2] = data["dev"][2].model_copy(update={"evidence": " [NEI] "})
    with pytest.raises(ValueError, match="MARKER"):
        hl.check_splits(data)
    data["dev"] = [p for p in data["dev"] if p.label != "NEI"]
    with pytest.raises(ValueError, match="MISSING_CLASS"):
        hl.check_splits(data)
    data = hl.synthetic()
    data["calibration"].pop()
    with pytest.raises(ValueError, match="INSUFFICIENT"):
        hl.check_splits(data)


def test_pairfeatures_sparse_nonnegative_and_direction():
    x = [("A không có 3 vé", "A có 4 vé")]
    f = PairFeatures().fit(x)
    matrix = f.transform(x)
    assert isspmatrix_csr(matrix) and matrix.data.min() >= 0
    assert {"3", "4", "không", "a"} <= set(f.tfidf_.vocabulary_)
    u, v, difference, product = np.split(matrix.toarray(), 4, axis=1)
    assert np.allclose(difference, np.abs(u-v)) and np.allclose(product, u*v)
    assert np.allclose(v, np.split(f.transform([x[0][::-1]]).toarray(), 4, axis=1)[0])


def test_svm_platt_never_fits_vocabulary_on_calibration_or_dev(monkeypatch):
    data = hl.synthetic()
    original = PairFeatures.fit
    fitted = []

    def counted(self, X, y=None):
        fitted.append(list(X))
        return original(self, X, y)

    monkeypatch.setattr(PairFeatures, "fit", counted)
    svm = hl._fit("M03", data, None)
    assert fitted == [[p.texts() for p in data["train"]]]
    assert svm.config["frozen_pipeline"] and svm.config["method"] == "sigmoid"
    p = svm.predict_proba([row.texts() for row in data["dev"]])
    assert np.allclose(p.sum(axis=1), 1)


@pytest.mark.parametrize("command", ["kiem-tra", "chay-dev"])
def test_closed_without_reading_data_or_accepting_cli_override(command, monkeypatch, capsys):
    monkeypatch.setattr(hl, "APPROVED_PLAN_SHA256", None)
    monkeypatch.setattr(hl, "_read", lambda *a: pytest.fail("Không được mở tệp"))
    with pytest.raises(SystemExit):
        hl.main([command])
    assert "TRAINING_NOT_APPROVED" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        hl.main(["thu", "--data", "anything"])


def test_plan_pin_and_every_input_checked_before_training(tmp_path, monkeypatch):
    # Mô phỏng giao thức đọc bằng byte tự tạo, không gọi lệnh chay-dev.
    monkeypatch.setattr(hl, "INPUT", tmp_path)
    data = hl.synthetic()
    plan = dict(dataset="ViFactCheck", dataset_version="fixture", evidence_mode="fixture",
                data_gate="PASS", data_approval_ref="fixture", training_approval_ref="fixture",
                split_approval_ref="fixture")
    for side in hl.SIDES:
        plan[side + "_sha256"] = hl._write(tmp_path / (side + ".json"),
                                          [p.model_dump() for p in data[side]])
    for mid in ("M09", "M10"):
        (tmp_path / mid).mkdir()
        path = tmp_path / mid / "model.safetensors"
        path.write_bytes(mid.encode())
        plan[mid + "_sha256"] = hl._sha(path)
    pin = hl._write(tmp_path / "ke-hoach.json", plan)
    monkeypatch.setattr(hl, "APPROVED_PLAN_SHA256", "f" * 64)
    with pytest.raises(ValueError, match="INPUT_HASH_MISMATCH"):
        hl._approved()
    monkeypatch.setattr(hl, "APPROVED_PLAN_SHA256", pin)
    rows, checked = hl._approved()
    assert rows == data
    protocol = Protocol.model_validate(hl._protocol(rows, checked)[0])
    assert protocol.side == "dev"
    (tmp_path / "dev.json").write_bytes(b"[]")
    with pytest.raises(ValueError, match="INPUT_HASH_MISMATCH"):
        hl._approved()
    (tmp_path / "M09/model.safetensors").write_bytes(b"wrong")
    with pytest.raises(ValueError, match="MISMATCH_M09"):
        hl._approved()


def test_classics_smoke_reloads_and_recomputes_five_metrics(tmp_path, monkeypatch):
    monkeypatch.setattr(hl, "WORK", tmp_path)
    monkeypatch.setattr(hl, "MODELS", {k: v for k, v in hl.MODELS.items() if k < "M08"})
    monkeypatch.setattr(hl, "_approved", lambda: pytest.fail("Dữ liệu bên ngoài"))
    result = hl.execute(smoke=True)
    path = Path(result["report"])
    assert hl._sha(path) == result["sha256"] and result["completed"] == 7
    report = json.loads(path.read_bytes())
    assert report["scope"] == "SYNTHETIC_ONLY"
    assert report["official_runs"] == 0 and report["eligible"] == []
    assert not (path.parent / "manifest.json").exists()
    with pytest.raises(ValueError, match="INVALID_MANIFEST"):
        compare_dev(path, expected_hash=result["sha256"])
    with (path.parent / "bang.csv").open(encoding="utf-8-sig") as stream:
        table = list(csv.DictReader(stream))
    assert len(table) == 7 and all(row["scope"] == "SYNTHETIC_ONLY" for row in table)
    assert hl._sha(path.parent / "bang.csv") == report["table_sha256"]
    truth = {p.pair_id: p.label for p in hl.synthetic()["dev"]}
    for model in report["models"]:
        raw = (path.parent / "runs" / (model["run_sha256"] + ".json")).read_bytes()
        assert sha256(raw).hexdigest() == model["run_sha256"]
        run = json.loads(raw)
        assert run["config_hash"] == fingerprint(run["config"])
        if run["model_id"] == "M03":
            assert run["calibration"]["fit"] == "separate_calibration"
        ckpt = path.parent / "checkpoints" / (run["checkpoint_sha256"] + ".bin")
        assert hl._sha(ckpt) == run["checkpoint_sha256"]
        with ZipFile(ckpt) as bundle:
            assert json.loads(bundle.read("schema.json"))["scope"] == "SYNTHETIC_ONLY"
        score = pair_metrics(truth.items(), [(p["pair_id"], p["value"]) for p in run["predictions"]],
                             label_order=LABELS, expected_hash=fingerprint(truth))
        assert tuple(score["metrics"]) == METRICS and score["predicted"] == score["n"] == 9
        assert model["evaluation"]["metrics"] == score["metrics"]


def test_incomplete_predictions_fail_without_losing_other_runs(tmp_path, monkeypatch):
    class Missing:
        config = {"adapter": "fixture"}

        def predict_proba(self, pairs):
            return np.empty((0, 3))

    original = hl._fit
    monkeypatch.setattr(hl, "WORK", tmp_path)
    monkeypatch.setattr(hl, "MODELS", {k: hl.MODELS[k] for k in ("M01", "M02")})
    monkeypatch.setattr(hl, "_fit", lambda mid, d, p: Missing() if mid == "M01" else original(mid, d, p))
    result = hl.execute(smoke=True)
    assert result["completed"] == 1 and result["errors"] == {"M01": "INVALID_PREDICTIONS"}
    bad, other = json.loads(Path(result["report"]).read_bytes())["models"]
    assert bad["evaluation"]["metrics"] == dict.fromkeys(METRICS)
    assert len(bad["evaluation"]["failures"]) == bad["evaluation"]["n"] == 9
    assert other["status"] == "SUCCESS" and other["evaluation"]["coverage"] == 1
