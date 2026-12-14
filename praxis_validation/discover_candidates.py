"""Exploratory candidate discovery only; never execute or import candidate code."""
import argparse, csv, datetime as dt, json, pathlib, re, subprocess, time, urllib.parse
ROOT = pathlib.Path(__file__).resolve().parent
QUERIES = {
    'sorting': ['sorting algorithm language:Python fork:false archived:false', 'quicksort language:Python fork:false archived:false'],
    'membership': ['binary search language:Python fork:false archived:false', 'linear search language:Python fork:false archived:false'],
    'gcd': ['greatest common divisor language:Python fork:false archived:false', 'euclidean algorithm language:Python fork:false archived:false'],
}
# Preliminary policy; actual license text and lineage still require review.
LICENSES = {'MIT', 'BSD-2-Clause', 'BSD-3-Clause', 'Apache-2.0', 'ISC'}
PATTERNS = {'sorting': r'sort', 'membership': r'search|membership|bisect', 'gcd': r'gcd|greatest.?common.?divisor|euclid'}
def now(): return dt.datetime.now(dt.timezone.utc).isoformat()
def read(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def save(p, obj): p.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding='utf-8')
def gh(endpoint):
    p = subprocess.run(['gh','api',endpoint], capture_output=True, encoding='utf-8', timeout=90)
    if p.returncode: raise RuntimeError(p.stderr.strip() or f'gh returned {p.returncode}')
    return json.loads(p.stdout)
def inspect(m, contract):
    if m.get('private') or m.get('visibility') != 'public': return 'not_public'
    if m.get('fork'): return 'fork'
    if m.get('archived') or m.get('disabled'): return 'archived_or_disabled'
    if m.get('language') != 'Python': return 'primary_language_not_python'
    if (m.get('license') or {}).get('spdx_id') not in LICENSES: return 'license_hold'
    return None

def run(work, out, per_query, target, api=gh, delay=time.sleep):
    old=read(work/'inventory.json')
    seen_ids={r['identity'] for r in old if r.get('identity') is not None}
    seen_names={str(r[k]).casefold() for r in old for k in ('repo','canonical') if r.get(k)}
    out.mkdir(parents=True, exist_ok=False)
    (out/'snapshots').mkdir(); (out/'search').mkdir()
    rows=[]; searches=[]; counts={c:0 for c in QUERIES}
    save(out/'settings.json',{'started_utc':now(),'queries':QUERIES,'per_query':per_query,'target_per_contract':target,'license_allowlist':sorted(LICENSES),'selection':'GitHub best-match order; no MetaMatch scoring; preliminary discovery only'})
    def checkpoint():
        save(out/'inventory.json',rows); save(out/'search_log.json',searches)
        with (out/'review_candidates.csv').open('w', newline='', encoding='utf-8-sig') as f:
            fields=['segment_id','repo','proposed_contract','status','license','sha','identity','python_paths','suggested_paths','query','rank','reason']
            w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore'); w.writeheader(); w.writerows({**r,'suggested_paths':' | '.join(r.get('suggested_paths',[]))} for r in rows)
    for contract, queries in QUERIES.items():
        for qi, query in enumerate(queries,1):
            log={'contract':contract,'query':query,'started_utc':now()}; searches.append(log)
            try:
                response=api('search/repositories?'+urllib.parse.urlencode({'q':query,'per_page':per_query,'page':1}))
                save(out/'search'/f'{contract}_{qi}.json',response)
                log.update(total_count=response.get('total_count'),incomplete_results=response.get('incomplete_results'),returned=len(response['items']))
            except Exception as e:
                log.update(error=str(e)); checkpoint(); print('SEARCH ERROR',contract,str(e)); continue
            for rank,item in enumerate(response['items'],1):
                repo=item['full_name']; identity=item['id']; r={'repo':repo,'identity':identity,'proposed_contract':contract,'query':query,'rank':rank,'status':'pending'}; rows.append(r)
                if identity in seen_ids or repo.casefold() in seen_names:
                    r.update(status='duplicate_or_existing',reason='already encountered or in original pilot'); continue
                if counts[contract]>=target:
                    r.update(status='not_reviewed_budget',reason='preliminary target reached'); continue
                seen_ids.add(identity); seen_names.add(repo.casefold())
                try:
                    if not re.fullmatch(r'[\w.-]+/[\w.-]+',repo): raise ValueError('invalid repository name')
                    m=api('repos/'+repo); r.update(license=(m.get('license') or {}).get('spdx_id'),canonical=m['full_name'],captured_utc=now())
                    if m['id']!=identity: raise ValueError('repository identity changed')
                    folder=out/'snapshots'/str(identity); folder.mkdir(); save(folder/'metadata.json',m)
                    reason=inspect(m,contract)
                    if reason: r.update(status='hold',reason=reason); continue
                    commit=api('repos/'+repo+'/commits/'+urllib.parse.quote(m['default_branch'],safe='')); save(folder/'commit.json',commit)
                    tree=api('repos/'+repo+'/git/trees/'+commit['commit']['tree']['sha']+'?recursive=1'); save(folder/'tree.json',tree)
                    if tree['sha']!=commit['commit']['tree']['sha']: raise ValueError('tree mismatch')
                    paths=sorted(x['path'] for x in tree['tree'] if x['type']=='blob' and x['path'].lower().endswith('.py'))
                    (folder/'python_paths.txt').write_text('\n'.join(paths),encoding='utf-8')
                    suggested=[p for p in paths if re.search(PATTERNS[contract],p,re.I) and not re.search(r'(^|/)(tests?|examples?|docs?|benchmarks?)(/|_)|(^|/)test_',p,re.I)]
                    r.update(sha=commit['sha'],python_paths=len(paths),suggested_paths=suggested[:20],suggested_path_count=len(suggested),tree_truncated=tree.get('truncated'))
                    if tree.get('truncated'): r.update(status='hold',reason='incomplete tree')
                    elif not suggested: r.update(status='hold',reason='no obvious matching path; manual inspection required')
                    else:
                        counts[contract]+=1; r.update(status='source_review_pending',segment_id={'sorting':'SX','membership':'MX','gcd':'GX'}[contract]+f'{counts[contract]:02d}')
                    print(contract,repo,r['status'],flush=True)
                except Exception as e: r.update(status='acquisition_error',reason=str(e)); print('ERROR',repo,str(e),flush=True)
                finally: checkpoint(); delay(.5)
            checkpoint(); delay(2)
    checkpoint(); save(out/'summary.json',{'completed_utc':now(),'source_review_pending':counts,'total_hits_recorded':len(rows),'search_errors':sum('error' in s for s in searches),'note':'Not verified functions or labels. Path matching is only a discovery aid.'})
    print('Preliminary leads:',counts); print('Output:',out)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--per-query',type=int,default=20); p.add_argument('--target-per-contract',type=int,default=6); a=p.parse_args()
    if not 1<=a.per_query<=100 or not 1<=a.target_per_contract<=30: p.error('invalid bounds')
    work=ROOT/'work'; stamp=dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    run(work,work/'expansion'/stamp,a.per_query,a.target_per_contract)
if __name__=='__main__': main()
