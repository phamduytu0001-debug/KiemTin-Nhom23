"""M09 PhoBERT-base đã huấn luyện ở H25, mô hình mặc định của bản trình diễn.

Cùng giao diện với nli_demo. Tách từ, mã hóa và mạng làm đúng như lúc huấn luyện
(evaluation/mang.py) nhưng không nhập mã huấn luyện. Gói mô hình ở runtime/mo-hinh, dấu ghim ở M04/mo_hinh.json.
`evaluation/kiem_kho_bao.py --cai` mở gói từ lượt huấn luyện đã chọn.
"""
import base64
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from threading import Lock
from time import sleep
from unicodedata import normalize
from uuid import uuid4

from . import nli_demo
from .hop_dong import LABELS

_ROOT = Path(__file__).resolve().parents[2]
_META = json.loads((_ROOT / "M04/mo_hinh.json").read_bytes())
_FOLDER = _ROOT / "runtime/mo-hinh" / _META["checkpoint_sha256"][:12]
_V09 = _ROOT / "M02/verify09"
_LIMIT = 256
# VnCoreNLP có thể đổi cách đặt dấu thanh, danh sách đã đối soát ở M02/verify09.
_TONES = dict(zip("ủy ỏa óa ọa òa ụy òe ũy úy ùy Ủy ỏe".split(),
                  "uỷ oả oá oạ oà uỵ oè uỹ uý uỳ Uỷ oẻ".split(), strict=True))
_lock = Lock()
_engine = None


def info() -> dict:
    engine = _engine
    return dict(name=_META["name"], revision=_META["checkpoint_sha256"], limit=_LIMIT, labels=list(LABELS),
                device=engine.device if engine else None, loaded=engine is not None,
                limitations="Chọn theo F1 macro trên tập phát triển, theo nhãn ViFactCheck. Chỉ so sánh đoạn và "
                            "mệnh đề. Xác suất chưa hiệu chuẩn.")


def _sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _checked(folder, pins):
    if any(_sha(folder / name) != pin for name, pin in pins.items()):
        raise ValueError
    return folder


def same_text(source, segmented):
    """Tách từ chỉ được thêm dấu nối hoặc đổi vị trí dấu thanh đã biết."""
    a, b = (re.sub(r"[\s_]+", "", normalize("NFC", x)) for x in (source, segmented))
    if not b or "\t" in segmented or len(a) != len(b):
        return False
    i = 0
    while i < len(a):
        if a[i] == b[i]:
            i += 1
        elif _TONES.get(a[i:i + 2]) == b[i:i + 2]:
            i += 2
        else:
            return False
    return True


def _once(source, target):
    """Chép một thư mục đúng một lần. Đổi tên ở bước cuối nên không bao giờ dùng bản chép dở."""
    if target.is_dir():
        return target
    # Tên nháp mới mỗi lần và luôn dọn nháp, để một lần chép hỏng không chặn lần gọi sau.
    draft = target.with_name(f"{target.name}.{uuid4().hex[:8]}")
    try:
        shutil.copytree(source, draft)
        for left in range(10, -1, -1):
            try:
                draft.rename(target)
                break
            except OSError:  # Tiến trình khác chép xong trước, hoặc trình diệt vi-rút còn mở tệp vừa chép.
                if target.is_dir():
                    break
                if not left:
                    raise
                sleep(.2)
    finally:
        shutil.rmtree(draft, ignore_errors=True)
    return target


def _plain(java, folder, harness, base=None):
    """Đường dẫn mà Java và VnCoreNLP chạy được.

    Trên Windows, java.exe không khởi động từ thư mục có dấu tiếng Việt, còn VnCoreNLP không tìm thấy từ điển
    khi đường dẫn có dấu hoặc khoảng trắng. Khi đó chép phần cần thiết sang thư mục chung có tên đơn giản.
    """
    simple = all(re.fullmatch(r"[A-Za-z0-9_.:\\/-]+", str(p)) for p in (folder, harness))
    if simple and str(java).isascii():
        return java, folder, harness
    store = Path(base or os.environ.get("PUBLIC") or "C:/Users/Public") / ("KiemTin-" + folder.name[:8])
    if not str(java).isascii():
        java = _once(java.parents[1], store / "java") / "bin" / java.name
    if not simple:
        folder = _once(folder, store / "vnc")
        shutil.copy2(harness, store / "Segment.java")
        harness = store / "Segment.java"
    return java, folder, harness


class _Segmenter:
    """Một tiến trình Java VnCoreNLP dùng lại cho mọi câu. Tự kết thúc khi máy chủ đóng."""

    def __init__(self):
        info = json.loads((_V09 / "inputs.json").read_bytes())
        self.pins = info["files"]
        self.folder = _checked(_ROOT / "runtime/f09/vnc" / info["vnc"], self.pins)
        _checked(_V09, {"Segment.java": json.loads((_V09 / "segmentation.json").read_bytes())["harness"]})
        self.process = None

    def __call__(self, text):
        if self.process is None or self.process.poll() is not None:
            java = shutil.which("java")
            if java is None:
                raise RuntimeError("SEGMENTATION_FAILED")
            program, folder, harness = _plain(Path(java).resolve(), self.folder, _V09 / "Segment.java")
            _checked(folder, self.pins)
            self.process = subprocess.Popen(
                [str(program), "-Xmx768m", "-Dfile.encoding=UTF-8", "-cp", str(folder / "VnCoreNLP-1.2.jar"),
                 str(harness)], cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.process.stdin.write(base64.b64encode(text.encode()) + b"\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError("SEGMENTATION_FAILED")
        return base64.b64decode(line.strip(), validate=True).decode()


class _Engine:
    def __init__(self):
        if {p.name for p in _FOLDER.iterdir()} != _META["files"].keys():
            raise ValueError
        _checked(_FOLDER, _META["files"])
        config = json.loads((_FOLDER / "neural.json").read_bytes())["config"]
        if config["model_id"] != "M09" or config["label_order"] != list(LABELS):
            raise ValueError
        import torch
        from safetensors.torch import load_file
        from transformers import PhobertTokenizer, RobertaConfig, RobertaForSequenceClassification
        source = config["source"]
        base = _checked(_ROOT / "runtime/env/hf-auth/models--vinai--phobert-base/snapshots" / source["revision"],
                        source["assets"])
        self.segment = _Segmenter()
        self.tokenizer = PhobertTokenizer(vocab_file=str(base / "vocab.txt"), merges_file=str(base / "bpe.codes"),
                                          model_max_length=_LIMIT)
        network = RobertaConfig.from_json_file(str(base / "config.json"))
        network.num_labels = len(LABELS)
        model = RobertaForSequenceClassification(network)
        model.load_state_dict(load_file(str(_FOLDER / "neural.safetensors")), strict=True, assign=True)
        self.torch = torch
        self.device = "cuda:0" if torch.cuda.is_available() else "cpu"
        self.model = model.eval().to(self.device)

    def encode(self, claim, passage):
        """Trả None nếu PhoBERT không đọc trọn vẹn cặp này. Không cắt ngắn."""
        if any(re.search(r"</?s>|<pad>|<mask>|<unk>", x) for x in (claim, passage)):
            return None
        parts = []
        for text in (claim, passage):
            segmented = self.segment(text)
            if not same_text(text, segmented):
                return None
            ids = self.tokenizer.convert_tokens_to_ids(self.tokenizer.tokenize(segmented))
            if not ids or any(k <= 3 for k in ids):
                return None
            parts.append(ids)
        tokens = [0, *parts[0], 2, 2, *parts[1], 2]
        return tokens if len(tokens) <= _LIMIT else None

    def scores(self, passage, claim):
        tokens = self.encode(claim, passage)
        if tokens is None:
            return None
        ids = self.torch.tensor([tokens], device=self.device)
        with self.torch.inference_mode():
            logits = self.model(input_ids=ids, attention_mask=self.torch.ones_like(ids)).logits
            supported, refuted, nei = logits[0].cpu().double().softmax(-1).tolist()
        return supported, nei, refuted


def predict(claim: str, passage: str, *, on_ready=None) -> tuple[float, float, float]:
    return nli_demo.run(sys.modules[__name__], claim, passage, on_ready)


def install():
    from zipfile import ZipFile
    source = _ROOT / "runtime/huan-luyen-H25" / _META["run"] / "checkpoints" / (_META["checkpoint_sha256"] + ".bin")
    if _sha(source) != _META["checkpoint_sha256"]:
        raise ValueError("Sai dấu gói mô hình")
    _FOLDER.mkdir(parents=True)
    with ZipFile(source) as bundle:
        for name in _META["files"]:
            bundle.extract(name, _FOLDER)

    return _FOLDER.name
