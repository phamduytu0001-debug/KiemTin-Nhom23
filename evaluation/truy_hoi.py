"""S03 và S07 §28–30. D55 chỉ chạy ngoại tuyến, không thay Top-5 của pipeline."""
from dataclasses import dataclass
from math import ceil
from time import perf_counter_ns

from backend.app.truy_hoi import rank_windows, windows
from .chi_so import division, index


@dataclass(frozen=True)
class Trial:
    ranking: tuple[tuple[str,int,int],...]
    usable_rank: int | None
    extra_checked: int
    baseline_ns: int
    extra_ns: int


def locator(source,span):
    return source.source_id,span.start,span.end


def measure(query,sources,method,judge):
    """Không nhận nhãn chuẩn. judge nhận câu, nguồn và vị trí, trả True chỉ khi A/B đủ điều kiện."""
    start=perf_counter_ns()
    ranked=rank_windows(query,sources,method)
    keys=tuple(locator(s,span) for (s,span,_),_ in ranked)
    if len(keys)!=len(set(keys)):
        raise ValueError("DUPLICATE_PASSAGE")

    def usable(index):
        (source,span,_),_=ranked[index]
        decision=judge(query,source,span)
        if type(decision) is not bool:
            raise ValueError("INVALID_ASSESSMENT")
        return decision

    head=[i+1 for i in range(min(5,len(keys))) if usable(i)]
    boundary=perf_counter_ns()
    first=head[0] if head else None
    extra=0
    if first is None:
        for i in range(5,len(keys)):
            extra+=1
            if usable(i):
                first=i+1
                break
    elapsed=perf_counter_ns()-boundary if extra else 0
    return Trial(keys,first,extra,boundary-start,elapsed)


def percentiles(ns):
    values=sorted(ns)
    return {f"p{q}_ms":values[ceil(len(values)*q/100)-1]/1e6 if values else None for q in (50,95)}


def metrics(reference,observed):
    """Giữ mẫu số theo danh sách tham chiếu. None = thiếu tham chiếu, tách khỏi tính recall."""
    refs=index(reference)
    trials=index(observed)
    if not refs or not trials.keys()<=refs.keys():
        raise ValueError("ROSTER_MISMATCH")
    hit=found=ref_count=n0=recovered=extra=0
    reciprocal=recall=0.
    failed=[]
    baseline,delta=[],[]
    for key,truth in refs.items():
        trial=trials.get(key)
        if trial is None:
            failed.append(key)
        else:
            if not isinstance(trial,Trial) or (trial.usable_rank is not None
                      and not 1<=trial.usable_rank<=len(trial.ranking)):
                raise ValueError("INVALID_TRIAL")
            baseline.append(trial.baseline_ns)
            delta.append(trial.extra_ns)
            extra+=trial.extra_checked
            if trial.usable_rank is None or trial.usable_rank>5:
                n0+=1
                recovered+=int(trial.usable_rank is not None)
        if not truth:
            continue
        if len(set(truth))!=len(truth):
            raise ValueError("DUPLICATE_REFERENCE")
        ref_count+=1
        head=trial.ranking[:5] if trial else ()
        matches=[i for i,p in enumerate(head,1) if p in truth]
        found+=len(matches)
        recall+=len(matches)/len(truth)
        if matches:
            hit+=1
            reciprocal+=1/matches[0]
    n=len(refs)
    return dict(n=n,with_reference=ref_count,without_reference=n-ref_count,missing=failed,
       hit_count=hit,hit_at_5=division(hit,ref_count),precision_at_5=division(found,5*ref_count),
       macro_recall_at_5=division(recall,ref_count),mrr_at_5=division(reciprocal,ref_count),
       n0_observed=n0,recovered=recovered,extra_checked=extra,
       recovery_rate=division(recovered,n0) if not failed else None,
       overall_gain=division(recovered,n) if not failed else None,
       latency_n=len(baseline),baseline=percentiles(baseline),extra=percentiles(delta))


def synthetic():
    """Ba claim có đoạn chuẩn và một ca thiếu. Khóa vị trí trước xếp hạng."""
    from backend.app.hop_dong import SourceDocument,digest
    from backend.app.mo_phong import WHEN, PATTERN, REFERENCE
    queries={}
    refs={}
    for key,noise,answer in (("a",0,True),("b",5,True),("c",7,True),("d",6,False)):
        year=2020+"abcd".index(key)
        query=f"Năm {year}, đảo Giả Lập có 12 trạm đo."
        lines=[f"Năm {year}, đảo Giả Lập có 12 trạm đo theo dự thảo {i}." for i in range(noise)]
        if answer:
            lines.append(f"Sổ địa phương năm {year} ghi nhận đảo Giả Lập có 10 trạm đo.")
        body="\n".join(lines)
        source=SourceDocument(source_id=key,url=f"https://mau.example/{key}",content=body,
                              content_hash=digest(body),retrieved_at=WHEN)
        queries[key]=(query,(source,))
        refs[key]={locator(source,list(windows(body))[-1])} if answer else None
    def judge(query,source,span):
        x=PATTERN.fullmatch(query)
        y=REFERENCE.fullmatch(source.content[span.start:span.end])
        return bool(x and y and x[1]==y[1] and x[3]==y[3])
    out={}
    for method in ("TFIDF","BM25"):
        trials={k:measure(q,docs,method,judge) for k,(q,docs) in queries.items()}
        out[method]=dict(metrics(refs.items(),trials.items()),
                         first_usable={k:t.usable_rank for k,t in trials.items()})
    return out


if __name__=="__main__":
    import json
    print(json.dumps(synthetic(),indent=2))
