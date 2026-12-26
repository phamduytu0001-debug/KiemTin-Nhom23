"""H-31. mDeBERTa học thêm trên đoạn do hệ thống tự tìm, người đọc chính của bước kết luận từ báo.

Mã hóa và mạng giống nli_demo, chỉ thay trọng số. Bản gốc trong nli_demo giữ nguyên để làm mốc đối chiếu.
Không thuộc mười mô hình của phần thực nghiệm. Cách học ở evaluation/hoc_doan_tim.py.
"""
import json
from pathlib import Path
import sys
from threading import Lock

from . import nli_demo
from .hop_dong import LABELS

_ROOT = Path(__file__).resolve().parents[2]
META = json.loads((_ROOT / "M04/mo_hinh_doc.json").read_bytes())
_FILE = _ROOT / "runtime/mo-hinh-doc" / META["sha256"][:12] / "model.safetensors"
_lock = Lock()
_engine = None


def info() -> dict:
    engine = _engine
    return dict(name=META["name"], revision=META["sha256"], limit=nli_demo._LIMIT, labels=list(LABELS),
                device=engine.device if engine else None, loaded=engine is not None,
                limitations="Học thêm trên phần học ViFactCheck. Độ tự tin đã hiệu chỉnh trên 360 câu riêng, "
                            "không phải xác suất tin đúng.")


class _Engine(nli_demo._Engine):
    def __init__(self):
        from hashlib import file_digest
        with _FILE.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != META["sha256"]:
                raise ValueError
        super().__init__()
        from safetensors.torch import load_file
        self.model.load_state_dict(load_file(str(_FILE)), strict=True)
        self.model.eval()


def predict(claim: str, passage: str, *, on_ready=None) -> tuple[float, float, float]:
    """Trả về SUPPORTED, REFUTED, NEI, chưa hiệu chỉnh."""
    return nli_demo.run(sys.modules[__name__], claim, passage, on_ready)


def calibrated(scores, temperature=None):
    """Hiệu chỉnh nhiệt độ (S05 mục 34). Lũy thừa 1/T rồi chuẩn hóa bằng đúng phép chia logit cho T."""
    powered = [max(p, 1e-12) ** (1 / (temperature or META["temperature"])) for p in scores]
    return [p / sum(powered) for p in powered]
