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
    # Compare identical ranking semantics under three implementation policies.
    def optimized(method, screened, warm=None):
        stamps={}; t=time.perf_counter_ns()
        edges=[(a,b) for a in test for b in test if a!=b]
        chosen=edges
        if screened:
            metas=warm[0] if warm else {a:metadata(a) for a in test}
            stamps['metadata_ms']=(time.perf_counter_ns()-t)/1e6; t=time.perf_counter_ns()
            rows=warm[1] if warm else [cp.features(metas[a],metas[b]) for a,b in edges]
            X=matrix(rows); stamps['feature_ms']=(time.perf_counter_ns()-t)/1e6; t=time.perf_counter_ns()
            probs=model.predict_proba(X)[:,list(model.classes_).index(1)]
            chosen=[(a,b) for a in test for b,_ in sorted([(b,v) for (aa,b),v in zip(edges,probs) if aa==a],key=lambda x:(-x[1],x[0]))[:budget]]
            stamps['inference_rank_ms']=(time.perf_counter_ns()-t)/1e6
        t=time.perf_counter_ns()
        codes=warm[2] if warm else {i:code(i) for i in sorted({i for e in chosen for i in e})}
        stamps['source_prep_ms']=(time.perf_counter_ns()-t)/1e6; t=time.perf_counter_ns()
        scores={}
        for a,b in chosen:
            x,y=codes[a],codes[b]; scores[a,b]=cp.jaccard(x[0],y[0]) if method=='token' else cp.cosine(x[1],y[1])
        sel=[(a,*sorted([(b,v) for (aa,b),v in scores.items() if aa==a],key=lambda x:(-x[1],x[0]))[0]) for a in test]
        stamps['compare_rank_ms']=(time.perf_counter_ns()-t)/1e6
        return sel,chosen,len(chosen),stamps
    # Warm representation cache is built once; costs reported separately, not hidden.
    t=time.perf_counter_ns(); mm={i:metadata(i) for i in test}; mr=[cp.features(mm[a],mm[b]) for a in test for b in test if a!=b]; meta_setup=(time.perf_counter_ns()-t)/1e6
    t=time.perf_counter_ns(); cc={i:code(i) for i in test}; code_setup=(time.perf_counter_ns()-t)/1e6
    warm=(mm,mr,cc)
    def execute(method,screened,policy):
        if policy=='original':
            sel,ret,n,sm,cm=run(method,screened); return sel,ret,n,{'screen_original_ms':sm,'code_original_ms':cm}
        return optimized(method,screened,warm if policy=='warm' else None)
    timing=[]; results=[]; reps=30; policies=('original','per_run_cache','warm')
    for method in ('token','ast'):
        reference={}
        for screened in (False,True):
            sel,ret,n,_=execute(method,screened,'original'); reference[screened]=(sel,set(ret),n)
        for policy in policies:
            for screened in (False,True):
                sel,ret,n,_=execute(method,screened,policy); assert (sel,set(ret),n)==reference[screened],(method,policy,screened)
                if screened: assert set(ret)==expected
                tp=sum(cohort[a]['contract']==cohort[b]['contract'] for a,b,v in sel)
                results.append(dict(comparator=method,policy=policy,pipeline='screened' if screened else 'exhaustive',comparisons=n,final_tp=tp,final_f1=tp/6))
        conditions=list(itertools.product(policies,(False,True)))
        for rep in range(reps):
            # Rotate order across runs; every condition gets the same number of repetitions.
            order=conditions[rep%len(conditions):]+conditions[:rep%len(conditions)]
            for policy,screened in order:
                t=time.perf_counter_ns(); sel,ret,n,st=execute(method,screened,policy); elapsed=(time.perf_counter_ns()-t)/1e6
                timing.append(dict(comparator=method,policy=policy,pipeline='screened' if screened else 'exhaustive',repeat=rep+1,comparisons=n,total_ms=elapsed,**{k:st.get(k,'') for k in ('screen_original_ms','code_original_ms','metadata_ms','feature_ms','inference_rank_ms','source_prep_ms','compare_rank_ms')}))
    out=W/'overhead_benchmark';out.mkdir(exist_ok=True)
    for r in results:
        rows=[x for x in timing if all(x[k]==r[k] for k in ('comparator','policy','pipeline'))]; r['median_ms']=statistics.median(x['total_ms'] for x in rows)
        for k in ('screen_original_ms','code_original_ms','metadata_ms','feature_ms','inference_rank_ms','source_prep_ms','compare_rank_ms'):
            vals=[x[k] for x in rows if x[k]!=''];r['median_'+k]=statistics.median(vals) if vals else ''
        base=next(x for x in results if x['comparator']==r['comparator'] and x['policy']==r['policy'] and x['pipeline']=='exhaustive');r['speedup']=base['median_ms']/r['median_ms']
        print(r['comparator'],r['policy'],r['pipeline'],'median ms',round(r['median_ms'],3),'speedup',round(r['speedup'],3),'F1',round(r['final_f1'],3))
    # Break-even sensitivity, not a measured scale-up: extra equal cost per directed code comparison.
    scenarios=[]
    for method in ('token','ast'):
        for policy in policies:
            a,b=[r for r in results if r['comparator']==method and r['policy']==policy]; saved=a['comparisons']-b['comparisons']; extra=max(0,(b['median_ms']-a['median_ms'])/saved)
            for cost in (0,.1,.5,1,2,5,10,50):
                x=a['median_ms']+a['comparisons']*cost;y=b['median_ms']+b['comparisons']*cost
                scenarios.append(dict(comparator=method,policy=policy,assumed_extra_ms_per_comparison=cost,estimated_exhaustive_ms=x,estimated_screened_ms=y,estimated_speedup=x/y,break_even_extra_ms=extra))
            print('Break-even extra ms per directed comparison:',method,policy,round(extra,4))
    writecsv(out/'metrics.csv',results);writecsv(out/'timings.csv',timing);writecsv(out/'break_even_scenarios.csv',scenarios)
    (out/'manifest.json').write_text(json.dumps(dict(python=platform.python_version(),sklearn=sklearn.__version__,numpy=np.__version__,platform=platform.platform(),repeats=reps,train_fit_ms=train_ms,warm_metadata_setup_ms=meta_setup,warm_source_setup_ms=code_setup,train_ids=sorted(train),test_ids=test,inputs={str(p.relative_to(W)):digest(p) for p in [A/'cohort.csv',A/'pairs.csv',M/'manifest.json',M/'split.csv',M/'rankings.csv']},limitations='Original policy matches Step 12; per-run cache reads/prepares each needed repository once and batches inference; warm policy excludes reusable representation setup (reported separately), no cached source pair scores; both pipelines receive equal source-cache opportunity. Both token and AST representations prepared together. Local snapshots only; no network, localization, training feature acquisition or labeling costs. Break-even scenarios add hypothetical equal cost per directed comparison; not measured scalability or a prediction for larger corpora. Single exploratory split, no retuning.'),indent=2),encoding='utf-8')
    print('Output:',out)
if __name__=='__main__':main()
