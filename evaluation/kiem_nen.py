"""Kiểm đúng hai encoder nền trên máy dự án, không học hay dự đoán nhãn."""
import gc
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1')
import torch
from evaluation import mang
from evaluation.huan_luyen import INPUT

BASE = {
    'M09': ('vinai/phobert-base','ce23bbd954438fd5299906435183a8f9c93d009a',
            'pytorch_model.bin',542923308,'a0b0f0912c710147fbaac015b0a4011216a0061a56c03b840b639e40d3bb49cc'),
    'M10': ('FacebookAI/xlm-roberta-base','e73636d4f797dec63c3081bb6ed5c7b0bb3f2089',
            'model.safetensors',1115567652,'6fd4797bc397c3b8b55d6bb5740366b57e6a3ce91c04c77f22aafc0c128e6feb'),
}


def inspect(mid):
    repo,revision,name,size,digest=BASE[mid]
    folder=INPUT/mid
    path=mang._base_weights(folder,digest)
    if path.name!=name or path.resolve()!=path or path.stat().st_size!=size:
        raise ValueError('Unexpected weights file')
    torch.manual_seed(42)
    model=mang._Neural(mid,False,42,None,torch.device('cpu'),None,digest)
    source=model.config['source']
    if (source['repo'],source['revision'])!=(repo,revision):
        raise ValueError('Unexpected tokenizer')
    mang._initialize_encoder(model.network,path)
    network=model.network.roberta.eval()
    # Không dùng đầu phân loại chưa học. Kiểm số chiều trên câu tự tạo.
    tokens=model._encode([('Bạn Mai có ba bút.', 'Mai có ba chiếc bút mới.')])
    ids=torch.tensor(tokens,dtype=torch.long)
    with torch.inference_mode():
        y=network(input_ids=ids,attention_mask=torch.ones_like(ids)).last_hidden_state
        if tuple(y.shape)!=(1,len(tokens[0]),768) or not torch.isfinite(y).all().item():
            raise ValueError('Invalid encoder output')
    return dict(model=mid,repo=repo,revision=revision,file=name,size=size,sha256=digest,
                tensors=len(network.state_dict()),shape=list(y.shape),finite=True,training=False)


if __name__=='__main__':
    torch.set_num_threads(4)
    report={}
    for mid in BASE:
        report[mid]=inspect(mid)
        print(mid,report[mid]['shape'],flush=True)
        gc.collect()
    dest=Path(__file__).with_name('trong_so_h20.json')
    raw=(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
    if dest.exists():
        if dest.read_bytes()!=raw:
            raise ValueError('Evidence drift')
    else:
        with dest.open('xb') as f:
            f.write(raw)
