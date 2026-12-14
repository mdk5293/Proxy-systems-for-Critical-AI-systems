"""Targeted pilot discovery and static source capture. Never executes candidate code."""
import argparse, ast, base64, datetime as dt, hashlib, pathlib, re, urllib.parse
from discover_candidates import gh, read, save, inspect, now
import time
ROOT=pathlib.Path(__file__).resolve().parent
QUERIES={
'membership':['binary-search in:name language:Python fork:false archived:false size:1..500','linear-search in:name language:Python fork:false archived:false size:1..500','binarysearch in:name language:Python fork:false archived:false size:1..500'],
'sorting':['merge-sort in:name language:Python fork:false archived:false size:1..500','quicksort in:name language:Python fork:false archived:false size:1..500']}
PATTERNS={'membership':r'(binary|linear|sequential)[_ -]*search|bisect|membership','sorting':r'(merge|quick|insertion|heap|bubble)[_ -]*sort'}

def run(work,out,per_query,api=gh,delay=time.sleep):
    seen=set(); names=set()
    for p in [work/'inventory.json',*work.glob('expansion/*/inventory.json'),*work.glob('targeted/*/inventory.json')]:
        if p.exists():
            for r in read(p):
                # Exclude previously inspected repositories, not merely unreviewed search hits.
                if r.get('sha') or r.get('status')=='metadata_captured_pending_review':
                    seen.add(r.get('identity')); names.add(r['repo'].casefold())
    out.mkdir(parents=True,exist_ok=False)
    for d in ('search','snapshots','source_review'): (out/d).mkdir()
    rows=[]; logs=[]; counts={'membership':0,'sorting':0}; targets={'membership':8,'sorting':4}
    save(out/'settings.json',dict(queries=QUERIES,targets=targets,per_query=per_query,started=now(),note='Exploratory targeted discovery; no MetaMatch scores or functional labels.'))
    def checkpoint():
        save(out/'inventory.json',rows); save(out/'search_log.json',logs)
        save(out/'summary.json',dict(source_captured=counts,search_errors=sum('error' in x for x in logs),total_hits=len(rows)))
    for contract,queries in QUERIES.items():
        for qi,q in enumerate(queries):
            log=dict(contract=contract,query=q); logs.append(log)
            try:
                response=api('search/repositories?'+urllib.parse.urlencode(dict(q=q,per_page=per_query,page=1)))
                save(out/'search'/f'{contract}_{qi}.json',response)
                log.update(returned=len(response['items']),total_count=response.get('total_count'),incomplete_results=response.get('incomplete_results'))
            except Exception as e:
                log['error']=str(e); checkpoint(); continue
            for rank,item in enumerate(response['items'],1):
                repo=item['full_name']; ident=item['id']; r=dict(repo=repo,identity=ident,proposed_contract=contract,query=q,rank=rank); rows.append(r)
                if ident in seen or repo.casefold() in names: r['status']='duplicate_or_existing'; continue
                if counts[contract]>=targets[contract]: r['status']='not_reviewed_budget'; continue
                seen.add(ident); names.add(repo.casefold())
                try:
                    if not re.fullmatch(r'[\w.-]+/[\w.-]+',repo): raise ValueError('Invalid repo name')
                    m=api('repos/'+repo); r.update(license=(m.get('license') or {}).get('spdx_id'),captured_utc=now())
                    if m['id']!=ident: raise ValueError('Identity mismatch')
                    snap=out/'snapshots'/str(ident); snap.mkdir(); save(snap/'metadata.json',m)
                    reason=inspect(m,contract)
                    if reason: r.update(status='hold',reason=reason); continue
                    c=api('repos/'+repo+'/commits/'+urllib.parse.quote(m['default_branch'],safe='')); save(snap/'commit.json',c)
                    t=api('repos/'+repo+'/git/trees/'+c['commit']['tree']['sha']+'?recursive=1'); save(snap/'tree.json',t)
                    if t.get('truncated') or t['sha']!=c['commit']['tree']['sha']: raise ValueError('Incomplete or mismatched tree')
                    r['sha']=c['sha']
                    nodes=[n for n in t['tree'] if n['type']=='blob' and n.get('mode') in ('100644','100755') and n['path'].lower().endswith('.py') and 0<n.get('size',0)<=30000 and not re.search(r'(^|/)(tests?|docs?|examples?|venv|\.venv)(/|_)|(^|/)test_',n['path'],re.I)]
                    nodes.sort(key=lambda n:(not bool(re.search(PATTERNS[contract],n['path'],re.I)),n['path'].count('/'),n['size'],n['path']))
                    r['python_paths']=[n['path'] for n in nodes]
                    files=[]
                    for n in nodes[:3]:
                        b=api(f'repos/{repo}/git/blobs/{n["sha"]}'); raw=base64.b64decode(b['content']); digest=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
                        if digest!=n['sha']: raise ValueError('Blob mismatch')
                        record=dict(path=n['path'],blob_sha=digest,sha256=hashlib.sha256(raw).hexdigest())
                        try:
                            tree=ast.parse(raw); funcs=[dict(name=f.name,line=f.lineno,end_line=f.end_lineno,signature=ast.unparse(f.args)) for f in tree.body if isinstance(f,ast.FunctionDef)]
                            record['functions']=funcs; record['imports']=[ast.unparse(x) for x in ast.walk(tree) if isinstance(x,(ast.Import,ast.ImportFrom))]
                            if not funcs: continue
                        except SyntaxError as e: record['parse_error']=str(e); continue
                        filename=f'{ident}_{len(files)+1}.source.txt'; (out/'source_review'/filename).write_bytes(raw); record['file']=filename; files.append(record)
                    r['files']=files
                    if files: counts[contract]+=1; r['status']='source_review_pending'
                    else: r.update(status='hold',reason='No parseable top-level function in first three paths')
                except Exception as e: r.update(status='acquisition_error',reason=str(e))
                finally:
                    print(contract,repo,r.get('status'),flush=True); checkpoint(); delay(.5)
            checkpoint(); delay(2)
    checkpoint(); print('Source review leads:',counts); print('Output:',out)

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--per-query',type=int,default=30); a=p.parse_args()
    if not 1<=a.per_query<=100: p.error('per-query must be 1..100')
    work=ROOT/'work'; stamp=dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'); run(work,work/'targeted'/stamp,a.per_query)
if __name__=='__main__': main()
