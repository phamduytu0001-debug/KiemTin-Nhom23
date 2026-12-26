"""Fetch only allowlisted non-test resources into ignored storage. Never log signed URLs."""
from pathlib import Path
import hashlib, json, sys, urllib.request, urllib.error, os
root=Path(__file__).resolve().parents[2]
base=root/'runtime/lab'
items={
 'wiki':('datasets/High-Will/ViWikiFC','0089cbaac1a58458893b11c5cc067c4a37843f8c',['data/train.csv','data/dev.csv','README.md']),
 'nli':('MoritzLaurer/mDeBERTa-v3-base-mnli-xnli','8adb042d524ecd5c26d3e3ba0e3fbcf7e2d0864c',['config.json','tokenizer_config.json','tokenizer.json','spm.model','special_tokens_map.json','model.safetensors'])}


def get(k):
    name,rev,paths=items[k]
    route=name if name.startswith('datasets/') else 'models/'+name
    dest=base/k
    dest.mkdir(exist_ok=True,parents=True)
    with urllib.request.urlopen('https://huggingface.co/api/'+route+'/revision/'+rev+'?blobs=true',timeout=45) as resp:
        info=json.load(resp)
    if info['sha']!=rev:raise ValueError('revision')
    meta={r['rfilename']:r for r in info['siblings']}
    checks={}
    for f in paths:
        if f not in meta and f in ('tokenizer.json','special_tokens_map.json'):continue
        m=meta[f]
        p=dest/f.split('/')[-1]
        part=p.with_suffix(p.suffix+'.part')
        if not p.exists():
            start=part.stat().st_size if part.exists() else 0
            if start<m['size']:
                req=urllib.request.Request(f'https://huggingface.co/{name}/resolve/{rev}/{f}',
                    headers={'Range':f'bytes={start}-'} if start else {})
                with urllib.request.urlopen(req,timeout=120) as resp:
                    if start and (resp.status!=206 or not resp.headers.get('Content-Range','').startswith(f'bytes {start}-')):
                        raise ValueError('inconsistent partial download')
                    with part.open('ab' if start else 'xb') as stream:
                        for block in iter(lambda:resp.read(2**20),b''):stream.write(block)
        path=p if p.exists() else part
        with path.open('rb') as stream:h=hashlib.file_digest(stream,'sha256').hexdigest()
        if path.stat().st_size!=m['size']:raise ValueError('size')
        if 'lfs' in m:
            if h!=m['lfs']['sha256']:raise ValueError('LFS hash')
        else:
            blob=b'blob '+str(m['size']).encode()+b'\0'+path.read_bytes()
            if hashlib.sha1(blob).hexdigest()!=m['blobId']:raise ValueError('blob hash')
        if not p.exists():part.rename(p)
        checks[f]={'sha256':h,'size':m['size']}
        print(k,f,m['size'],'OK',flush=True)
    out=dict(name=name,revision=rev,license=info['cardData'].get('license'),files=checks)
    lock=Path(__file__).with_name(k+'.json')
    if lock.exists():
        if json.loads(lock.read_bytes())!=out:raise ValueError('lock mismatch')
    else:
        with lock.open('x',encoding='utf8',newline='\n') as f:json.dump(out,f,indent=2);f.write('\n')


if __name__=='__main__':
    try:get(sys.argv[1])
    except urllib.error.HTTPError as e:sys.exit(f'HTTP {e.code}')
    except OSError as e:sys.exit(type(e).__name__)
