"""Exploratory group-disjoint ML demonstration, not formal validation."""
import csv, itertools, json, hashlib, platform
from pathlib import Path
import numpy as np
import sklearn
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import precision_score, recall_score, f1_score
ROOT=Path(__file__).resolve().parent/'work'
SRC=ROOT/'cohort_audit'
OUT=ROOT/'ml_pilot'
FEATURES=['topic_jaccard','lexical_jaccard','language_match','star_similarity','recency_similarity','subdomain_match','both_topics_empty']
def read(name):
    with (SRC/name).open(encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))
def write(name,rows):
    with (OUT/name).open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def main():
    cohort=read('cohort.csv'); pairs=read('pairs.csv'); byid={r['id']:r for r in cohort}
    assert len(cohort)==len(byid)==12 and len(pairs)==66
    assert len({tuple(sorted((r['anchor'],r['candidate']))) for r in pairs})==66
    for r in pairs:
        assert r['anchor']!=r['candidate']
        assert int(r['reference_label'])==int(byid[r['anchor']]['contract']==byid[r['candidate']]['contract'])
    # Fixed, score-independent split: first lexicographic valid two IDs per class.
    train=set()
    for kind in sorted({r['contract'] for r in cohort}):
        ids=sorted(r['id'] for r in cohort if r['contract']==kind)
        assert len(ids)==4
        for selected in itertools.combinations(ids,2):
            other=set(ids)-set(selected)
            if not ({byid[i]['provisional_group'] for i in selected}&{byid[i]['provisional_group'] for i in other}):
                train.update(selected);break
        else: raise ValueError('No feasible split')
    test=set(byid)-train
    assert len(train)==len(test)==6
    assert not ({byid[i]['provisional_group'] for i in train}&{byid[i]['provisional_group'] for i in test})
    tr=[r for r in pairs if {r['anchor'],r['candidate']}<=train]
    te=[r for r in pairs if {r['anchor'],r['candidate']}<=test]
    assert len(tr)==len(te)==15
    def matrix(rows):
        return np.array([[float(r[k]) if k!='both_topics_empty' else float(r[k].lower()=='true') for k in FEATURES] for r in rows])
    x=matrix(tr); xt=matrix(te); y=np.array([int(r['reference_label']) for r in tr]); yt=np.array([int(r['reference_label']) for r in te])
    keep=np.ptp(x,axis=0)>0
    assert keep.any() and set(y)=={0,1}
    models={'logistic':make_pipeline(StandardScaler(),LogisticRegression(random_state=42,max_iter=1000,class_weight='balanced')),'random_forest':RandomForestClassifier(n_estimators=200,random_state=42,class_weight='balanced',n_jobs=1)}
    scores={}
    for name,model in models.items():
        model.fit(x[:,keep],y); scores[name]=model.predict_proba(xt[:,keep])[:,list(model.classes_).index(1)]
    for name,key in [('metadata','metadata_base_score'),('lexical','lexical_jaccard'),('token','token_trigram_jaccard'),('ast','ast_trigram_cosine')]: scores[name]=[float(r[key]) for r in te]
    # Directed anchor-specific ranking; exact fixed budget 2 of 5. No test threshold tuning.
    predictions=[]; metrics=[]
    def evaluate(name,values):
        directed={i:[] for i in test}
        for r,v in zip(te,values):
            a,b=r['anchor'],r['candidate']; label=int(r['reference_label'])
            directed[a].append((b,float(v),label));directed[b].append((a,float(v),label))
        labels=[]; pred=[]
        for a in sorted(directed):
            ranked=sorted(directed[a],key=lambda t:(-t[1],t[0]))
            for rank,(b,v,label) in enumerate(ranked,1):
                chosen=int(rank<=2);labels.append(label);pred.append(chosen)
                predictions.append(dict(method=name,anchor=a,candidate=b,rank=rank,score=v,label=label,retained=chosen))
        tp=sum(t*p for t,p in zip(labels,pred));fp=sum((1-t)*p for t,p in zip(labels,pred));fn=sum(t*(1-p) for t,p in zip(labels,pred));tn=sum((1-t)*(1-p) for t,p in zip(labels,pred))
        metrics.append(dict(method=name,tp=tp,fp=fp,fn=fn,tn=tn,precision=precision_score(labels,pred,zero_division=0),recall=recall_score(labels,pred),f1=f1_score(labels,pred),specificity=tn/(tn+fp),candidate_reduction=1-sum(pred)/len(pred)))
    for name,values in scores.items(): evaluate(name,values)
    # Random comparison: exact expected metrics at the same budget.
    # Analytic expected metrics (one relevant of five per anchor, two retained).
    random_expected=dict(precision=.2,recall=.4,f1=2*.2*.4/(.2+.4),specificity=.6,candidate_reduction=.6)
    # Expected false positives=2-.4=1.6 of 4 negatives, specificity=.6.
    random_expected['specificity']=.6
    OUT.mkdir(parents=True,exist_ok=True)
    write('metrics.csv',metrics);write('rankings.csv',predictions)
    write('split.csv',[dict(id=i,contract=byid[i]['contract'],group=byid[i]['provisional_group'],partition='train' if i in train else 'test') for i in sorted(byid)])
    manifest=dict(python=platform.python_version(),sklearn=sklearn.__version__,numpy=np.__version__,features=FEATURES,retained_features=[k for k,v in zip(FEATURES,keep) if v],train_pairs=len(tr),test_pairs=len(te),train_positive=int(y.sum()),test_positive=int(yt.sum()),cross_partition_pairs_omitted=len(pairs)-len(tr)-len(te),budget=2,random_expected=random_expected,inputs={n:hashlib.sha256((SRC/n).read_bytes()).hexdigest() for n in ['cohort.csv','pairs.csv']},limitations='Single exploratory split; no validation partition, no hyperparameter tuning, no operational retrieval or end-to-end timing. Static groups provisional. Token/AST are ranking controls only.')
    (OUT/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print('Train:',sorted(train),'Test:',sorted(test)); print('Train/test pairs:',len(tr),len(te),'cross-partition omitted:',manifest['cross_partition_pairs_omitted'])
    for r in metrics: print(r['method'], 'retained relevant',r['tp'],'/ 6', 'F1',round(r['f1'],4),'reduction',r['candidate_reduction'])
    print('Output:',OUT)
if __name__=='__main__': main()
