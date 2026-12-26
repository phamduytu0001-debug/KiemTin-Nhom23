"""Đối chiếu duy nhất lượt H20 đã ghim. Không gọi fit, dự đoán lại hoặc tải checkpoint vào mã."""
import csv
from hashlib import file_digest
import json
from pathlib import Path
import sys
from zipfile import ZipFile
import numpy as np
from sklearn.metrics import confusion_matrix, accuracy_score, precision_recall_fscore_support

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'M02/data')]
from source import require, save
from evaluation import huan_luyen as h
from evaluation.chi_so import METRICS
from evaluation.thuc_nghiem import MODELS, compare_dev

FOLDER=h.WORK/'CONTROLLED_DEV_ONLY-20261225T032634620110Z'
PIN='6952c959e797a13472900e8257b64da966082f1322aeaa3513037f46c30a2d17'
OUT=Path(__file__).with_name('ket_qua_h20.json')


def digest(path):
    with path.open('rb') as stream:
        return file_digest(stream,'sha256').hexdigest()


def independent(truth, probabilities):
    x=np.asarray(probabilities,dtype=np.float64)
    y=np.asarray(truth)
    require(x.shape==(len(y),3) and np.isfinite(x).all() and (x>=0).all() and (x<=1).all()
            and np.allclose(x.sum(axis=1),1,atol=1e-6,rtol=0),'Xác suất không hợp lệ')
    pred=x.argmax(axis=1)
    p,r,f,_=precision_recall_fscore_support(y,pred,labels=[0,1,2],average='macro',zero_division=0)
    eps=np.finfo(np.float64).eps
    ll=-np.log(np.clip(x[np.arange(len(y)),y],eps,1-eps)).mean()
    scores=[accuracy_score(y,pred),p,r,f,ll]
    return dict(zip(METRICS,scores,strict=True)),confusion_matrix(y,pred,labels=[0,1,2]).tolist()


def check():
    require(digest(FOLDER/'ket-qua.json')==PIN,'Sai dấu báo cáo')
    report=json.loads((FOLDER/'ket-qua.json').read_bytes())
    for path,key in [('bang.csv','table_sha256'),('giao-thuc.json','input_summary_sha256'),
                     ('moi-truong.json','environment_lock_hash'),('manifest.json','manifest_sha256')]:
        require(digest(FOLDER/path)==report[key],'Sai tệp '+path)
    repeat=compare_dev(FOLDER/'manifest.json',expected_hash=report['manifest_sha256'])
    # Bộ đo trả thứ tự nhãn dạng tuple. So sánh cùng biểu diễn JSON của hồ sơ lưu.
    require(all(report[key]==val for key,val in json.loads(json.dumps(repeat,allow_nan=False)).items()),
            'Đánh giá lại không khớp')
    info=json.loads((FOLDER/'giao-thuc.json').read_bytes())
    require(report['n']==9 and report['completed']==10 and info['scope']=='CONTROLLED_DEV_ONLY'
            and info['plan_sha256']==h.APPROVED_PLAN_SHA256 and not report['d216']['eligible'],
            'Sai phạm vi hoặc quyền')
    data,plan=h._approved()
    protocol,reference,counts,hashes=h._protocol(data,plan)
    require(protocol==report['protocol'] and info['input_hashes']==hashes and info['reference']==reference,
            'Giao thức khác gói đã duyệt')
    truth=[h.LABELS.index(row['label']) for row in reference]
    with (FOLDER/'bang.csv').open(encoding='utf-8-sig',newline='') as stream:
        records=list(csv.DictReader(stream))
    public=[]
    for mid,summary,attempt,row in zip(MODELS,report['models'],report['attempts'],records,strict=True):
        run_path=FOLDER/'runs'/(attempt['run_sha256']+'.json')
        archive=FOLDER/'checkpoints'/(attempt['checkpoint_sha256']+'.bin')
        require(digest(run_path)==attempt['run_sha256'] and digest(archive)==attempt['checkpoint_sha256'],
                'Sai run hoặc checkpoint')
        with ZipFile(archive) as z:
            require(z.testzip() is None and 'schema.json' in z.namelist(),'Lỗi checkpoint')
            schema=json.loads(z.read('schema.json'))
        result=json.loads(run_path.read_bytes())
        require(summary['model_id']==attempt['model_id']==row['model_id']==schema['model_id']==mid
                and result['config']['smoke'] is False and result['seed']==42 and
                result['config']['plan_sha256']==info['plan_sha256'] and
                schema['scope']==row['scope']==info['scope'] and int(row['dev_n'])==9 and
                row['status']==summary['status']=='COMPLETE_DEV' and
                row['architecture']==summary['architecture']==MODELS[mid] and
                list(h.LABELS)==schema['label_order']==result['label_order'],'Sai định danh hoặc nhãn')
        if mid in ('M09','M10'):
            require(result['config']['weights_sha256']==getattr(plan,mid+'_sha256') and
                    result['config']['initialization']=='pretrained-base','Sai trọng số nền')
        preds=[]
        for obs,ref in zip(result['predictions'],reference,strict=True):
            require(obs['pair_id']==ref['pair_id'] and obs['pair_hash']==ref['pair_hash']
                    and obs['integrity_preserved'],'Sai cặp dự đoán')
            preds.append(obs['value'])
        metrics,matrix=independent(truth,preds)
        require(matrix==attempt['evaluation']['confusion_on_valid'],'Sai ma trận')
        for key,number in metrics.items():
            require(abs(number-summary['metrics'][key])<1e-12 and abs(number-float(row[key]))<1e-12,
                    'Lệch điểm '+key)
        public.append(dict(model_id=mid,name=MODELS[mid],metrics=summary['metrics'],confusion=matrix,
                           run_sha256=attempt['run_sha256'],checkpoint_sha256=attempt['checkpoint_sha256'],
                           device=attempt['resources']['device'],warnings=report['warnings'].get(mid,[])))
    return dict(experiment=FOLDER.name,scope=info['scope'],test_opened=False,deployment=False,
                dataset=plan.dataset_version,plan_sha256=info['plan_sha256'],report_sha256=PIN,
                table_sha256=report['table_sha256'],counts=counts,labels=h.LABELS,seed=42,
                comparison='9 dev pairs. Rows = reference, columns = prediction. Internal development only.',
                models=public)


if __name__=='__main__':
    report=check()
    print('10 mô hình • 90 dự đoán • 50 ô • 10 checkpoint',save(OUT,json.dumps(report,ensure_ascii=False,indent=2)+'\n'))
