"""S05. Biên xác minh từng cặp, giữ lỗi và thứ tự nhãn; không tải checkpoint chưa duyệt."""
from dataclasses import dataclass
from hashlib import file_digest
from math import isfinite
from pathlib import Path
import re
import sys
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .hop_dong import Contract, LABELS, Text, Verification, digest
from .tong_hop import pair_hash


Hash = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class CPUFallback(Contract):
    """D180, DEP-21. Biên nhận do vận hành đối soát trước khi duyệt SHA danh mục."""
    model_id: Text
    checkpoint_sha256: Hash
    adapter: Text
    gpu_device: str = Field(pattern=r"^cuda(:[0-9]+)?$")
    gpu_smoke_sha256: Hash
    gpu_smoke_status: Literal["PASS"]
    cpu_smoke_sha256: Hash
    cpu_smoke_status: Literal["PASS"]
    approval_ref: Text


class Deployment(Contract):
    """S08 D178. Chỉ metadata triển khai, không nhận dự đoán hoặc nhãn từ bộ đo."""
    model_id: str = Field(pattern=r"^M(0[1-9]|10)$")
    architecture: Text
    run_sha256: Hash
    checkpoint_sha256: Hash
    checkpoint_version: Text
    dataset_version: Text
    split_manifest_hash: Hash
    calibration: Text
    calibration_review_ref: Text
    adapter: Text
    devices: tuple[Text, ...] = Field(min_length=1)
    deployment_status: Literal["APPROVED"]
    approval_ref: Text
    is_default: bool
    cpu_fallback: CPUFallback | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def fallback_policy(self):
        f = self.cpu_fallback
        if f and ((f.model_id, f.checkpoint_sha256, f.adapter) !=
                  (self.model_id, self.checkpoint_sha256, self.adapter)
                  or not {"cpu", f.gpu_device}.issubset(self.devices)):
            raise ValueError("FALLBACK_MISMATCH")
        return self


class Catalog(Contract):
    manifest_sha256: Hash
    protocol_hash: Hash
    models: tuple[Deployment, ...] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def identities(self):
        for field in ("model_id", "run_sha256", "checkpoint_sha256"):
            if len({getattr(m, field) for m in self.models}) != len(self.models):
                raise ValueError("DUPLICATE_DEPLOYMENT")
        if sum(m.is_default for m in self.models) > 1:
            raise ValueError("MULTIPLE_DEFAULTS")
        return self


class GPUOutOfMemory(RuntimeError):
    """Adapter báo cạn bộ nhớ GPU theo kiểu lỗi, không đoán từ thông báo."""


class _RegistryError(ValueError):
    """Chỉ dùng mã cố định do registry tạo, không chuyển thông báo gốc của adapter."""
    codes = frozenset({"MISSING_CHECKPOINT", "CHECKPOINT_DRIFT", "INVALID_ADAPTER",
                       "MODEL_DRIFT", "DEVICE_MISMATCH", "GPU_OUT_OF_MEMORY", "HOST_OUT_OF_MEMORY"})


class ModelRegistry:
    """Một worker giữ tối đa một model. Bên vận hành ghim danh mục và cung cấp loader."""
    def __init__(self, store, folder, catalog_sha256, loaders, device):
        self.store = store
        self.folder = Path(folder).resolve(strict=True)
        self.pin = catalog_sha256
        self.device = device
        self.loaders = dict(loaders)
        self.active = self.active_device = self.active_loader = self.predict = None

    @staticmethod
    def register(store, catalog, *, approved_sha256):
        data = catalog.model_dump_json()
        if type(catalog) is not Catalog or digest(data) != approved_sha256:
            raise ValueError("UNAPPROVED_REGISTRY")
        Catalog.model_validate_json(data)
        with store.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS model_registry(
                sha256 TEXT PRIMARY KEY, catalog TEXT NOT NULL)""")
            db.execute("INSERT OR IGNORE INTO model_registry VALUES(?,?)", (approved_sha256,data))
            if db.execute("SELECT catalog FROM model_registry WHERE sha256=?",
                          (approved_sha256,)).fetchone()[0] != data:
                raise ValueError("REGISTRY_DRIFT")

    def resolve(self, model_id=None):
        with self.store.connect(False) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='model_registry'").fetchone():
                raise ValueError("MODEL_UNAVAILABLE")
            row = db.execute("SELECT catalog FROM model_registry WHERE sha256=?", (self.pin,)).fetchone()
        if not row or digest(row[0]) != self.pin:
            raise ValueError("REGISTRY_DRIFT")
        catalog = Catalog.model_validate_json(row[0])
        for m in catalog.models:
            if (m.is_default if model_id is None else model_id == m.model_id):
                if (not isinstance(self.device, str) or not re.fullmatch(r"cpu|cuda(:[0-9]+)?", self.device)
                        or self.device not in m.devices or not callable(self.loaders.get((m.model_id, m.adapter)))):
                    raise ValueError("ADAPTER_OR_DEVICE_UNAVAILABLE")
                return m
        raise ValueError("MODEL_UNAVAILABLE")

    def close(self):
        previous, self.active, self.predict = self.predict, None, None
        self.active_device = self.active_loader = None
        if callable(getattr(previous, "close", None)):
            previous.close()

    def _load(self, model, device, loader):
        path = self.folder / (model.checkpoint_sha256+".bin")
        if path.resolve() != path or not path.is_file() or not path.stat().st_size:
            raise _RegistryError("MISSING_CHECKPOINT")
        # Cả lần chuyển thiết bị phải đọc lại đúng handle đã kiểm, không đổi adapter.
        with path.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != model.checkpoint_sha256:
                raise _RegistryError("CHECKPOINT_DRIFT")
            stream.seek(0)
            loaded = loader(stream, model, device)
        if not callable(loaded):
            raise _RegistryError("INVALID_ADAPTER")
        self.active, self.active_device, self.active_loader, self.predict = model, device, loader, loaded

    def predictor(self, model):
        return _Predictor(self, model)


class _Predictor:
    """Mỗi lượt có trạng thái thiết bị riêng. Tối đa một lần chuyển GPU sang CPU."""
    def __init__(self, registry, model):
        self.registry, self.model = registry, model
        self.pin, self.requested = registry.pin, registry.device
        self.loader = registry.loaders.get((model.model_id, model.adapter))
        self.device = self.requested
        self.fallback_from = self.stopped = None

    def __call__(self, claim, passage):
        if self.stopped:
            raise _RegistryError(self.stopped)
        reg, model = self.registry, self.model
        # PyTorch chỉ có mặt khi loader cần, không import thêm trên luồng CPU.
        while True:
            if (reg.pin != self.pin or reg.device != self.requested or
                    reg.loaders.get((model.model_id, model.adapter)) is not self.loader or
                    reg.resolve(model.model_id) != model):
                raise _RegistryError("MODEL_DRIFT")
            if (reg.active != model or reg.active_device != self.device or
                    reg.active_loader is not self.loader):
                reg.close()
            try:
                if reg.active is None:
                    reg._load(model, self.device, self.loader)
                output = reg.predict(claim, passage)
                if (not isinstance(output, Prediction) or
                        (output.device != self.device and not
                         (output.device is None and self.requested == "cpu"))):
                    raise _RegistryError("DEVICE_MISMATCH")
                return output
            except MemoryError:
                self.stopped = "HOST_OUT_OF_MEMORY"
            except RuntimeError as exc:
                native = getattr(sys.modules.get("torch.cuda"), "OutOfMemoryError", GPUOutOfMemory)
                if not isinstance(exc, (GPUOutOfMemory, native)):
                    raise
                self.stopped = "GPU_OUT_OF_MEMORY"
            # Giải phóng cả traceback của lượt cũ trước khi thử nạp lại.
            reg.close()
            policy = model.cpu_fallback
            if self.stopped != "GPU_OUT_OF_MEMORY" or not policy or self.device != policy.gpu_device:
                raise _RegistryError(self.stopped)
            self.fallback_from, self.device, self.stopped = self.device, "cpu", None


@dataclass(frozen=True)
class Prediction:
    model_id: str
    checkpoint_id: str
    input_hash: str
    labels: tuple[str, ...]
    probabilities: tuple[float, ...]
    integrity_preserved: bool
    device: str | None = None


def probabilities(output, config, expected_hash):
    if (not isinstance(output, Prediction) or output.model_id != config.model_id or
            output.checkpoint_id != config.checkpoint_id or output.input_hash != expected_hash or
            output.integrity_preserved is not True):
        raise ValueError('PAIR_OR_MODEL_DRIFT')
    if len(output.labels) != len(LABELS) or set(output.labels) != set(LABELS):
        raise ValueError('INVALID_LABEL_ORDER')
    values = output.probabilities
    if (len(values) != len(LABELS) or any(type(x) not in (float, int) or not isfinite(x)
            or not 0 <= x <= 1 for x in values) or abs(sum(values) - 1) > 1e-6):
        raise ValueError('INVALID_PROBABILITIES')
    return tuple(float(values[output.labels.index(label)]) for label in LABELS)


def verify_pairs(claim, assessments, config, *, predict=None, success_reason='Đầu vào đã kiểm tra.'):
    """Adapter nhận đúng hai chuỗi, không nhận nhãn chuẩn, tier, ID nguồn hay điểm tổng hợp."""
    results = []
    for item in assessments:
        e = item.evidence
        if e.claim_id != claim.claim_id:
            raise ValueError('CLAIM_MISMATCH')
        pair = (claim.normalized_claim, e.passage_text)
        key = pair_hash(*pair)
        probs = None
        device = fallback_from = None
        if not item.usable:
            status, reason = 'SKIPPED', item.reason
        elif predict is None:
            status, reason = 'FAILED', 'MODEL_UNAVAILABLE'
        else:
            try:
                output = predict(*pair)
                probs = probabilities(output, config, key)
                status, reason = 'SUCCESS', success_reason
            except _RegistryError as exc:
                status = 'FAILED'
                reason = str(exc) if str(exc) in _RegistryError.codes else 'MODEL_OR_INPUT_ERROR'
            except MemoryError:
                status, reason = 'FAILED', 'HOST_OUT_OF_MEMORY'
            except (ValueError, TypeError, KeyError, ArithmeticError, RuntimeError, OSError):
                # Không lộ dữ liệu, tên đường dẫn hoặc exception chứa đầu vào.
                status, reason = 'FAILED', 'MODEL_OR_INPUT_ERROR'
            if isinstance(predict, _Predictor):
                device, fallback_from = predict.device, predict.fallback_from
                if fallback_from and status == "SUCCESS":
                    reason += " GPU hết bộ nhớ, dùng CPU cùng checkpoint. Thời gian xử lý có thể tăng."
        results.append(Verification(evidence_id=e.evidence_id, model_id=config.model_id,
            checkpoint_id=config.checkpoint_id, pair_hash=key, status=status, probabilities=probs,
            integrity_preserved=probs is not None, reason=reason, device=device, fallback_from=fallback_from))
    return tuple(results)
