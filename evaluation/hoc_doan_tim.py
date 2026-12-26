"""H-31. Dạy hai mô hình đọc của bản trình diễn trên đoạn do hệ thống tự tìm.

dung  dựng cặp học từ phần học H25. Không đọc hiệu chỉnh, phát triển hay kiểm tra.
hoc   tinh chỉnh một mô hình: phobert (tiếp từ gói M09) hoặc mdeberta (tiếp từ mô hình tham chiếu).

Mười mô hình H25 và mọi điểm đã công bố giữ nguyên. Hai gói mới chỉ phục vụ bước xác minh của trang.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import random
import re
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                  USE_HUB_KERNELS="NO")  # không tải mã tăng tốc ngoài

from backend.app import kho_bao
from backend.app.hop_dong import LABELS
from backend.app.truy_hoi import words

WORK = ROOT / "runtime/hoc-doan-H31"
SEED = 42
SAME, APART = .7, .3     # phần từ của bằng chứng gốc có trong đoạn
EXTRA_NEI = 2            # số đoạn chưa đủ căn cứ tối đa cho mỗi câu
EPOCHS, RATE, BATCH, LIMIT = 2, 2e-5, 16, 512    # giới hạn của mDeBERTa, PhoBERT giữ 256
FLIPS = [("tăng", "giảm"), ("giảm", "tăng"), ("thắng", "thua"), ("nhiều hơn", "ít hơn"), ("cao hơn", "thấp hơn"),
         ("trước", "sau"), ("đồng ý", "từ chối"), ("cho phép", "cấm"), ("lớn nhất", "nhỏ nhất")]
NUMBER = re.compile(r"(?<![\w.,/-])\d{1,3}(?:[.,]\d{1,3})?(?![\w/-]|[.,]\d)")


def cover(reference, text):
    a, b = Counter(words(reference)), Counter(words(text))
    return sum((a & b).values()) / max(1, a.total())


def altered(claim, evidence, rng):
    """Câu được ủng hộ, đổi một con số hoặc một từ chỉ chiều mà bằng chứng có nêu, thành câu bị bác bỏ."""
    choices = []
    for m in NUMBER.finditer(claim):
        if re.search(rf"(?<![\d.,]){re.escape(m[0])}(?![\d]|[.,]\d)", evidence):
            digits = m[0]
            new = digits
            while new == digits or new in evidence:
                i = rng.choice([k for k, c in enumerate(digits) if c.isdigit()])
                new = digits[:i] + rng.choice("123456789") + digits[i + 1:]
                if rng.random() < .2:
                    new = str(rng.randint(2, 99))
            choices.append(claim[:m.start()] + new + claim[m.end():])
    for a, b in FLIPS:
        pattern = rf"(?<!\w){a}(?!\w)"
        if re.search(pattern, claim) and re.search(pattern, evidence) and not re.search(rf"(?<!\w){b}(?!\w)", evidence):
            choices.append(re.sub(pattern, b, claim, count=1))
    return rng.choice(choices) if choices else None


def build():
    from evaluation import toan_bo
    _, data = toan_bo.load()
    train = data["train"]
    urls = {p.source_id for p in train}
    articles = [a for a in kho_bao.store().articles if a["url"] in urls]
    held = {p.source_id for side in ("calibration", "dev") for p in data[side]}
    assert not urls & held
    store = kho_bao.Store(articles)
    rng, rows, seen = random.Random(SEED), [], set()

    def add(claim, passage, label, origin):
        key = claim, passage
        if key not in seen:
            seen.add(key)
            rows.append(dict(claim=claim, passage=passage, label=label, origin=origin))
    for p in train:
        add(p.claim, p.evidence, p.label, "GOC")
        found = 0
        for hit in store.search(p.claim, limit=8):
            passage, share = hit["passage"], cover(p.evidence, hit["passage"])
            if hit["url"] == p.source_id and share >= SAME:
                add(p.claim, passage, p.label, "TIM_DUNG_DOAN")
            elif found < EXTRA_NEI and share < APART and store.relevance(p.claim, passage) >= .3:
                add(p.claim, passage, "NEI", "CUNG_BAI" if hit["url"] == p.source_id else "BAI_KHAC")
                found += 1
        if p.label == "SUPPORTED" and (changed := altered(p.claim, p.evidence, rng)):
            add(changed, p.evidence, "REFUTED", "DOI_Y")
    rng.shuffle(rows)
    WORK.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(rows, ensure_ascii=False).encode()
    (WORK / "cap-hoc.json").write_bytes(raw)
    return dict(n=len(rows), sha256=sha256(raw).hexdigest(), labels=dict(Counter(r["label"] for r in rows)),
                origins=dict(Counter(r["origin"] + ":" + r["label"] for r in rows)))


def encoder(name, engine):
    """Mã hóa đúng như lúc chạy trên trang. Cặp quá dài bị bỏ, không cắt."""
    if name == "phobert":
        return engine.encode

    def encode(claim, passage):
        ids = engine.tokenizer(passage, claim, truncation=False, verbose=False)["input_ids"]
        return ids if len(ids) <= LIMIT else None
    return encode


def fit(name):
    import torch
    from safetensors.torch import save_file
    from transformers import get_linear_schedule_with_warmup
    from backend.app import nli_demo, phobert_demo
    module = phobert_demo if name == "phobert" else nli_demo
    rows = json.loads((WORK / "cap-hoc.json").read_bytes())
    engine = module._Engine()
    # Thứ tự lớp của mDeBERTa là ủng hộ, thiếu căn cứ, bác bỏ.
    order = LABELS if name == "phobert" else ("SUPPORTED", "NEI", "REFUTED")
    encode, start = encoder(name, engine), perf_counter()
    data = [(ids, order.index(r["label"])) for r in rows if (ids := encode(r["claim"], r["passage"]))]
    print(name, len(data), "/", len(rows), "cặp, mã hóa", round(perf_counter() - start), "giây", flush=True)
    torch.manual_seed(SEED)
    rng, pad = random.Random(SEED), engine.tokenizer.pad_token_id
    model = engine.model.float().train()
    part = BATCH
    if name == "mdeberta":
        # Máy 8 GB: giữ nguyên bảng từ 250 nghìn mục và chia lô thành phần nhỏ, cỡ lô hiệu dụng vẫn là BATCH.
        model.get_input_embeddings().weight.requires_grad_(False)
        model.gradient_checkpointing_enable(gradient_checkpointing_kwargs=dict(use_reentrant=False))
        part = 8
    steps = EPOCHS * -(-len(data) // BATCH)
    optimizer = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=RATE, weight_decay=.01)
    schedule = get_linear_schedule_with_warmup(optimizer, steps // 10, steps)
    start, total = perf_counter(), 0.
    for epoch in range(EPOCHS):
        # Gom câu dài gần nhau để đỡ phần đệm, thứ tự lô vẫn ngẫu nhiên.
        rng.shuffle(data)
        chunks = [sorted(data[i:i + BATCH * 50], key=lambda x: len(x[0])) for i in range(0, len(data), BATCH * 50)]
        batches = [c[i:i + BATCH] for c in chunks for i in range(0, len(c), BATCH)]
        rng.shuffle(batches)
        for step, batch in enumerate(batches, 1):
            for piece in (batch[i:i + part] for i in range(0, len(batch), part)):
                width = max(len(ids) for ids, _ in piece)
                ids = torch.tensor([x + [pad] * (width - len(x)) for x, _ in piece], device=engine.device)
                mask = torch.tensor([[1] * len(x) + [0] * (width - len(x)) for x, _ in piece], device=engine.device)
                with torch.autocast("cuda", dtype=torch.bfloat16, enabled=engine.device != "cpu"):
                    logits = model(input_ids=ids, attention_mask=mask).logits
                loss = torch.nn.functional.cross_entropy(
                    logits.float(), torch.tensor([y for _, y in piece], device=engine.device),
                    label_smoothing=.05) * len(piece) / len(batch)
                if not torch.isfinite(loss):
                    raise RuntimeError("LOSS_NOT_FINITE")
                loss.backward()
                total += loss.item()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.)
            optimizer.step()
            schedule.step()
            optimizer.zero_grad(set_to_none=True)
            if step % 200 == 0:
                print(epoch + 1, step, len(batches), round(total / 200, 4), round(perf_counter() - start), "giây", flush=True)
                total = 0.
    folder = WORK / name
    folder.mkdir(exist_ok=True)
    save_file({k: v.contiguous().cpu() for k, v in model.state_dict().items()}, str(folder / "model.safetensors"))
    with (folder / "model.safetensors").open("rb") as stream:
        from hashlib import file_digest
        pin = file_digest(stream, "sha256").hexdigest()
    report = dict(name=name, order=order, pairs=len(data), seconds=round(perf_counter() - start),
                  vram_gb=round(torch.cuda.max_memory_allocated() / 2**30, 2), sha256=pin, epochs=EPOCHS, rate=RATE,
                  batch=BATCH, seed=SEED)
    (folder / "ho-so.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), "utf8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("dung", "hoc"))
    parser.add_argument("--model", choices=("phobert", "mdeberta"))
    args = parser.parse_args()
    print(json.dumps(build() if args.command == "dung" else fit(args.model), ensure_ascii=False, indent=1))
