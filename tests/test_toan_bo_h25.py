"""H-25. Phần chia toàn bộ ViFactCheck và chốt chặn, chỉ dùng dữ liệu tự tạo."""
import json

import pytest

from evaluation import huan_luyen as hl
from evaluation import toan_bo as h


def rows():
    """Dòng nguồn giả theo đúng cột V1, ba nhãn mỗi hội."""
    code = {"SUPPORTED": 0, "REFUTED": 1, "NEI": 2}
    return [dict(sample_id=p.pair_id, group_id=p.group_id, Url=p.source_id, Statement=p.claim,
                 Evidence=p.evidence, labels=code[p.label], side="dev" if p.split == "dev" else "train")
            for part in hl.synthetic().values() for p in part]


def test_assign_keeps_dev_and_moves_whole_groups():
    groups = {"GROUP-9", "GROUP-10", "GROUP-11", "GROUP-13"}
    data = h.assign(rows(), groups)
    assert {s: len(v) for s, v in data.items()} == dict(train=27, calibration=9, dev=9)
    # Nhóm dev không bị chuyển sang hiệu chỉnh dù có tên trong danh sách.
    assert {p.group_id for p in data["dev"]} == {"GROUP-12", "GROUP-13", "GROUP-14"}
    assert data == hl.synthetic()
    assert hl.check_splits(data)["counts"]["train"] == dict(SUPPORTED=9, REFUTED=9, NEI=9)
    with pytest.raises(ValueError, match="UNEXPECTED_SIDE"):
        h.assign([dict(rows()[0], side="test")], set())


def test_screen_sees_only_text_and_near_overlap_never_drops_dev():
    data = hl.synthetic()
    seen = []
    reasons = h.screen(data["dev"], lambda pair: seen.append(pair) or ("X" if "đúng 24" in pair[0] else None))
    assert seen == [p.texts() for p in data["dev"]] and list(reasons.values()) == ["X"]
    dev, train = data["dev"][0], data["train"][0]
    data["train"][0] = train.model_copy(update=dict(claim=dev.claim.upper()))
    same = lambda a, b: [(x, x) for x in set(a) & set(b)]
    dropped = h.near_overlap(data, same)
    assert dropped == {train.pair_id: "NEAR_DEV_CLAIM"}
    kept = h.without(data, dropped)
    assert len(kept["train"]) == 26 and kept["dev"] == data["dev"]


def test_sample_is_deterministic_and_skips_groups():
    train = hl.synthetic()["train"]
    probe = h.sample(train, 6)
    assert probe == h.sample(list(train), 6) and len({p.group_id for p in probe}) == 2
    rest = h.sample(train, 21, skip={p.group_id for p in probe})
    assert len(rest) == 21 and not {p.group_id for p in rest} & {p.group_id for p in probe}


def test_full_training_blocked_before_reading(monkeypatch):
    monkeypatch.setattr(h, "APPROVED", None)
    monkeypatch.setattr(h, "load", lambda: pytest.fail("Không đọc dữ liệu khi chưa duyệt"))
    with pytest.raises(ValueError, match="TRAINING_NOT_APPROVED"):
        h.run()
    for mid, size in (("M10", h.TRIAL_LARGE), ("M01", 4667), (None, h.TRIAL_SMALL)):
        with pytest.raises(ValueError, match="TRIAL_SCOPE"):
            h.trial(mid, size)


def test_reload_uses_training_device_and_restores(monkeypatch):
    torch = pytest.importorskip("torch")
    from evaluation import mang

    class Net:
        moved = None

        def to(self, device):
            self.moved = device

    def fake(folder):
        model = type("M", (), {})()
        model.device, model.network = "cpu", Net()
        return model
    monkeypatch.setattr(mang, "load_neural", fake)
    for cuda, device, moved in ((True, "cuda:0", "cuda:0"), (False, "cpu", None)):
        monkeypatch.setattr(torch.cuda, "is_available", lambda: cuda)
        with h.same_device():
            model = mang.load_neural(None)
        assert (model.device, model.network.moved) == (device, moved)
        assert mang.load_neural is fake


def test_publish_never_replaces(tmp_path):
    path = tmp_path / "a" / "x.json"
    h.publish(path, b"1")
    h.publish(path, b"1")
    with pytest.raises(ValueError, match="VERSION_FIRST"):
        h.publish(path, b"2")
    assert path.read_bytes() == b"1"


def test_lock_is_closed_and_matches_code():
    lock = json.loads(h.LOCK.read_bytes())
    assert not lock["test"]["opened"] and not lock["training_approved"]
    assert lock["rows"] == dict(train=4667, calibration=360, dev=705) and lock["dev_coverage"] == [705, 720]
    assert sum(lock["rows"].values()) + len(lock["dropped_ids"]) == 5061 + 720
    assert lock["models"] == hl.MODELS and lock["seed"] == hl.SEED
    for name, pin in lock["code"].items():
        assert hl._sha(h.ROOT / "evaluation" / name) == pin
    # Gói H20 và dấu duyệt cũ không bị thay.
    assert hl.APPROVED_PLAN_SHA256.startswith("1d37814c") and h.INPUT != hl.INPUT
