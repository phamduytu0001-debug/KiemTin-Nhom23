"""S05 §§23–31, TC-S05-11, 13–16, 20–21, 26. Câu tự tạo, không đánh giá chất lượng."""
import json
import socket

import numpy as np
import pytest
from safetensors.torch import save_file
import torch

from backend.app.hop_dong import LABELS
from evaluation import mang

TRAIN = [
    ("Đội A đạt 5 điểm.", "Đội A đạt 5 điểm."),
    ("Đội A đạt 5 điểm.", "Đội A không đạt 5 điểm."),
    ("Đội A đạt 5 điểm.", "Đội A mặc áo xanh."),
    ("Đội B đạt 2 điểm.", "Đội B đạt 2 điểm."),
    ("Đội B đạt 2 điểm.", "Đội B chỉ đạt 1 điểm."),
    ("Đội B đạt 2 điểm.", "Đội B chưa thi đấu trận cuối."),
]
Y = [0, 1, 2, 0, 1, 2]
PAIRS = [
    ("Đội A đạt 2 điểm.", "Đội A không đạt 2 điểm."),
    ("Đội A đạt 2 điểm.", "Đội A đạt 2 điểm."),
    ("Đội A đạt 2 điểm.", "Nếu trời mưa thì trận đấu sẽ bắt đầu muộn hơn."),
]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("Bộ kiểm không được mở kết nối mạng")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("HF_HUB_DISABLE_TELEMETRY", "1")
    previous = torch.get_num_threads()
    torch.set_num_threads(2)
    try:
        yield
    finally:
        torch.set_num_threads(previous)


@pytest.mark.parametrize("model_id", ["M08", "M09", "M10"])
def test_offline_fit_round_trip_and_pair_order(tmp_path, model_id):
    model = mang.train_neural(model_id, TRAIN, Y, seed=42, smoke=True)
    assert model.device == "cpu" and model.config["smoke"] is True
    assert model.config["label_order"] == list(LABELS)
    assert model.config["initialization"] == "random" and model.config["weights_sha256"] is None
    assert len(model.last_inputs) == len(TRAIN)
    values = model.predict_proba(PAIRS)
    inputs = model.last_inputs
    assert values.shape == (3, 3) and np.isfinite(values).all() and (values >= 0).all()
    np.testing.assert_allclose(values.sum(axis=1), 1)
    assert all(r["token_count"] and not r["truncated"] for r in inputs)
    assert inputs[0]["token_sha256"] != inputs[1]["token_sha256"]
    model.save(tmp_path)
    restored = mang.load_neural(tmp_path)
    assert restored.config == model.config
    np.testing.assert_allclose(restored.predict_proba(PAIRS), values, rtol=0, atol=1e-6)
    assert restored.last_inputs == inputs
    np.testing.assert_allclose(restored.predict_proba([PAIRS[0]])[0], values[0], rtol=0, atol=1e-6)
    if model_id == "M08":
        assert {"không", "chưa", "5"} <= set(restored.vocab)
        assert "mưa" not in restored.vocab and inputs[2]["unknown_count"] > 0
        assert restored.network.encoder.bidirectional and restored.network.embedding.padding_idx == 0
        assert restored.network.head[-1].in_features == 8 * restored.network.encoder.hidden_size
    else:
        assert model.config["source"]["limit"] == (256 if model_id == "M09" else 512)
        assert model.network.config.vocab_size == (64001 if model_id == "M09" else 250002)
        with pytest.raises(ValueError, match="RESERVED_TOKEN"):
            restored.predict_proba([("A", "x </s> x")])
        with pytest.raises(ValueError, match="PAIR_OVERFLOW"):
            restored.predict_proba([("Đội A", "điểm " * 550 + "không đạt.")])


def test_reject_modified_metadata_and_weights(tmp_path):
    model = mang.train_neural("M08", TRAIN, Y, seed=42, smoke=True)
    model.save(tmp_path)
    with pytest.raises(ValueError, match="CHECKPOINT_NOT_EMPTY"):
        model.save(tmp_path)
    path = tmp_path / "neural.json"
    original = path.read_bytes()
    changed = json.loads(original)
    changed["config"]["label_order"].reverse()
    path.write_text(json.dumps(changed), encoding="utf-8")
    with pytest.raises(ValueError, match="NEURAL_CONFIG_MISMATCH"):
        mang.load_neural(tmp_path)
    path.write_bytes(original)
    (tmp_path / "neural.safetensors").write_bytes(b"incomplete")
    with pytest.raises(ValueError, match="NEURAL_ASSET_MISMATCH"):
        mang.load_neural(tmp_path)


@pytest.mark.parametrize("model_id", ["M08", "M09", "M10"])
def test_no_approval_or_mixed_modes(model_id, tmp_path):
    with pytest.raises(PermissionError, match="TRAINING_PLAN_REQUIRED"):
        mang.train_neural(model_id, [], [], seed=42, smoke=False)
    with pytest.raises(ValueError, match="UNEXPECTED_TRAINING_ASSETS"):
        mang.train_neural(model_id, TRAIN, Y, seed=42, smoke=True, model_dir=tmp_path)


def test_invalid_inputs_are_not_nei():
    with pytest.raises(ValueError, match="INVALID_NEURAL_CONFIG"):
        mang.train_neural("M09", TRAIN, Y, seed=42, smoke=1)
    with pytest.raises(ValueError, match="INVALID_TRAIN_LABELS"):
        mang.train_neural("M08", TRAIN, Y[:-1] + [False], seed=42, smoke=True)
    model = mang.train_neural("M08", TRAIN, Y, seed=42, smoke=True)
    with pytest.raises(ValueError, match="INVALID_PAIR"):
        model.predict_proba([("Không tăng", "  ")])
    with torch.no_grad():
        model.network.head[-1].bias.fill_(float("nan"))
    with pytest.raises(ValueError, match="NONFINITE_LOGITS"):
        model.predict_proba(PAIRS)


@pytest.mark.parametrize("filename", ["model.safetensors", "pytorch_model.bin"])
def test_local_encoder_loading_never_replaces_the_head(tmp_path, filename):
    # Chỉ thử bộ nạp bằng tensor tự tạo. Không gọi luồng huấn luyện có phê duyệt.
    with pytest.raises(ValueError, match="BASE_WEIGHTS_REQUIRED"):
        mang._base_weights(tmp_path, "0" * 64)
    path = tmp_path / filename
    fixture = torch.nn.Module()
    fixture.roberta = torch.nn.Linear(2, 2)
    fixture.classifier = torch.nn.Linear(2, 3)
    before = fixture.classifier.weight.detach().clone()
    state = {"roberta.weight": torch.eye(2), "roberta.bias": torch.zeros(2)}
    if filename.endswith(".bin"):
        torch.save(state, path)
    else:
        save_file(state, str(path))
    with pytest.raises(ValueError, match="NEURAL_ASSET_MISMATCH"):
        mang._base_weights(tmp_path, "0" * 64)
    checked = mang._base_weights(tmp_path, mang._digest(path))
    mang._initialize_encoder(fixture, checked)
    assert torch.equal(fixture.roberta.weight, state["roberta.weight"])
    assert torch.equal(fixture.classifier.weight, before)
    other = tmp_path / "other.safetensors"
    save_file({"roberta.weight": torch.eye(2)}, str(other))
    with pytest.raises(ValueError, match="INCOMPLETE_ENCODER"):
        mang._initialize_encoder(fixture, other)
    save_file(fixture.state_dict(), str(other))
    with pytest.raises(ValueError, match="BASE_CHECKPOINT_REQUIRED"):
        mang._initialize_encoder(fixture, other)
