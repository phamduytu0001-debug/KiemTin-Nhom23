"""H16. Kiểm thống kê từ Git và điểm tự tạo, không nạp mô hình hoặc dữ liệu riêng."""
from math import log

import pytest

from evaluation import doi_chieu_nli as nli
from evaluation.chi_so import LABELS


def test_raw_counts_against_weighted_sklearn():
    from sklearn.metrics import accuracy_score, precision_recall_fscore_support
    report = nli.summary()
    assert report["labels"] == list(LABELS)
    assert report["official_evaluation"] is report["training_allowed"] is False
    assert report["full_dev_metrics"] is None
    assert (report["n"], report["predicted"], report["matched"], report["disagreed"]) == (576, 575, 424, 151)
    assert report["coverage"] == 575 / 576
    assert report["per_class_on_valid"]["NEI"]["missing"] == report["raw_overflow"] == 1
    assert report["source_by_prediction"] == [[175, 4, 22], [71, 95, 35], [17, 2, 154]]
    assert report["paired_only"] == dict(n=550, agree_raw=407, agree_r1=398, gains=8, losses=17, flips=29)
    raw = nli.read("agreement.json")["dev"]["raw_predictions"]
    source, predicted = zip(*(key.split(" → ") for key in raw))
    weights = list(raw.values())
    p, r, f, _ = precision_recall_fscore_support(source, predicted, labels=list(LABELS),
                                                average="macro", sample_weight=weights, zero_division=0)
    scores = report["descriptive_on_valid"]
    assert scores["log_loss"] is None
    assert scores["accuracy"] == pytest.approx(accuracy_score(source, predicted, sample_weight=weights))
    assert [scores[k + "_macro"] for k in ("precision", "recall", "f1")] == pytest.approx([p, r, f])


def test_missing_class_stays_in_macro():
    result = nli.describe({"NEI → NEI": 1}, dict(SUPPORTED=0, REFUTED=0, NEI=1), 0)
    assert result["descriptive_on_valid"]["f1_macro"] == 1 / 3
    assert "SUPPORTED:NO_PREDICTED_POSITIVE" in result["warnings"]
    assert "REFUTED:ABSENT_IN_VALID_TARGETS" in result["warnings"]


@pytest.mark.parametrize("raw, reason", [
    ({"UNKNOWN → NEI": 1}, "LABELS"), ({"NEI → NEI": True}, "COUNT"),
    ({"NEI → NEI": -1}, "COUNT"), ({"NEI → NEI": 2}, "COVERAGE"),
    ({"SUPPORTED → NEI": 1}, "SOURCE_SUPPORT"),
])
def test_bad_cell(raw, reason):
    with pytest.raises(ValueError, match=reason):
        nli.describe(raw, dict(SUPPORTED=0, REFUTED=0, NEI=1), 0)


def test_pin_mismatch_stops_before_parsing(monkeypatch, tmp_path):
    monkeypatch.setattr(nli, "LAB", tmp_path)
    (tmp_path / "agreement.json").write_bytes(b"bad")
    with pytest.raises(ValueError, match="INPUT_HASH"):
        nli.summary()


def sample(label="REFUTED", scores=None):
    return (dict(Statement="claim", Evidence="passage", original_label="REFUTED"),
            dict(label=label, issue=None, scores=scores))


def test_stored_order_and_no_repair_of_rounded_scores():
    rows = {"a": sample(scores=[.15, .05, .8]), "b": sample(scores=[.2, .2, .599999]),
            "c": (sample()[0], dict(label=None, issue="OVERFLOW"))}
    result = nli.measure(rows, ["SUPPORTED", "NEI", "REFUTED"])
    assert result["valid"] == 1 and result["excluded"] == {"SUM": 1, "OVERFLOW": 1}
    assert result["full_dev_metrics"] is None
    assert result["metrics_on_valid"]["log_loss"] == pytest.approx(-log(.8))
    with pytest.raises(ValueError, match="STORED_LABEL"):
        nli.measure(rows, LABELS)
    with pytest.raises(ValueError, match="CLASS_ORDER"):
        nli.measure(rows, ["NEI"] * 3)


def test_fresh_separate_from_stored_and_no_rescue_after_failure():
    calls = []

    def predict(c, p):
        calls.append((c, p))
        if len(calls) == 2:
            raise ValueError("NLI_OVERFLOW")
        return (.1, .2, .7)

    result = nli.measure({"a": sample(), "b": sample()}, LABELS, predict)
    assert calls == [("claim", "passage")] * 2
    assert result["comparison_n"] == result["label_changes"] == 1
    assert result["excluded"] == {"OVERFLOW": 1} and result["full_dev_metrics"] is None
    assert result["metrics_on_valid"]["log_loss"] == pytest.approx(-log(.2))
    assert b"passage" not in nli.encode(result)


def test_infer_once_does_not_overwrite(monkeypatch, tmp_path):
    from backend.app import nli_demo
    monkeypatch.setattr(nli, "ROOT", tmp_path)
    calls = []
    monkeypatch.setattr(nli_demo, "predict", lambda c, p: calls.append(1) or (.1, .2, .7))
    info = nli.summary()
    nli.infer_once(info, {"a": sample()})
    with pytest.raises(FileExistsError):
        nli.infer_once(info, {"a": sample()})
    assert len(calls) == 1
