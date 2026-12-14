"""Exploratory native GitHub repository search audit. No source execution."""
import csv, datetime as dt, hashlib, json, pathlib, re, subprocess, time, urllib.parse
W=pathlib.Path(__file__).resolve().parent/'work'
def readcsv(p):
    with p.open(encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))
def save(p,obj): p.write_text(json.dumps(obj,indent=2),encoding='utf-8')
def write(p,rows,fields):
    with p.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def now(): return dt.datetime.now(dt.timezone.utc).isoformat()
def query(repo):
    name=repo.split('/',1)[1]
    name=re.sub(r'([a-z0-9])([A-Z])',r'\1 \2',name)
    terms=re.findall(r'[A-Za-z0-9]+',name)
    terms=[t.lower() for t in terms if t.lower() not in {'python','py'}]
    return ' '.join(terms or ['python'])+' in:name,description language:Python is:public fork:false archived:false'
def api(q):
    endpoint='search/repositories?'+urllib.parse.urlencode({'q':q,'per_page':100,'page':1})
    p=subprocess.run(['gh','api',endpoint],capture_output=True,encoding='utf-8',timeout=90)
    if p.returncode: raise RuntimeError(p.stderr.strip() or f'gh exit {p.returncode}')
    return json.loads(p.stdout)
def run(work=W, fetch=api, delay=time.sleep):
    c=work/'cohort_audit/cohort.csv'; s=work/'ml_pilot/split.csv'; m=work/'ml_pilot/manifest.json'
    manifest=json.loads(m.read_text(encoding='utf-8-sig'))
    for name,h in manifest['inputs'].items():
        if sha(work/'cohort_audit'/name)!=h: raise ValueError('ML input hash mismatch: '+name)
    cohort={r['id']:r for r in readcsv(c)}; split=readcsv(s)
    test={r['id']:cohort[r['id']] for r in split if r['partition']=='test'}
    if len(test)!=6 or manifest['budget']!=2: raise ValueError('Unexpected pilot split/budget')
    if len({r['identity'] for r in test.values()})!=6: raise ValueError('Duplicate repository IDs')
    out=work/'github_baseline'/dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ');out.mkdir(parents=True)
    plan=[{'anchor':a,'repo':r['repo'],'query':query(r['repo'])} for a,r in sorted(test.items())]
    save(out/'manifest.json',{'started_utc':now(),'queries':plan,'page_size':100,'page':1,'ranking':'GitHub default best match; anchor-name tokens only; no functional labels used in query','budget':2,'inputs':{str(p.relative_to(work)):sha(p) for p in (c,s,m)},'limitations':'Live search, not frozen metadata. Restricted ranking filters returned results to the fixed test cohort; missing hits are not filled. Unknown global hits are not negatives. Different search budget from exhaustive cohort methods.'})
    logs=[]; rows=[]; globalrows=[]
    for p in plan:
        a=p['anchor']; start=now(); t=time.perf_counter()
        try:
            resp=fetch(p['query']); elapsed=time.perf_counter()-t
            save(out/(a+'.json'),resp)
            items=resp['items']; incomplete=bool(resp.get('incomplete_results'))
            ranks={}; external=[]; seen=set()
            for rank,item in enumerate(items,1):
                identity=str(item['id'])
                if identity in seen: continue
                seen.add(identity)
                if identity==test[a]['identity']: continue
                ranks[identity]=rank; external.append((rank,item))
            candidates=sorted([(ranks[r['identity']],b) for b,r in test.items() if b!=a and r['identity'] in ranks])
            chosen={b for _,b in candidates[:2]}
            for b,r in sorted(test.items()):
                if b==a: continue
                rows.append(dict(anchor=a,candidate=b,global_rank=ranks.get(r['identity'],''),retained=int(b in chosen),label=int(r['contract']==test[a]['contract']),complete=int(not incomplete)))
            for rank,item in external[:2]:
                match=next((b for b,r in test.items() if r['identity']==str(item['id'])),None)
                globalrows.append(dict(anchor=a,global_rank=rank,repo=item['full_name'],cohort_id=match or '',label=int(test[match]['contract']==test[a]['contract']) if match else 'unknown'))
            logs.append(dict(**p,status='incomplete' if incomplete else 'ok',started=start,elapsed_seconds=elapsed,returned=len(items),total_count=resp.get('total_count'),cohort_hits=len(candidates),retained=len(chosen)))
            print(a,'hits',len(candidates),'retained',len(chosen),'incomplete',incomplete)
        except Exception as e:
            logs.append(dict(**p,status='error',started=start,error=str(e)));print(a,'ERROR',e)
        save(out/'search_log.json',logs);delay(2.2)
    write(out/'cohort_rankings.csv',rows,['anchor','candidate','global_rank','retained','label','complete'])
    write(out/'global_top2.csv',globalrows,['anchor','global_rank','repo','cohort_id','label'])
    complete=[r for r in rows if r['complete']]; valid={r['anchor'] for r in complete}; tp=sum(r['label']*r['retained'] for r in complete); fp=sum((1-r['label'])*r['retained'] for r in complete); fn=sum(r['label']*(1-r['retained']) for r in complete); tn=sum((1-r['label'])*(1-r['retained']) for r in complete)
    def div(a,b): return a/b if b else None
    summary=dict(complete_anchors=len(valid),expected_anchors=6,matched_budget_all_anchors=len(valid)==6 and all(l['retained']==2 for l in logs if l['status']=='ok'),tp=tp,fp=fp,fn=fn,tn=tn,precision=div(tp,tp+fp),recall=div(tp,tp+fn),f1=div(2*tp,2*tp+fp+fn),specificity=div(tn,tn+fp),candidate_reduction=div(tn+fn,len(complete)),cohort_relevant_found=sum(r['label'] for r in complete if r['global_rank']!=''),cohort_relevant_total=tp+fn,global_top2_unknown=sum(r['label']=='unknown' for r in globalrows),note='Metrics for completed queries only; a missing hit is not evidence of dissimilarity. Unequal shortlist sizes prevent direct matched-budget comparison. Global unknowns not scored.')
    save(out/'summary.json',summary);print(json.dumps(summary,indent=2));print('Output:',out);return out
if __name__=='__main__': run()
