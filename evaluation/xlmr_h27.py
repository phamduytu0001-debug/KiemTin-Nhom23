"""H-27. Học lại XLM-R (M10) sau khi lượt H25 bị sụp. Kết quả bổ sung, không thay lượt H25.

khoa  ghi giao thức trước khi chạy.
do    thử một cấu hình trên phần học, chấm trên nhóm bài tách riêng từ chính phần học.
chay  học đủ 4.667 cặp với cấu hình được chọn, rồi mới chấm dev một lần.

Không đọc test. Dùng lại mạng, bộ mã hóa và trọng số gốc của evaluation/mang.py.
"""
import argparse
import json
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from backend.app.hop_dong import LABELS
from evaluation import huan_luyen as hl, phan_tich_h25 as pt, toan_bo as tb

LOCK = Path(__file__).with_name("giao_thuc_h27.json")
RESULT = Path(__file__).with_name("ket_qua_h27.json")
WORK = ROOT / "runtime/xlmr-H27"
HOLDOUT, PASS = 467, .50
BATCH, ACCUMULATION, EPOCHS = 2, 4, 3
CONFIGS = {
    "GOC": dict(lr=2e-5, warmup=0., decay=False, clip=None),
    "A": dict(lr=2e-5, warmup=.1, decay=True, clip=1.),
    "B": dict(lr=1e-5, warmup=.1, decay=True, clip=1.),
}


def protocol():
    return dict(
        version="H27-XLMR-v1", parent=tb.VERSION, parent_sha256=hl._sha(tb.LOCK), code_sha256=hl._sha(Path(__file__)),
        purpose="Kiểm nguyên nhân M10 sụp ở H25 và có một kết quả XLM-R học được",
        configs=CONFIGS, shared=dict(batch=BATCH, accumulation=ACCUMULATION, epochs=EPOCHS, seed=hl.SEED,
                                     optimizer="AdamW", weight_decay=.01),
        holdout=dict(source="Phần học H25, trọn nhóm bài theo thứ tự băm", pairs=HOLDOUT),
        rule=f"GOC chỉ để kiểm nguyên nhân. Xét A rồi B, lấy cấu hình đầu tiên có f1_macro từ {PASS} sau vòng cuối "
             "trên phần tách riêng. Không cấu hình nào đạt thì dừng và báo thất bại.",
        dev="Chấm một lần sau khi học đủ phần học. Giữ kết quả M10 của H25.",
        selection="M09 vẫn là mô hình được chọn theo H-25. M10 được thử thêm cấu hình còn M09 thì không, "
                  "nên kết quả H27 chỉ là bổ sung.",
        test="Không đọc")


def locked():
    lock = json.loads(LOCK.read_bytes())
    tb.require(lock == json.loads(tb.encode(protocol())), "PROTOCOL_CHANGED")
    return tb.digest(LOCK.read_bytes())


def split(rows):
    held = tb.sample(rows, HOLDOUT)
    groups = {p.group_id for p in held}
    return [p for p in rows if p.group_id not in groups], held


def fit(train, config, pin, watch=None):
    """Vòng học của mang._fit, thêm tăng dần và giảm dần tốc độ học, chặn độ lớn gradient."""
    import torch
    from torch import nn
    from evaluation import mang
    weights = json.loads(tb.LOCK.read_bytes())["weights"]["M10_sha256"]
    base = mang._base_weights(tb.INPUT / "M10", weights)
    pairs, labels = hl._xy(train)
    torch.manual_seed(hl.SEED)
    model = mang._Neural("M10", False, hl.SEED, {}, "cuda:0", pin, weights)
    mang._initialize_encoder(model.network, base)
    rows = model._encode(pairs)
    net = model.network.to(model.device).train()
    opt = torch.optim.AdamW(net.parameters(), lr=config["lr"], weight_decay=.01, fused=True)
    size = BATCH * ACCUMULATION
    total = -(-len(rows) // size) * EPOCHS
    warm = round(total * config["warmup"])

    def scale(step):
        if step < warm:
            return (step + 1) / warm
        return (total - step) / (total - warm) if config["decay"] else 1.
    schedule = torch.optim.lr_scheduler.LambdaLR(opt, scale)
    history = []
    for epoch in range(EPOCHS):
        order, running = torch.randperm(len(rows)).tolist(), 0.
        for start in range(0, len(order), size):
            group = order[start:start + size]
            opt.zero_grad(set_to_none=True)
            for i in range(0, len(group), BATCH):
                at = group[i:i + BATCH]
                y = torch.tensor([labels[j] for j in at], device=model.device)
                loss = nn.functional.cross_entropy(model._logits([rows[j] for j in at]), y, reduction="sum")
                tb.require(bool(torch.isfinite(loss)), "NONFINITE_LOSS")
                (loss / len(group)).backward()
                running += loss.item()
            if config["clip"]:
                nn.utils.clip_grad_norm_(net.parameters(), config["clip"])
            opt.step()
            schedule.step()
        net.eval()
        history.append(dict(epoch=epoch + 1, train_loss=running / len(rows), **(watch(model) if watch else {})))
        print(json.dumps(history[-1]), flush=True)
        net.train()
    opt.zero_grad(set_to_none=True)
    net.eval()
    return model, history


def values(model, pairs):
    output = model.predict_proba([p.texts() for p in pairs]).tolist()
    return {p.pair_id: row for p, row in zip(pairs, output, strict=True)}


def explore(name, limit=None):
    pin = locked() if limit is None else "0" * 64
    train, held = split(tb.load()[1]["train"])
    train, held = train[:limit], held[:limit]

    def watch(model):
        m = pt.score(held, values(model, held))
        return dict(f1_macro=m["metrics"]["f1_macro"], log_loss=m["metrics"]["log_loss"], confusion=m["confusion_on_valid"])
    start = perf_counter()
    _, history = fit(train, CONFIGS[name], pin, watch)
    result = dict(config=name, train=len(train), holdout=len(held), protocol_sha256=pin,
                  seconds=round(perf_counter() - start), history=history)
    if limit is None:
        tb.publish(WORK / f"do-{name}.json", tb.encode(result))
    return result


def chosen():
    for name in ("A", "B"):
        path = WORK / f"do-{name}.json"
        tb.require(path.is_file(), "EXPLORE_" + name + "_FIRST")
        done = json.loads(path.read_bytes())
        tb.require(done["protocol_sha256"] == locked(), "PROTOCOL_CHANGED")
        if done["history"][-1]["f1_macro"] >= PASS:
            return name
    raise ValueError("NO_CONFIG_PASSED")


def full():
    import torch
    pin, name = locked(), chosen()
    tb.require(not RESULT.exists(), "ALREADY_RUN")
    _, data = tb.load()
    dev = data["dev"]
    torch.cuda.reset_peak_memory_stats()
    start = perf_counter()
    model, history = fit(data["train"], CONFIGS[name], pin)
    seconds = perf_counter() - start
    mine = values(model, dev)
    (WORK / "checkpoints").mkdir(exist_ok=True)
    with tb.same_device():
        package = hl._checkpoint(WORK, model, "M10", [p.texts() for p in dev], list(mine.values()), "H27_DEV_ONLY")
    tb.publish(WORK / "du-doan-dev.json", tb.encode(mine))
    old = json.loads(Path(__file__).with_name("ket_qua_h25.json").read_bytes())
    outputs = {"M10_H27": mine}
    for path in (tb.WORK / old["run"] / "runs").glob("*.json"):
        run = json.loads(path.read_bytes())
        if run["model_id"] in ("M09", "M10"):
            outputs[run["model_id"]] = {p["pair_id"]: p["value"] for p in run["predictions"]}
    hold = pt.flagged() & {p.pair_id for p in dev}
    rows, samples = pt.analyse(dev, outputs, old["majority"], hold)
    tb.require(all(rows[m]["metrics"] == old["results"][m]["metrics"] for m in ("M09", "M10")), "H25_DRIFT")
    result = dict(scope="DEV_ONLY_SUPPLEMENTARY", labels="Theo nhãn ViFactCheck", protocol_sha256=pin, config=name,
                  settings=CONFIGS[name], n=len(dev), test_opened=False, checkpoint_sha256=package,
                  train_seconds=round(seconds), peak_vram_bytes=torch.cuda.max_memory_allocated(), history=history,
                  explored={c: json.loads((WORK / f"do-{c}.json").read_bytes())["history"]
                            for c in CONFIGS if (WORK / f"do-{c}.json").is_file()},
                  result=rows["M10_H27"], h25_model_still_chosen=old["chosen_on_dev"],
                  m09_minus_this_f1_interval=pt.interval(samples["M09"] - samples["M10_H27"]))
    tb.publish(RESULT, tb.encode(result))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("khoa", "do", "chay"))
    parser.add_argument("--ma", choices=tuple(CONFIGS))
    parser.add_argument("--thu", type=int, help="Chỉ thử mã với vài cặp, không lưu")
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if args.command == "khoa":
        tb.publish(LOCK, tb.encode(protocol()))
        print(tb.digest(LOCK.read_bytes()))
    else:
        done = explore(args.ma, args.thu) if args.command == "do" else full()
        print(json.dumps({k: v for k, v in done.items() if k not in ("explored", "history")}, ensure_ascii=False, indent=1))
