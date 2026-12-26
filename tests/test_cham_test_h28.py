"""H-28. Chốt chặn và quy tắc lọc của lượt chấm test, dùng dữ liệu tự tạo. Không đọc test thật."""
import json
from types import SimpleNamespace

import pytest

from backend.app.hop_dong import LABELS
from evaluation import cham_test as c


def pair(i, claim, evidence="đoạn", group=None):
    return c.Pair(dict(pair_id=f"p{i}", group_id=group or f"g{i}", claim=claim, evidence=evidence, label=LABELS[i % 3]))


def test_near_duplicates_are_marked_with_the_side_they_match():
    data = dict(train=[pair(0, "Giá xăng TĂNG", "đoạn học")], calibration=[pair(1, "khác", "bằng chứng chung")], dev=[])
    near = lambda a, b: [(x, x) for x in set(a) & set(b)]
    rows = [pair(5, "giá xăng  tăng"), pair(6, "mới", "bằng chứng chung"), pair(7, "mới hẳn", "riêng")]
    assert c.near_ids(rows, data, near) == {"p5": ["train_claim"], "p6": ["calibration_evidence"]}


def test_main_score_excludes_near_duplicates_and_keeps_the_full_score():
    rows = [pair(i, f"câu {i}") for i in range(6)]
    right = {p.pair_id: [float(p.label == x) for x in LABELS] for p in rows}
    wrong = {**right, "p0": [0., 1., 0.]}
    clean, main, full = c.summarise(rows, {"p0": ["train_claim"]}, dict(M09=wrong, M01=right), LABELS[0])
    assert len(clean) == 5 and main["M09"]["metrics"]["accuracy"] == 1
    assert full["M09"]["accuracy"] == 5 / 6 and full["M01"]["accuracy"] == 1
    assert main["M01"]["m09_minus_this_f1_interval"] == [0., 0.]


def test_opening_needs_the_locked_protocol_and_happens_once(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "WORK", tmp_path)
    monkeypatch.setattr(c, "read_test", lambda lock: pytest.fail("đã đọc test"))
    monkeypatch.setattr(c, "LOCK", tmp_path / "khoa.json")
    c.LOCK.write_text("{}")
    with pytest.raises(ValueError, match="PROTOCOL_CHANGED"):
        c.open_test()
    assert not (tmp_path / "da-mo.json").exists()
    monkeypatch.setattr(c, "locked", lambda: ({}, "moi"))
    monkeypatch.setattr(c, "RESULT", tmp_path / "kq.json")
    (tmp_path / "da-mo.json").write_text(json.dumps(dict(protocol_sha256="cu")))
    with pytest.raises(ValueError, match="OPENED_UNDER_OTHER_PROTOCOL"):
        c.open_test()
    c.RESULT.write_text("{}")
    with pytest.raises(ValueError, match="ALREADY_SCORED"):
        c.open_test()


def test_package_with_wrong_hash_is_never_loaded(tmp_path):
    bad = tmp_path / "goi.bin"
    bad.write_bytes(b"x")
    with pytest.raises(ValueError, match="PACKAGE_M01"):
        c.predict("M01", "0" * 64, bad, [])


def test_eleven_packages_keep_the_model_chosen_on_dev():
    names = c.packages()
    assert len(names) == 11 and names["M10"][0] != names[c.EXTRA][0]
    assert json.loads(c.H25.read_bytes())["chosen_on_dev"] == "M09"
