"""Xuất bảng đối chiếu nội bộ từ biên nhận H20. Không chấm, không gán quyền."""
from html import escape
from collections import Counter
from pathlib import Path
import json
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'M02/data')]
from source import require, save, sha
from evaluation import tiep_nhan_h20 as gate
from evaluation.huan_luyen import Pair, check_splits, LABELS

OUT=gate.n.HOME
SPLITS={'train':'N · Huấn luyện', 'calibration':'K · Hiệu chỉnh', 'dev':'D · Đánh giá phát triển'}
LABEL_NAMES={'SUPPORTED':'Ủng hộ','REFUTED':'Bác bỏ','NEI':'Chưa đủ thông tin'}
REASONS={'INVALID':'Không hợp lệ','NEED_CONTEXT':'Cần ngữ cảnh','LABEL_MISMATCH':'Nhãn nguồn sai',
         'UNCERTAIN':'Chưa xác định','VALID':'Hợp lệ'}


def receipt(proposal, public):
    require(not any(proposal[k] for k in ('approved','training_allowed','test_allowed')),'Sai phạm vi')
    require(public['hashes']['receipt']==sha(gate.n.encode(proposal)) and
            public['hashes']['token']==gate.TOKEN_PIN,'Sai dấu tổng hợp')
    counts=public['splits']
    source=proposal['parts']
    require(set(source)==set(counts)==set(SPLITS),'Sai phạm vi chia')
    data={}
    for side in SPLITS:
        rows=data[side]=[Pair.model_validate(x) for x in source[side]]
        require(counts[side]['components']==len({x.group_id for x in rows}) and
                counts[side]['sources']==len({x.source_id for x in rows}), 'Lệch số nhóm')
        codes={c for c,v in proposal['outcomes'].items() if gate.PART[c[0]]==side and v['choice']=='VALID'}
        require(counts[side]['candidate']==gate.FIXED[side] and
                counts[side]['outcomes']==Counter(v['choice'] for c,v in proposal['outcomes'].items()
                                                  if gate.PART[c[0]]==side),'Lệch số lượng kiểm')
        require(len(rows)==len(codes)==counts[side]['valid'] and {x.pair_id for x in rows}==codes,
                'Lệch mã hợp lệ')
        for row in rows:
            prior=proposal['outcomes'][row.pair_id]
            require(prior['pair']==gate.n.hashof(dict(claim=row.claim,evidence=row.evidence))
                    and prior['source']==row.label and row.split==side,'Thay cặp hoặc nhãn')
        require({label:sum(x.label==label for x in rows) for label in LABELS}==
                {label:counts[side]['class_counts'].get(label,0) for label in LABELS},'Lệch phân bố')
    issue=None
    try:
        check_splits(data)
    except ValueError as e:
        issue=str(e)
    require(issue==public['technical_issue']==proposal['split_error'],'Sai kết quả kiểm')
    return {side:sha(gate.n.encode(source[side])) for side in SPLITS}


def render(public,pilot):
    stats=public['splits']
    reasons=[]
    labels=''.join(f'<th>{LABEL_NAMES[l]}</th>' for l in LABELS)
    cells=''
    for side,name in SPLITS.items():
        row=stats[side]
        cells+=f'<tr><th>{name}</th><td>{row["candidate"]}</td><td>{row["valid"]}</td>'
        for label in LABELS:
            value=row['class_counts'].get(label,0)
            cells+=f'<td>{value}</td>'
        cells+=f'<td>{row["components"]}</td></tr>'
        for k,v in row['outcomes'].items():
            if k!='VALID':
                reasons.append(f'<li>{name} · {v} cặp · {REASONS[k]}</li>')
    ok=sum(v['valid'] for v in stats.values())
    count=sum(v['candidate'] for v in stats.values())
    issue=public['technical_issue']
    message={'MISSING_CLASS':'Có phần thiếu lớp nhãn.',
             'INSUFFICIENT_FOR_CALIBRATION_OR_KNN':'Thiếu số mẫu để chạy hiệu chỉnh SVM hoặc KNN.'}.get(issue,
            'Cần xử lý lỗi kiểm đầu vào.' if issue else 'Đã qua kiểm cấu trúc và số lượng tối thiểu trong phần mềm.')
    quality=pilot['equal_fields']
    den=pilot['denominator']
    fields=[('Liên quan','relevance'),('Đủ điều kiện','eligibility'),('Mức chất lượng','tier'),
            ('Trọng tâm','critical'),('Mức quan trọng','importance')]
    bars=''.join(f'<div class="bar"><span>{name}</span><progress value="{quality[key]}" max="{den}"></progress>'
                 f'<b>{quality[key]}/{den}</b></div>' for name,key in fields)
    return f"""<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'">
<title>Nhóm 23 · Biên bản H20</title>
<style>
*{{box-sizing:border-box}}body{{background:#f4f5f1;color:#103a31;max-width:930px;margin:auto;padding:3vw 5vw;
font:16px/1.55 system-ui,sans-serif;font-variant-numeric:tabular-nums}}header{{display:flex;justify-content:space-between;gap:12px;
font-size:13px;font-weight:700;letter-spacing:.09em;border-bottom:4px solid #0f5b46;padding-bottom:16px}}
h1{{font-size:clamp(28px,5vw,46px);line-height:1.08;letter-spacing:-.035em}}h2{{font-size:21px;margin:30px 0 10px}}
strong{{color:#a52737}}.table{{overflow-x:auto}}table{{border-collapse:collapse;min-width:580px;width:100%;background:white}}
th,td{{text-align:right;padding:.62em;border-bottom:1px solid #d1dbd4}}th:first-child{{text-align:left}}
thead{{background:#0b463a;color:white;font-size:14px}}.bar{{display:grid;grid-template-columns:145px 1fr 58px;gap:8px;
align-items:center}}progress{{width:100%;accent-color:#0c7255}}aside{{color:#5b3929;border-left:4px solid #cba44a;padding-left:15px}}
small{{overflow-wrap:anywhere}}@media print{{body{{background:white;padding:0;font-size:13px}}h1{{font-size:28px}}h2{{margin-top:15px}}
.table{{overflow:visible}}th,td{{padding:.4em}}section{{break-inside:avoid}}}}
</style><header><span>NHÓM 23　/　KIỂM TIN</span><span>H20　·　25/12/2026</span></header>
<h1>Kiểm định dữ liệu trước huấn luyện</h1>
<strong>Hồ sơ trình duyệt · Test cuối đóng</strong>
<section><h2>ViFactCheck　/　{ok} trên {count} cặp hợp lệ</h2>
<p>Mỗi dòng gồm một phát biểu và đúng đoạn bằng chứng được chấm. Chỉ tính các cặp có quyết định hợp lệ của C. Giữ nguyên vai trò từng phần đã chia.</p>
<div class="table"><table><thead><tr><th>Phần</th><th>Đầu vào</th><th>Hợp lệ</th>{labels}<th>Cụm C2</th></tr></thead><tbody>{cells}</tbody></table></div>
<ul>{''.join(reasons)}</ul><aside>{message} Nhãn ủng hộ ở phần học chỉ có một ví dụ. Phần đánh giá đã từng dùng khi phát triển.
Một lỗi trên 9 cặp làm Accuracy thay đổi khoảng 11,11 điểm phần trăm. Không suy rộng sang tin tức nói chung.</aside>
<p>Cả hai bộ mã hóa gốc đều đã nạp được. Độ dài lớn nhất trên 39 ứng viên là 168/256 token ở PhoBERT và 226/512 ở XLM-R.</p></section>
<section><h2>Năm bài báo　/　Độ trùng trước phân xử</h2>
<p>Trong 38 việc rà bổ sung, C xác nhận 30 cùng đoạn, 5 khác đoạn và 3 bị chặn. Chỉ đối chiếu hai lựa chọn trên cùng đoạn.</p>
{bars}
<p>Đây là dữ liệu phát triển có gợi ý vị trí. Tỷ lệ trùng không phải độ chính xác của mô hình. Không dùng năm bài làm mẫu học hoặc đáp án S05.</p></section>
<small>Biên nhận SHA-256　{escape(public['hashes']['receipt'])}</small></html>""".encode()


def load_review():
    public=json.loads((ROOT/'M02/data/ket_qua_h20.json').read_bytes())
    proposal=gate.n.read(gate.REVIEW_PATH)
    hashes=receipt(proposal,public)
    draft=dict(input_hashes=hashes,proposal_sha256=public['hashes']['receipt'],
               base_weights={m:row[-1] for m,row in gate.BASE.items()},data_gate='PENDING',
               dataset='ViFactCheck',dataset_version='C2-H20-v1',evidence_mode='A-min-1',
               training_allowed=False,technical_issue=public['technical_issue'])
    return public,proposal,draft


def prepare_approved(plan_path):
    """Chỉ nhận kế hoạch đã được phê duyệt, khóa bằng mã băm sẵn trong huan_luyen."""
    from evaluation import huan_luyen as hl
    require(hl.APPROVED_PLAN_SHA256 is not None, 'TRAINING_NOT_APPROVED')
    raw=gate.n.local(plan_path)
    require(sha(raw)==hl.APPROVED_PLAN_SHA256,'Sai kế hoạch')
    plan=hl.Plan.model_validate(gate.n.decode(raw))
    public,proposal,draft=load_review()
    require(public['technical_issue'] is None and plan.dataset_version==draft['dataset_version']
            and plan.evidence_mode==draft['evidence_mode'] and
            all(getattr(plan,mid+'_sha256')==pin for mid,pin in draft['base_weights'].items()) and
            all(getattr(plan,side+'_sha256')==pin for side,pin in draft['input_hashes'].items()),
            'Sai phạm vi hoặc không đủ điều kiện kỹ thuật')
    files={hl.INPUT/(side+'.json'):gate.n.encode(proposal['parts'][side]) for side in SPLITS}
    files[hl.INPUT/'ke-hoach.json']=raw
    for path,body in files.items():
        require(path.resolve()==path and (not path.exists() or gate.n.local(path)==body),'Sai đường dẫn hoặc phiên bản')
    for path,body in files.items():
        save(path,body)
    checked,_=hl._approved()
    print(check_splits(checked))


def main():
    if sys.argv[1:]==['ban-giao']:
        prepare_approved(OUT/'ke-hoach-da-duyet.json')
        return
    require(not sys.argv[1:],'Chỉ hỗ trợ xem hồ sơ hoặc ban-giao')
    public,_,draft=load_review()
    pilot=json.loads((ROOT/'M02/benchmark/ket_qua_h20.json').read_bytes())
    save(OUT/'doi-chieu.json',gate.n.encode(draft))
    save(OUT/'Ket-qua-H20.html',render(public,pilot))
    print('H20 • Hồ sơ trình nhóm',sha(gate.n.encode(draft)))


if __name__=='__main__':
    main()
