"""H-25. Kiểm cách tính trên dữ liệu tự tạo và ma trận tính tay."""
import numpy as np
import pytest
from sklearn.metrics import f1_score

from evaluation import huan_luyen as hl
from evaluation import phan_tich_h25 as a

DEV = hl.synthetic()["dev"]


def sure(label):
    return [.9 if x == label else .05 for x in hl.LABELS]


def test_f1_matches_sklearn_with_missing_class():
    rng = np.random.default_rng(3)
    for high in (2, 3):
        t, p = rng.integers(0, 3, 60), rng.integers(0, high, 60)
        cells = a.group_matrices(t, p, ["g"] * 60).sum(0)
        assert a.f1_from(cells) == pytest.approx(f1_score(t, p, average="macro", labels=[0, 1, 2], zero_division=0))


def test_baseline_interval_flagged_rows_and_choice():
    perfect = {p.pair_id: sure(p.label) for p in DEV}
    wrong = dict(perfect, **{DEV[0].pair_id: sure("NEI")})
    rows, samples = a.analyse(DEV, dict(M01=wrong, M02=perfect), "SUPPORTED", {DEV[0].pair_id})
    assert rows["BASELINE"]["metrics"]["accuracy"] == pytest.approx(1/3)
    assert rows["BASELINE"]["metrics"]["f1_macro"] == pytest.approx(1/6)
    assert rows["M02"]["f1_interval"] == [1., 1.] and rows["M01"]["metrics"]["accuracy"] == pytest.approx(8/9)
    assert rows["M01"]["f1_interval"][0] < rows["M01"]["f1_interval"][1]
    assert rows["M01"]["without_flagged"] == dict(n=8, metrics=rows["M02"]["without_flagged"]["metrics"])
    assert a.choose(rows) == "M02" and len(samples["M01"]) == a.ROUNDS
    again, _ = a.analyse(DEV, dict(M01=wrong), "SUPPORTED")
    assert again["M01"]["f1_interval"] == rows["M01"]["f1_interval"]


def test_tie_uses_log_loss_and_missing_prediction_fails():
    good = {p.pair_id: sure(p.label) for p in DEV}
    soft = {k: [.5 if v == .9 else .25 for v in row] for k, row in good.items()}
    rows, _ = a.analyse(DEV, dict(M01=soft, M09=good), "NEI")
    assert a.choose(rows) == "M09"
    with pytest.raises(ValueError, match="INCOMPLETE"):
        a.analyse(DEV, dict(M01={**good, DEV[0].pair_id: "NLI_OVERFLOW"}), "NEI")


def test_only_h25_run_folder_is_read(tmp_path):
    with pytest.raises(ValueError, match="WRONG_RUN"):
        a.run(tmp_path)
