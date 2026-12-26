"""Gợi ý quan hệ giữa hai câu cho demo ngoại tuyến, tách khỏi registry S05."""
from hashlib import file_digest, sha256
import json
from math import isfinite
from pathlib import Path
import sys
from threading import Lock

from .hop_dong import LABELS

_ROOT = Path(__file__).resolve().parents[2]
_NAME = "MoritzLaurer/mDeBERTa-v3-base-mnli-xnli"
_REVISION = "8adb042d524ecd5c26d3e3ba0e3fbcf7e2d0864c"
_PIN = "dd9913d4784b3bfa66bbc957ba0b21f12170f30984b226bfe7252cc948800f28"
_ORDER = {0: "entailment", 1: "neutral", 2: "contradiction"}
_LIMIT = 512
_lock = Lock()
_engine = None


def info() -> dict:
    engine = _engine
    return dict(name=_NAME, revision=_REVISION, license="MIT", limit=_LIMIT,
                labels=list(LABELS), device=engine.device if engine else None,
                loaded=engine is not None,
                limitations="Mô hình demo ngoài 10 mô hình chính thức. Chỉ so sánh đoạn và mệnh đề. "
                            "Xác suất chưa hiệu chuẩn. Không dùng làm nhãn chuẩn.")


def _checked_folder():
    raw = (_ROOT / "M02/lab/nli.json").read_bytes()
    if sha256(raw).hexdigest() != _PIN:
        raise ValueError
    meta = json.loads(raw)
    if (meta["name"], meta["revision"], meta["license"]) != (_NAME, _REVISION, "mit"):
        raise ValueError
    folder = _ROOT / "runtime/lab/nli"
    # Không cho bộ nạp dùng cấu hình hay mã ngoài sáu tệp đã ghim.
    if {p.name for p in folder.iterdir()} != meta["files"].keys():
        raise ValueError
    for name, record in meta["files"].items():
        path = folder / name
        if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size != record["size"]:
            raise ValueError
        with path.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != record["sha256"]:
                raise ValueError
    return folder


class _Engine:
    def __init__(self):
        folder = _checked_folder()
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        options = dict(local_files_only=True, trust_remote_code=False)
        self.tokenizer = AutoTokenizer.from_pretrained(folder, **options)
        model = AutoModelForSequenceClassification.from_pretrained(
            folder, use_safetensors=True, dtype="auto", **options)
        if model.config.id2label != _ORDER or LABELS != ("SUPPORTED", "REFUTED", "NEI"):
            raise ValueError
        if min(model.config.max_position_embeddings, self.tokenizer.model_max_length) != _LIMIT:
            raise ValueError
        self.torch = torch
        self.device = "cuda:0" if torch.cuda.is_available() else "cpu"
        if self.device == "cpu":
            model = model.float()
        self.model = model.eval().to(self.device)

    def scores(self, passage, claim):
        enc = self.tokenizer(passage, claim, truncation=False, return_tensors="pt", verbose=False)
        if enc["input_ids"].shape[1] > _LIMIT:
            return None
        with self.torch.inference_mode():
            logits = self.model(**enc.to(self.device)).logits.float()
            if logits.shape != (1, 3) or not self.torch.isfinite(logits).all().item():
                raise ValueError
            return logits.softmax(-1)[0].cpu().tolist()


def predict(claim: str, passage: str, *, on_ready=None) -> tuple[float, float, float]:
    """Dùng đoạn làm tiền đề. Trả về SUPPORTED, REFUTED, NEI hoặc mã lỗi cố định."""
    return run(sys.modules[__name__], claim, passage, on_ready)


def run(space, claim, passage, on_ready):
    """Phần chung cho mọi mô hình demo. space giữ _lock, _engine và _Engine, scores trả SUPPORTED, NEI, REFUTED."""
    for text in (claim, passage):
        if type(text) is not str or not text.strip() or any(0xD800 <= ord(c) <= 0xDFFF for c in text):
            raise ValueError("NLI_INPUT")
        if len(text) > 30_000:
            raise ValueError("NLI_OVERFLOW")
    with space._lock:
        if space._engine is None:
            try:
                space._engine = space._Engine()
            except MemoryError:
                raise RuntimeError("NLI_OOM") from None
            except Exception:
                raise RuntimeError("NLI_UNAVAILABLE") from None
        if on_ready is not None:
            on_ready()  # Điểm dừng an toàn sau nạp, trước khi chạy suy luận.
        try:
            row = space._engine.scores(passage, claim)
            if row is not None:
                entailment, neutral, contradiction = row
                if not all(isfinite(p) and 0 <= p <= 1 for p in row) or abs(sum(row) - 1) > 1e-5:
                    raise ValueError
                return entailment, contradiction, neutral
        except (MemoryError, space._engine.torch.OutOfMemoryError):
            raise RuntimeError("NLI_OOM") from None
        except Exception:
            raise RuntimeError("NLI_INFERENCE") from None
        raise ValueError("NLI_OVERFLOW")
