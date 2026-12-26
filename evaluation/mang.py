"""S05 §§23–31. Ba mô hình ngoại tuyến, đầu vào luôn theo thứ tự claim, evidence.

Chỉ huan_luyen quyết định tập dữ liệu được mở. Smoke dùng cùng tokenizer, mạng
thu nhỏ khởi tạo ngẫu nhiên. Không tải tài nguyên, không tra cache các cặp cũ.
"""
import base64
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re
import subprocess
from unicodedata import normalize

import torch
from safetensors.torch import load_file, save_file
from torch import nn
from torch.nn.utils.rnn import pack_padded_sequence, pad_sequence

from backend.app.hop_dong import LABELS

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / "runtime/env"
V09 = ROOT / "M02/verify09"
XLM = ENV / "e73636d4f797dec63c3081bb6ed5c7b0bb3f2089"
ADAPTERS = {"M08": "train-vocab-bilstm-v1", "M09": "rdr-phobert-v1", "M10": "xlmr-pair-v1"}


def _digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _check(path, expected):
    if not path.is_file() or _digest(path) != expected:
        raise ValueError("NEURAL_ASSET_MISMATCH")
    return path


def _fingerprint(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _pairs(pairs):
    if not pairs or any(not isinstance(pair, (list, tuple)) or len(pair) != 2
                        or any(not isinstance(x, str) or not x.strip() for x in pair)
                        for pair in pairs):
        raise ValueError("INVALID_PAIR")


def _tokens(text):
    # Giữ dấu, số theo chữ số, thứ tự và cả từ phủ định. 0 là padding, 1 là OOV.
    return re.findall(r"\d|[^\W\d_]+|\S", normalize("NFC", text))


class _BiLSTM(nn.Module):
    def __init__(self, size, embedding, hidden, dropout):
        super().__init__()
        self.embedding = nn.Embedding(size, embedding, padding_idx=0)
        self.encoder = nn.LSTM(embedding, hidden, batch_first=True, bidirectional=True)
        self.head = nn.Sequential(nn.Dropout(dropout), nn.Linear(8 * hidden, len(LABELS)))

    def _encode(self, rows):
        ids = pad_sequence([torch.tensor(r) for r in rows], batch_first=True)
        x = self.embedding(ids.to(self.embedding.weight.device))
        packed = pack_padded_sequence(x, [len(r) for r in rows], batch_first=True, enforce_sorted=False)
        _, (h, _) = self.encoder(packed)
        return torch.cat((h[0], h[1]), dim=1)

    def forward(self, pairs):
        claims, evidence = zip(*pairs)
        c, e = self._encode(claims), self._encode(evidence)
        return self.head(torch.cat((c, e, (c - e).abs(), c * e), dim=1))


def _segment(texts, folder):
    # JDK chạy trực tiếp chương trình M02 đã ghim, chỉ đọc stdin của lượt này.
    payload = b"".join(base64.b64encode(x.encode()) + b"\n" for x in texts)
    cmd = ["java", "-Xmx768m", "-Dfile.encoding=UTF-8", "-cp",
           str(folder / "VnCoreNLP-1.2.jar"), str(V09 / "Segment.java")]
    proc = subprocess.run(cmd, cwd=folder, input=payload, capture_output=True, timeout=400)
    if proc.returncode or len(proc.stdout.splitlines()) != len(texts):
        raise ValueError("SEGMENTATION_FAILED")
    values = [base64.b64decode(x, validate=True).decode() for x in proc.stdout.splitlines()]
    # VnCoreNLP có thể dịch dấu thanh theo danh sách đã đối soát ở M02/verify09.
    tones = dict(zip("ủy ỏa óa ọa òa ụy òe ũy úy ùy Ủy ỏe".split(),
                     "uỷ oả oá oạ oà uỵ oè uỹ uý uỳ Uỷ oẻ".split(), strict=True))
    for x, y in zip(texts, values, strict=True):
        source, result = (re.sub(r"[\s_]+", "", normalize("NFC", s)) for s in (x, y))
        if not result or "\t" in y or len(source) != len(result):
            raise ValueError("SEGMENTATION_DRIFT")
        i = 0
        while i < len(source):
            if source[i] == result[i]:
                i += 1
            elif tones.get(source[i:i + 2]) == result[i:i + 2]:
                i += 2
            else:
                raise ValueError("SEGMENTATION_DRIFT")
    return dict(zip(texts, values, strict=True))


class _Tokenizer:
    def __init__(self, model_id):
        self.model_id = model_id
        if model_id == "M09":
            from transformers import PhobertTokenizer
            info = json.loads((V09 / "inputs.json").read_bytes())
            access = info["access"]
            folder = ENV / "hf-auth/models--vinai--phobert-base/snapshots" / access["revision"]
            for name, pin in access["sha256"].items():
                _check(folder / name, pin)
            self.vnc = ROOT / "runtime/f09/vnc" / info["vnc"]
            for name, pin in info["files"].items():
                _check(self.vnc / name, pin)
            harness = json.loads((V09 / "segmentation.json").read_bytes())["harness"]
            _check(V09 / "Segment.java", harness)
            self.tokenizer = PhobertTokenizer(vocab_file=str(folder / "vocab.txt"),
                                              merges_file=str(folder / "bpe.codes"), model_max_length=256)
            self.source = dict(repo=access["repo"], revision=folder.name, assets=access["sha256"],
                               rdr_revision=info["vnc"], harness=harness)
            self.limit = 256
        else:
            from tokenizers import Tokenizer
            folder = XLM
            info = json.loads((ROOT / "M02/env/smoke.json").read_bytes())
            config = json.loads((ROOT / "M02/env/capacity.json").read_bytes())["config_sha256"]
            pins = {"config.json": config,
                    "tokenizer.json": info["probes"]["M10_tokenizer"]["actual"]["tokenizer_sha256"]}
            for name, pin in pins.items():
                _check(folder / name, pin)
            self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
            self.tokenizer.no_truncation()
            self.tokenizer.no_padding()
            self.source = dict(repo="FacebookAI/xlm-roberta-base", revision=folder.name, assets=pins)
            self.limit = 512
        self.config_path = folder / "config.json"

    def encode(self, pairs):
        t = self.tokenizer
        texts = list(dict.fromkeys(x for pair in pairs for x in pair))
        if any(re.search(r"</?s>|<pad>|<mask>|<unk>", x) for x in texts):
            raise ValueError("RESERVED_TOKEN")
        if self.model_id == "M09":
            segments = _segment(texts, self.vnc)
            ids = {x: t.convert_tokens_to_ids(t.tokenize(segments[x])) for x in texts}
        else:
            ids = {x: t.encode(x, add_special_tokens=False).ids for x in texts}
        result = []
        for claim, evidence in pairs:
            c, e = ids[claim], ids[evidence]
            if not c or not e or any(k <= 3 for k in c + e):
                raise ValueError("REVIEW_UNKNOWN_OR_SPECIAL_TOKEN")
            if self.model_id == "M09":
                tokens = t(segments[claim], segments[evidence], truncation=False, padding=False,
                           verbose=False)["input_ids"]
            else:
                tokens = t.encode(claim, evidence).ids
            if tokens != [0, *c, 2, 2, *e, 2]:
                raise ValueError("PAIR_ENCODING_DRIFT")
            if len(tokens) > self.limit:
                raise ValueError("PAIR_OVERFLOW")
            result.append(tokens)
        return result


def _base_weights(folder, expected):
    if folder is None or not expected:
        raise ValueError("BASE_WEIGHTS_REQUIRED")
    candidates = [folder / name for name in ("model.safetensors", "pytorch_model.bin")
                  if (folder / name).is_file()]
    if len(candidates) != 1:
        raise ValueError("BASE_WEIGHTS_REQUIRED")
    return _check(candidates[0], expected)


def _initialize_encoder(net, path):
    # Giữ đầu phân loại ba lớp mới, chỉ nạp tham số bộ mã hóa của bản base.
    state = (load_file(str(path)) if path.suffix == ".safetensors"
             else torch.load(path, map_location="cpu", weights_only=True))
    if any(k.startswith("classifier.") for k in state):
        raise ValueError("BASE_CHECKPOINT_REQUIRED")
    expected = net.roberta.state_dict()
    if any("roberta." + k not in state for k in expected):
        raise ValueError("INCOMPLETE_ENCODER")
    net.roberta.load_state_dict({k: state["roberta." + k] for k in expected}, strict=True)


def _parameters(model_id, smoke):
    if model_id == "M08":
        return dict(embedding=12 if smoke else 128, hidden=8 if smoke else 64, dropout=.2,
                    batch_size=4 if smoke else 16, accumulation=1, lr=.001, epochs=1 if smoke else 15)
    return dict(hidden=8 if smoke else 768, layers=1 if smoke else 12, heads=2 if smoke else 12,
                intermediate=16 if smoke else 3072, batch_size=2, accumulation=4,
                lr=2e-5, epochs=1 if smoke else 3)


class _Neural:
    def __init__(self, model_id, smoke, seed, vocab, device, plan_sha256, weights_sha256):
        self.device, self.vocab = device, vocab
        self.model_id = model_id
        self.last_inputs = []
        params = _parameters(model_id, smoke)
        if model_id == "M08":
            self.network = _BiLSTM(len(vocab) + 2, params["embedding"], params["hidden"], params["dropout"])
            source = dict(vocab_sha256=_fingerprint(vocab), size=len(vocab), padding=0, oov=1)
        else:
            from transformers import (RobertaConfig, RobertaForSequenceClassification,
                                      XLMRobertaConfig, XLMRobertaForSequenceClassification)
            self.tokenizer = _Tokenizer(model_id)
            source = dict(self.tokenizer.source, limit=self.tokenizer.limit)
            config_cls, net_cls = ((RobertaConfig, RobertaForSequenceClassification) if model_id == "M09"
                                   else (XLMRobertaConfig, XLMRobertaForSequenceClassification))
            config = config_cls.from_json_file(str(self.tokenizer.config_path))
            config.num_labels = len(LABELS)
            config.id2label = dict(enumerate(LABELS))
            config.label2id = {label: i for i, label in enumerate(LABELS)}
            if smoke:
                config.num_hidden_layers, config.hidden_size = params["layers"], params["hidden"]
                config.num_attention_heads, config.intermediate_size = params["heads"], params["intermediate"]
            self.network = net_cls(config)
        self.config = dict(model_id=model_id, adapter=ADAPTERS[model_id], label_order=list(LABELS),
                           parameters=params, source=source, seed=seed, optimizer="AdamW", weight_decay=.01,
                           smoke=smoke, initialization="pretrained-base" if weights_sha256 else "random",
                           plan_sha256=plan_sha256, weights_sha256=weights_sha256,
                           trainable_parameters=sum(p.numel() for p in self.network.parameters()))

    def _encode(self, pairs):
        _pairs(pairs)
        if self.model_id == "M08":
            rows = [[[self.vocab.get(token, 1) for token in _tokens(x)] for x in pair] for pair in pairs]
            flat = [c + e for c, e in rows]
        else:
            flat = rows = self.tokenizer.encode(pairs)
        self.last_inputs = [dict(token_count=len(tokens), token_sha256=_fingerprint(row),
                                 unknown_count=tokens.count(1) if self.model_id == "M08" else 0,
                                 truncated=False) for row, tokens in zip(rows, flat, strict=True)]
        return rows

    def _logits(self, batch):
        if self.model_id == "M08":
            return self.network(batch)
        ids = pad_sequence([torch.tensor(row) for row in batch], batch_first=True, padding_value=1)
        ids = ids.to(self.device)
        return self.network(input_ids=ids, attention_mask=ids.ne(1)).logits

    def _fit(self, pairs, labels):
        rows = self._encode(pairs)
        self.network.to(self.device).train()
        params = self.config["parameters"]
        opt = torch.optim.AdamW(self.network.parameters(), lr=params["lr"],
                                weight_decay=self.config["weight_decay"], fused=self.device.startswith("cuda"))
        size = params["batch_size"]
        group_size = size * params["accumulation"]
        for _ in range(params["epochs"]):
            order = torch.randperm(len(rows)).tolist()
            for start in range(0, len(order), group_size):
                group = order[start:start + group_size]
                opt.zero_grad(set_to_none=True)
                for i in range(0, len(group), size):
                    indices = group[i:i + size]
                    logits = self._logits([rows[j] for j in indices])
                    y = torch.tensor([labels[j] for j in indices], device=self.device)
                    loss = nn.functional.cross_entropy(logits, y, reduction="sum") / len(group)
                    if not torch.isfinite(loss):
                        raise ValueError("NONFINITE_LOSS")
                    loss.backward()
                opt.step()
        opt.zero_grad(set_to_none=True)
        self.network.eval()
        return self

    @torch.inference_mode()
    def predict_proba(self, pairs):
        rows = self._encode(pairs)
        size = self.config["parameters"]["batch_size"]
        logits = torch.cat([self._logits(rows[i:i + size]).cpu() for i in range(0, len(rows), size)])
        if not torch.isfinite(logits).all():
            raise ValueError("NONFINITE_LOGITS")
        return logits.double().softmax(dim=-1).numpy()

    def save(self, folder: Path):
        if any(folder.iterdir()):
            raise ValueError("CHECKPOINT_NOT_EMPTY")
        path = folder / "neural.safetensors"
        save_file(self.network.state_dict(), str(path), metadata={"config": _fingerprint(self.config)})
        data = dict(config=self.config, vocab=self.vocab, sha256=_digest(path))
        (folder / "neural.json").write_text(json.dumps(data, ensure_ascii=False, sort_keys=True), encoding="utf-8")


def train_neural(model_id: str, train_pairs: list[tuple[str, str]], y_train: list[int], *,
                 seed: int, smoke: bool, model_dir: Path | None = None, plan_sha256: str | None = None,
                 weights_sha256: str | None = None):
    """Không nhận tập dev, test hoặc metadata làm đặc trưng."""
    if model_id not in ADAPTERS or type(smoke) is not bool or type(seed) is not int:
        raise ValueError("INVALID_NEURAL_CONFIG")
    if not smoke:
        from evaluation.huan_luyen import APPROVED_PLAN_SHA256
        if not APPROVED_PLAN_SHA256 or plan_sha256 != APPROVED_PLAN_SHA256:
            raise PermissionError("TRAINING_PLAN_REQUIRED")
    if (smoke and plan_sha256 is not None) or (
            (smoke or model_id == "M08") and (model_dir is not None or weights_sha256 is not None)):
        raise ValueError("UNEXPECTED_TRAINING_ASSETS")
    base = None if smoke or model_id == "M08" else _base_weights(model_dir, weights_sha256)
    _pairs(train_pairs)
    if (len(y_train) != len(train_pairs) or any(type(y) is not int for y in y_train)
            or set(y_train) != set(range(len(LABELS)))):
        raise ValueError("INVALID_TRAIN_LABELS")
    vocab = {}
    if model_id == "M08":
        tokens = sorted({token for pair in train_pairs for x in pair for token in _tokens(x)})
        vocab = {token: i for i, token in enumerate(tokens, start=2)}
    device = "cpu" if smoke or not torch.cuda.is_available() else "cuda:0"
    torch.manual_seed(seed)
    model = _Neural(model_id, smoke, seed, vocab, device, plan_sha256, weights_sha256)
    if base is not None:
        _initialize_encoder(model.network, base)
    return model._fit(train_pairs, y_train)


def load_neural(folder: Path):
    """Rà lại tokenizer và descriptor khi nạp trên CPU. Gói ngoài cần hash độc lập."""
    from safetensors import safe_open
    data = json.loads((folder / "neural.json").read_bytes())
    cfg = data["config"]
    path = _check(folder / "neural.safetensors", data["sha256"])
    with safe_open(str(path), framework="pt", device="cpu") as stream:
        if (stream.metadata() or {}).get("config") != _fingerprint(cfg):
            raise ValueError("NEURAL_CONFIG_MISMATCH")
    model = _Neural(cfg["model_id"], cfg["smoke"], cfg["seed"], data["vocab"], "cpu",
                    cfg["plan_sha256"], cfg["weights_sha256"])
    if model.config != cfg:
        raise ValueError("NEURAL_CONFIG_MISMATCH")
    model.network.load_state_dict(load_file(str(path)), strict=True, assign=True)
    model.network.eval()
    return model
