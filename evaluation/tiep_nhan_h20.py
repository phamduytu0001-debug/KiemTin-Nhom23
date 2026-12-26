"""H20. Kiểm cặp, ghép quyết định người và lập hồ sơ nội bộ. Không cấp quyền tự động."""
from collections import Counter
from datetime import datetime
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'M02/data'),str(ROOT/'M02/dual')]
import kiem_k18 as k
from kiem_k18 import n
from phan_xu_n12 import LocalChair, joined
from phan_xu_k18 import joined as joined_k
from evaluation.huan_luyen import Pair, check_splits
from evaluation.kiem_nen import BASE, INPUT
from evaluation import mang
from source import require

TOKEN_PATH = n.HOME/'kiem-token.dpapi'
REVIEW_PATH = n.HOME/'de-xuat.dpapi'
PART = {'N':'train','K':'calibration','D':'dev'}
FIXED = {'train':12, 'calibration':18, 'dev':9}
TOKEN_PIN = '05dbdbf235eb23e7c89289b411f566a72e24bbb9d480cb9b9c114aa07dd1ffaf'
RECEIPTS = {'N':'43beee9414010eac335d8ae9c815f99cfd92022660c10e6e85286474c7e05a7e',
            'K':'0bf1ae940377d9bc42a3f418ac6f59b483eed539c6a9165b9db7fd5db486880a'}


def collect(kd,nd):
    all_rows = {**nd,**kd}
    require(set(all_rows)==n.CODES|k.CODES|k.DEV,'Thiếu cặp')
    require(len({v['pair_sha256'] for v in all_rows.values()})==39,'Trùng cặp')
    return dict(sorted(all_rows.items()))


def token_check(rows):
    pairs = [(v['claim'],v['evidence']) for v in rows.values()]
    info = {'pairs':{c:v['pair_sha256'] for c,v in rows.items()}, 'models':{}}
    for mid in BASE:
        encoder=mang._Tokenizer(mid)
        encoded = encoder.encode(pairs)
        require(len(encoded)==len(rows),'Mất dòng')
        info['models'][mid]=dict(source=encoder.source, limit=encoder.limit, rows={
            code:dict(tokens=len(values),sha256=n.hashof(values)) for code,values in zip(rows,encoded,strict=True)})
    return info


def verify_tokens(info,rows):
    require(info['pairs']=={c:v['pair_sha256'] for c,v in rows.items()} and
            set(info['models'])==set(BASE),'Sai biên nhận token')
    counts={}
    for mid,entry in info['models'].items():
        repo,revision,_,_,pin=BASE[mid]
        require(entry['source']['repo']==repo and entry['source']['revision']==revision,'Sai bộ tách từ')
        require(set(entry['rows'])==set(rows) and entry['limit']=={'M09':256,'M10':512}[mid],'Sai mã')
        sizes=[x['tokens'] for x in entry['rows'].values()]
        require(min(sizes)>4 and max(sizes)<=entry['limit'],'Lỗi độ dài')
        mang._base_weights(INPUT/mid,pin)
        counts[mid]={'size':len(sizes),'max':max(sizes),'min':min(sizes)}
    return counts


def outcome_map(desk):
    require(desk.stage()[0]=='complete','C chưa chốt đủ hai lượt')
    decisions={}
    for key in desk.order:
        v=desk.rows[key]
        blind=desk.done['blind',key]
        final=desk.done['final',key]
        require(final['parent']==blind['seal'] and
                (final['choice']!='VALID' or blind['choice']==v['source']),'Lệch lý do')
        require(v['code'] not in decisions,'Lặp mã')
        decisions[v['code']]=dict(pair=v['pair'],source=v['source'],choice=final['choice'],
                                  binding=desk.binding,seal=final['seal'])
    return decisions


def verified_map(desk, prefix):
    decisions=outcome_map(desk)
    prior=n.read(desk.folder.parent/'ket-qua-C.dpapi')
    require(prior['scope']==desk.scope and prior['binding']==desk.binding and
            prior['approved'] is False and prior['training_allowed'] is False, 'Sai phạm vi')
    digest=n.sha(n.encode(prior))
    if prefix in RECEIPTS:
        require(digest==RECEIPTS[prefix], 'Sai dấu kết quả C')
    stamps=[datetime.fromisoformat(x['time']) for x in desk.done.values()]
    require(stamps==sorted(stamps) and stamps[len(decisions)-1]<stamps[len(decisions)],'Sai thứ tự hai lượt')
    for phase in ('blind','final'):
        require(len({desk.done[phase,key]['reason'].strip() for key in desk.order})==len(decisions),
                'Có lý do trùng trong cùng lượt, cần C đối chiếu trước')
    for key,row in zip(desk.order,prior['rows'],strict=True):
        code=desk.rows[key]['code']
        d=decisions[code]
        blind=desk.done['blind',key]
        require(code.startswith(prefix) and row==dict(code=code,pair=d['pair'],source=d['source'],
                blind=blind['choice'],decision=d['choice'],seals=[blind['seal'],d['seal']],
                eligible_for_review=d['choice']=='VALID'),'Sai biên nhận C')
    return decisions


def package(rows,decisions,token_sha256):
    require(set(decisions)==n.CODES|k.CODES and set(rows)==set(decisions)|k.DEV,'Thiếu quyết định')
    parts={side:[] for side in FIXED}
    disposition={}
    for code,v in rows.items():
        part=PART[code[0]]
        if code in k.DEV:
            prior=[(p,v[p+'_order']) for p in ('c','c2') if v[p+'_outcome']=='VALID']
            require(len(prior)==1 and prior[0][1] and v['part']=='dev','Thiếu C cũ')
            d=dict(pair=v['pair_sha256'],source=v['original_label'],choice='VALID',
                   binding=k.q.c.h.C2,order=prior[0])
        else:
            d=decisions[code]
            require(v['part']=={'train':'fit_candidate','calibration':'calibration_candidate'}[part],
                    'Chuyển sai vai dữ liệu')
        require(d['pair']==v['pair_sha256'] and d['source']==v['original_label'],'Lệch cặp hoặc nhãn')
        disposition[code]=d
        if d['choice']!='VALID':
            continue
        parts[part].append(Pair(pair_id=code,group_id=v['component'],source_id=v['group_id'],split=part,
                                claim=v['claim'],evidence=v['evidence'],label=d['source']))
    error=None
    try:
        check_splits(parts)
    except ValueError as exc:
        error=str(exc)
    summary={s:dict(candidate=FIXED[s],valid=len(part),class_counts=Counter(p.label for p in part),
                    sources=len({p.source_id for p in part}),components=len({p.group_id for p in part}))
             for s,part in parts.items()}
    result=dict(scope='H20_C2_INTERNAL_PROPOSAL',approved=False,training_allowed=False,test_allowed=False,
                rights=[n.RIGHTS,k.RIGHTS],pins=[n.h.PIN,k.PIN],token_receipt=token_sha256,
                outcomes=disposition,summary=summary,split_error=error,
                parts={s:[p.model_dump() for p in part] for s,part in parts.items()})
    return result


def main(op):
    require(op in ('kiem-token','kiem','de-xuat','ghi-nhan'),'kiem-token | kiem | de-xuat | ghi-nhan')
    if op=='kiem-token':
        data=collect(k.get_all(),n.collect())
        report=token_check(data)
        counts=verify_tokens(report,data)
        n.seal(TOKEN_PATH,n.encode(report),True)
        print('DG10',counts,n.sha(n.encode(report)))
        return
    kd=k.get_all(chair=True)
    nd=n.collect(chair=True)
    data=collect(kd,nd)
    info=n.read(TOKEN_PATH)
    require(n.sha(n.encode(info))==TOKEN_PIN,'Sai dấu token')
    print('DG10',verify_tokens(info,data))
    n_desk=LocalChair(*joined(),n.HOME/'C')
    k_desk=LocalChair(*joined_k(kd),k.HOME/'C')
    choices={}
    for title,desk in [('N12',n_desk),('K18',k_desk)]:
        summary=desk.summary()
        print(title,{key:summary[key] for key in ('blind','final','total')})
        if desk.stage()[0]=='complete':
            confirmed=verified_map(desk,title[0])
            choices.update(confirmed)
            print(title,Counter(d['choice'] for d in confirmed.values()),
                  Counter(d['source'] for d in confirmed.values() if d['choice']=='VALID'))
    if any(desk.stage()[0]!='complete' for desk in (n_desk,k_desk)):
        print('WAITING_C • Không tạo đầu vào huấn luyện')
        if op in ('de-xuat','ghi-nhan'):
            raise SystemExit(2)
        return
    proposal=package(data,choices,n.sha(n.encode(info)))
    print(proposal['summary'],proposal['split_error'] or 'Cấu trúc đủ. Cần xét Data Gate.')
    if op in ('de-xuat','ghi-nhan'):
        n.seal(REVIEW_PATH,n.encode(proposal),True)
        print('Hồ sơ nội bộ', n.sha(n.encode(proposal)), 'Chưa duyệt huấn luyện')
    if op=='ghi-nhan':
        publish(proposal)


def publish(proposal):
    public=dict(scope=proposal['scope'],approved=False,training_allowed=False,test_allowed=False,
                hashes=dict(token=TOKEN_PIN,receipt=n.sha(n.encode(proposal)),N12=n.h.PIN,K18_D09=k.PIN,
                            C1_C2=k.q.c.h.C2),splits=proposal['summary'],technical_issue=proposal['split_error'])
    for part,side in PART.items():
        public['splits'][side]['outcomes']=Counter(d['choice'] for code,d in proposal['outcomes'].items()
                                                    if code.startswith(part))
    n.h.s.save(ROOT/'M02/data/ket_qua_h20.json',n.encode(public))


if __name__=='__main__':
    main(sys.argv[1])
