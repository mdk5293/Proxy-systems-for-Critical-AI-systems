"""Offline two-stage pilot: recompute metadata and code features; never execute candidate code."""
import ast, collections, csv, hashlib, io, itertools, json, keyword, pathlib, platform, re, statistics, time, tokenize, sys
import numpy as np
import sklearn
from sklearn.ensemble import RandomForestClassifier
import compare_pairs as cp
import verify_functions as initial
import verify_expansion as expanded
import verify_targeted as targeted
W=pathlib.Path(__file__).resolve().parent/'work'
A=W/'cohort_audit'; M=W/'ml_pilot'
def readcsv(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def writecsv(p,rows):
    with p.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def main():
    manifest=cp.read(M/'manifest.json'); cohort={r['id']:r for r in readcsv(A/'cohort.csv')}; pairs=readcsv(A/'pairs.csv'); split=readcsv(M/'split.csv')
    for n,h in manifest['inputs'].items():
        if digest(A/n)!=h:raise ValueError('ML input changed: '+n)
    train={r['id'] for r in split if r['partition']=='train'}; test=sorted(r['id'] for r in split if r['partition']=='test')
    assert len(train)==len(test)==6 and not train.intersection(test) and set(cohort)==train.union(test)
    assert not {cohort[i]['provisional_group'] for i in train}.intersection(cohort[i]['provisional_group'] for i in test)
    cfgs={}
    for folder,config in [(W,initial.CONFIG),(W/'expansion'/expanded.RUN,expanded.CONFIG),(W/'targeted'/targeted.RUN,targeted.CONFIG)]:
        for sid,cfg in config.items():
            if sid in cohort:cfgs[sid]=(folder,cfg)
    def metadata(i):
        folder,_=cfgs[i]; r=cohort[i]; loc=folder/(r['repo'].replace('/','__') if folder==W else 'snapshots/'+r['identity']); m=cp.read(loc/'metadata.json')
        assert str(m['id'])==r['identity'];return m
    def code(i):
        folder,cfg=cfgs[i]; raw=(folder/'source_review'/cfg.get('file',i+'.source.txt')).read_bytes()
        assert hashlib.sha256(raw).hexdigest()==cohort[i]['source_sha256']==cfg['sha256']
        if folder==W:
            lines=raw.decode().splitlines(keepends=True); start=next(j for j,l in enumerate(lines) if l.startswith('def '+cfg['function']+'(')); end=next((j for j in range(start+1,len(lines)) if re.match(r'^(def |class |if __name__|[^\s#].*?=)',lines[j])),len(lines)); module=ast.parse(''.join(lines[start:end]))
        else:
            nodes=[n for n in ast.parse(raw.decode()).body if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in cfg['functions']]; assert [n.name for n in nodes]==cfg['functions']; module=ast.Module(body=nodes,type_ignores=[])
        for n in ast.walk(module):
            if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)) and ast.get_docstring(n) is not None:n.body.pop(0)
        tokens=[]
        for t in tokenize.generate_tokens(io.StringIO(ast.unparse(module)).readline):
            if t.type==tokenize.NAME:tokens.append(t.string if keyword.iskeyword(t.string) else 'ID')
            elif t.type in (tokenize.NUMBER,tokenize.STRING):tokens.append('LITERAL')
            elif t.type==tokenize.OP:tokens.append(t.string)
            elif t.type in (tokenize.INDENT,tokenize.DEDENT,tokenize.NEWLINE):tokens.append(tokenize.tok_name[t.type])
        def walk(n):
            yield type(n).__name__
            for c in ast.iter_child_nodes(n):yield from walk(c)
        return set(cp.grams(tokens)),collections.Counter(cp.grams(list(walk(module))))
    def matrix(rows):return np.array([[float(str(r[k]).lower()=='true') if k=='both_topics_empty' else float(r[k]) for k in manifest['retained_features']] for r in rows])
    tr=[r for r in pairs if {r['anchor'],r['candidate']}<=train]; assert len(tr)==15
    t=time.perf_counter_ns(); model=RandomForestClassifier(n_estimators=200,random_state=42,class_weight='balanced',n_jobs=1); model.fit(matrix(tr),[int(r['reference_label']) for r in tr]); train_ms=(time.perf_counter_ns()-t)/1e6
    budget=manifest['budget']; assert budget==2
    expected={(r['anchor'],r['candidate']) for r in readcsv(M/'rankings.csv') if r['method']=='random_forest' and r['retained']=='1'}
    lookup={tuple(sorted((r['anchor'],r['candidate']))):r for r in pairs}
    def screen(a,others):
        ma=metadata(a); rows=[cp.features(ma,metadata(b)) for b in others]; probs=model.predict_proba(matrix(rows))[:,list(model.classes_).index(1)]; return sorted(zip(others,probs),key=lambda x:(-x[1],x[0]))[:budget]
    def run(method,screened):
        screen_ns=code_ns=0; selections=[]; count=0; retained=[]
        for a in test:
            others=[b for b in test if b!=a]; t=time.perf_counter_ns()
            if screened:others=[b for b,_ in screen(a,others)]
            screen_ns+=time.perf_counter_ns()-t; retained.extend((a,b) for b in others)
            t=time.perf_counter_ns(); ac=code(a); scores=[]
            for b in others:
                bc=code(b); v=cp.jaccard(ac[0],bc[0]) if method=='token' else cp.cosine(ac[1],bc[1]); scores.append((b,v)); count+=1
            selections.append((a,*sorted(scores,key=lambda x:(-x[1],x[0]))[0])); code_ns+=time.perf_counter_ns()-t
        return selections,retained,count,screen_ns/1e6,code_ns/1e6
    # Verify recomputation against previously audited scores (outside timing).
    for a,b in itertools.combinations(test,2):
        r=lookup[a,b]; f=cp.features(metadata(a),metadata(b)); assert all(abs(float(f[k])-float(r[k]))<1e-10 for k in cp.WEIGHTS)
        x,y=code(a),code(b); assert abs(cp.jaccard(x[0],y[0])-float(r['token_trigram_jaccard']))<1e-10 and abs(cp.cosine(x[1],y[1])-float(r['ast_trigram_cosine']))<1e-10
    results=[]; details=[]; timing=[]; reps=30
    for method in ('token','ast'):
        paths=[False,True]; baseline={}
        for screened in paths:
            sel,ret,count,_,_=run(method,screened)
            if screened and set(ret)!=expected:raise ValueError('Random forest shortlist differs from Step 11; check library versions before proceeding')
            tp=sum(cohort[a]['contract']==cohort[b]['contract'] for a,b,v in sel); relevant_retained=sum(cohort[a]['contract']==cohort[b]['contract'] for a,b in ret)
            if not screened:baseline={a:b for a,b,v in sel}
            results.append(dict(comparator=method,pipeline='screened' if screened else 'exhaustive',comparisons=count,relevant_retained=relevant_retained,final_tp=tp,final_fp=6-tp,final_fn=6-tp,final_precision=tp/6,final_recall=tp/6,final_f1=tp/6,exhaustive_top1_preserved=sum(b==baseline[a] for a,b,v in sel)))
            details.extend(dict(comparator=method,pipeline='screened' if screened else 'exhaustive',anchor=a,candidate=b,score=v,label=int(cohort[a]['contract']==cohort[b]['contract'])) for a,b,v in sel)
        # Warm filesystem cache; alternate order to reduce order effects. No precomputed pair scores used.
        for rep in range(reps):
            for screened in (paths if rep%2==0 else paths[::-1]):
                t=time.perf_counter_ns(); _,_,count,sm,cm=run(method,screened); elapsed=(time.perf_counter_ns()-t)/1e6
                timing.append(dict(comparator=method,pipeline='screened' if screened else 'exhaustive',repeat=rep+1,comparisons=count,screen_ms=sm,code_ms=cm,total_ms=elapsed))
    out=W/'pipeline_benchmark';out.mkdir(exist_ok=True)
    for r in results:
        times=[x['total_ms'] for x in timing if x['comparator']==r['comparator'] and x['pipeline']==r['pipeline']]; r['median_ms']=statistics.median(times); r['min_ms']=min(times);r['max_ms']=max(times)
        base=next(x for x in results if x['comparator']==r['comparator'] and x['pipeline']=='exhaustive');r['speedup']=base['median_ms']/r['median_ms'];print(r['comparator'],r['pipeline'],'comparisons',r['comparisons'],'final relevant',r['final_tp'],'/ 6','median ms',round(r['median_ms'],3),'speedup',round(r['speedup'],3))
    writecsv(out/'metrics.csv',results);writecsv(out/'final_rankings.csv',details);writecsv(out/'timings.csv',timing)
    (out/'manifest.json').write_text(json.dumps(dict(python=platform.python_version(),sklearn=sklearn.__version__,numpy=np.__version__,platform=platform.platform(),processor=platform.processor(),repeats=reps,train_fit_ms=train_ms,train_ids=sorted(train),test_ids=test,screen_budget=budget,final_budget=1,inputs={str(p.relative_to(W)):digest(p) for p in [A/'cohort.csv',A/'pairs.csv',M/'manifest.json',M/'split.csv',M/'rankings.csv']},limitations='Offline warm filesystem cache, local snapshot reads, metadata feature computation, RF inference, source hash and parsing plus both token/AST representations per segment (shared preparation for each comparator), ranking. No network acquisition, segment localization, training feature extraction or labeling in timed paths. Model fitting reported separately. Per-anchor feature preparation reused within anchor only; no cross-anchor caching. Directed comparisons, one exploratory split, no tuning. Final top-one fixed for both methods; not a calibrated classifier.'),indent=2),encoding='utf-8')
    print('Output:',out)
if __name__=='__main__':main()
