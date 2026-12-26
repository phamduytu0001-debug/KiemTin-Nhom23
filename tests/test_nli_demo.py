"""Kiểm giao diện NLI demo, không yêu cầu cài torch hoặc có trọng số trên máy kiểm thử."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from types import SimpleNamespace

import pytest

from backend.app import nli_demo as demo, phobert_demo as phobert


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(demo, "_engine", None)
    monkeypatch.setattr(phobert, "_engine", None)


def test_load_once_and_reorder(monkeypatch):
    calls = []

    class Engine:
        device = "cpu"

        def __init__(self):
            calls.append("load")

        def scores(self, premise, hypothesis):
            calls.append((premise, hypothesis))
            return [.12, .18, .70]

    monkeypatch.setattr(demo, "_Engine", Engine)
    assert demo.info()["loaded"] is False and demo.info()["device"] is None
    assert demo.info()["labels"] == ["SUPPORTED", "REFUTED", "NEI"]
    assert not calls
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(demo.predict, ["mệnh đề"] * 8, ["đoạn"] * 8))
    assert calls == ["load"] + [("đoạn", "mệnh đề")] * 8
    assert rows == [(.12, .70, .18)] * 8
    assert demo.info()["loaded"] and demo.info()["device"] == "cpu"


@pytest.mark.parametrize("bad", [None, "  ", 3, "\ud800"])
def test_reject_bad_text_before_load(monkeypatch, bad):
    monkeypatch.setattr(demo, "_Engine", lambda: pytest.fail("Không được nạp mô hình"))
    for pair in [(bad, "đoạn"), ("mệnh đề", bad)]:
        with pytest.raises(ValueError, match="^NLI_INPUT$"):
            demo.predict(*pair)


def test_overflow_before_forward(monkeypatch):
    def tokenize(a, b, **kwargs):
        assert kwargs["truncation"] is False
        return {"input_ids": SimpleNamespace(shape=(1, 513))}

    engine = object.__new__(demo._Engine)
    engine.tokenizer = tokenize
    monkeypatch.setattr(demo, "_engine", engine)
    with pytest.raises(ValueError, match="^NLI_OVERFLOW$"):
        demo.predict("mệnh đề", "đoạn")


@pytest.mark.parametrize("value,code", [
    ([float("nan"), 0., 1.], "NLI_INFERENCE"),
    ([.6, .5, .4], "NLI_INFERENCE"),
    (MemoryError("nội dung riêng"), "NLI_OOM"),
    (RuntimeError("nội dung riêng"), "NLI_INFERENCE"),
])
def test_no_prediction_on_failure(monkeypatch, value, code):
    def scores(*args):
        if isinstance(value, Exception):
            raise value
        return value

    engine = SimpleNamespace(scores=scores, torch=SimpleNamespace(OutOfMemoryError=MemoryError))
    monkeypatch.setattr(demo, "_engine", engine)
    with pytest.raises(RuntimeError, match=f"^{code}$"):
        demo.predict("mệnh đề", "đoạn")


def test_check_local_bytes_before_import(tmp_path, monkeypatch):
    manifest = tmp_path / "M02/lab/nli.json"
    manifest.parent.mkdir(parents=True)
    folder = tmp_path / "runtime/lab/nli"
    folder.mkdir(parents=True)
    payload = b"fixture"
    checkpoint = folder / "model.safetensors"
    checkpoint.write_bytes(payload)
    record = dict(size=len(payload), sha256=sha256(payload).hexdigest())
    raw = json.dumps(dict(name=demo._NAME, revision=demo._REVISION, license="mit",
                          files={checkpoint.name: record})).encode()
    manifest.write_bytes(raw)
    monkeypatch.setattr(demo, "_ROOT", tmp_path)
    monkeypatch.setattr(demo, "_PIN", sha256(raw).hexdigest())
    assert demo._checked_folder() == folder
    checkpoint.write_bytes(b"changed")
    with pytest.raises(RuntimeError, match="^NLI_UNAVAILABLE$"):
        demo.predict("mệnh đề", "đoạn")
    assert not demo.info()["loaded"]


@pytest.mark.parametrize("error,warning", [
    (MemoryError("private"), "thiếu bộ nhớ"),
    (OSError("private"), "Không nạp được AI"),
])
def test_display_numbers_if_model_load_fails(monkeypatch, error, warning):
    from backend.app import kiem_tin
    def fail():
        raise error
    monkeypatch.setattr(phobert, "_Engine", fail)
    report = kiem_tin.check(kiem_tin.EXAMPLES[-1]["text"], progress=lambda *a, **kw: None)
    assert report["counts"]["compared"] == 2 and report["counts"]["predicted"] == 0
    assert any(warning in w for w in report["warnings"])
    assert "private" not in str(report)


def test_overflow_affects_only_its_pair(monkeypatch):
    from backend.app import kiem_tin
    answers = iter([None, [.8, .1, .1]])
    engine = SimpleNamespace(device="cpu", scores=lambda *_: next(answers))
    monkeypatch.setattr(phobert, "_engine", engine)
    report = kiem_tin.check(kiem_tin.EXAMPLES[-1]["text"], progress=lambda *a, **kw: None)
    assert report["counts"]["compared"] == 2 and report["counts"]["predicted"] == 1
    assert report["claims"][0]["model_label"] is None
    assert report["claims"][1]["model_label"] == "SUPPORTED"
    assert any("quá dài" in w for w in report["warnings"])


def test_phobert_label_order_and_unreadable_pairs(monkeypatch):
    engine = object.__new__(phobert._Engine)
    engine.torch = SimpleNamespace(OutOfMemoryError=MemoryError)
    engine.segment = lambda text: text.replace("Hà Nội", "Hà_Nội") if text != "lệch" else "khác hẳn"
    engine.tokenizer = SimpleNamespace(
        tokenize=str.split, convert_tokens_to_ids=lambda words: [3 if w == "lạ" else 10 + len(w) for w in words])
    assert engine.encode("Hà Nội", "một hai") == [0, 16, 2, 2, 13, 13, 2]
    for bad in ("lạ", "lệch", "có <mask>", "dài " * 260):
        assert engine.encode(bad, "đoạn") is None and engine.scores("đoạn", bad) is None
    monkeypatch.setattr(phobert, "_engine", engine)
    with pytest.raises(ValueError, match="^NLI_OVERFLOW$"):
        phobert.predict("lạ", "đoạn")
    engine.scores = lambda passage, claim: (.7, .1, .2)
    assert phobert.predict("câu", "đoạn") == (.7, .2, .1)


def test_segmentation_may_only_join_words_or_move_tones():
    assert phobert.same_text("Hà Nội hòa bình", "Hà_Nội hoà_bình")
    assert not phobert.same_text("tăng 5%", "tăng 6%") and not phobert.same_text("a", "a\t")


def test_phobert_rejects_changed_package(tmp_path, monkeypatch):
    (tmp_path / "neural.json").write_text("{}")
    monkeypatch.setattr(phobert, "_FOLDER", tmp_path)
    with pytest.raises(RuntimeError, match="^NLI_UNAVAILABLE$"):
        phobert.predict("câu", "đoạn")


def test_demo_model_is_the_one_chosen_on_dev():
    result = json.loads((phobert._ROOT / "evaluation/ket_qua_h25.json").read_bytes())
    meta = phobert._META
    assert meta["model_id"] == result["chosen_on_dev"] and meta["run"] == result["run"]
    assert meta["checkpoint_sha256"] == result["runs"][meta["model_id"]]["checkpoint_sha256"]
