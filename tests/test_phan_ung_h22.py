"""H22 · không nạp gói mô hình hay ngữ liệu riêng."""
from decimal import Decimal
import re

import pytest

from evaluation import phan_ung_h22 as h


def test_reference():
    rows = h.cases()
    for k in range(0, 144, 3):
        trio = rows[k:k+3]
        assert {r["label"] for r in trio} == set(h.LABELS)
        assert len({r["evidence"] for r in trio}) == 1
        for r in trio:
            def parse(s):
                y, v = re.findall(r"\d+(?:,\d+)?", s)
                return y, Decimal(v.replace(",", "."))
            year, limit = parse(r["claim"])
            yr, actual = parse(r["evidence"])
            assert actual != limit
            matches = ("trên" in r["claim"] and actual > limit) or ("dưới" in r["claim"] and actual < limit)
            expected = "NEI" if year != yr else "SUPPORTED" if matches else "REFUTED"
            assert r["label"] == expected


def test_controls():
    rows = h.cases()
    constant = h.summary(rows, [[0, 0, 1]] * 144)
    assert constant["metrics"]["accuracy"] == 1/3
    assert constant["unchanged"] == 48 and constant["both"] == constant["triple"] == 0
    ideal = h.summary(rows, [[float(r["label"] == k) for k in h.LABELS] for r in rows])
    assert ideal["triple"] == ideal["both"] == 48 and ideal["unchanged"] == 0
    assert ideal["metrics"]["f1_macro"] == 1


@pytest.mark.parametrize("bad", [[], [[0, .3, 1]]*144, [[1, 0]]*144])
def test_incomplete(bad):
    with pytest.raises(ValueError):
        h.summary(h.cases(), bad)


def test_pin(monkeypatch, tmp_path):
    monkeypatch.setattr(h, "ROSTER", "0"*64)
    with pytest.raises(ValueError):
        h.cases()
    monkeypatch.setattr(h, "WORK", tmp_path)
    (tmp_path / ("0"*64+".bin")).write_bytes(b"invalid")
    with pytest.raises(ValueError, match="Sai gói"):
        h.infer(tmp_path, dict(model_id="M01", checkpoint_sha256="0"*64), [])


def test_no_silent_rerun(monkeypatch, tmp_path):
    monkeypatch.setattr(h, "WORK", tmp_path)
    monkeypatch.setattr(h, "infer", lambda *args: pytest.fail("Không được nạp lại gói"))
    with pytest.raises(ValueError, match="bản sao H22"):
        h.main()


def test_demo_keeps_failures(monkeypatch, tmp_path):
    from backend.app import kiem_tin
    monkeypatch.setattr(h, "WORK", tmp_path)
    seen = []

    def missing(text, *, online):
        seen.append((text, online))
        raise ValueError("Không có bằng chứng")

    monkeypatch.setattr(kiem_tin, "check", missing)
    h.demo()
    data = h.json.loads((tmp_path / "demo.json").read_bytes())
    assert seen == [(r["claim"], False) for r in h.cases() if r["label"] != "NEI"]
    assert data["n"] == len(data["cases"]) == 96
    assert data["matched"] == data["ai_count"] == data["ai_matched"] == 0
    with pytest.raises(FileExistsError):
        h.demo()
