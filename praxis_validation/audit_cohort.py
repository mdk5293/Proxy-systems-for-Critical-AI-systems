"""Offline cohort provenance audit and exploratory pair scoring. Never executes candidate code."""
import ast, collections, csv, hashlib, io, itertools, json, keyword, pathlib, re, tokenize
import compare_pairs as cp
import verify_functions as initial
import verify_expansion as expanded
import verify_targeted as targeted
W=pathlib.Path(__file__).resolve().parent/'work'
def digest(b): return hashlib.sha256(b).hexdigest()
def read(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def csvout(p,rows):
    with p.open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
def main():
    contracts=read(W/'contracts.json'); cohort={}; rejected=[]; pairs=[]
    for folder,config in [(W,initial.CONFIG),(W/'expansion'/expanded.RUN,expanded.CONFIG),(W/'targeted'/targeted.RUN,targeted.CONFIG)]:
        summary=read(folder/'functional_results/summary.json'); cases=read(folder/'functional_results/cases.json'); inventory=read(folder/'inventory.json')
        if summary.get('contracts_sha256',digest((W/'contracts.json').read_bytes()))!=digest((W/'contracts.json').read_bytes()): raise ValueError('contracts hash mismatch')
        if {r['segment_id'] for r in summary['results']}!=set(config): raise ValueError('summary coverage mismatch')
        reviews={r['segment_id']:r for r in read(folder/'source_review/review.json')} if folder==W else {}
        for r in summary['results']:
            sid=r['segment_id']; cfg=config[sid]; ref=reviews.get(sid,cfg)
            for k in ('sha256','commit','contract'):
                if r[k]!=cfg[k]: raise ValueError(f'{sid} {k} mismatch')
            repo=ref['repo']; inv=next(i for i in inventory if i['repo']==repo and i.get('sha')==cfg['commit'])
            identity=inv['identity']; loc=folder/(repo.replace('/','__') if folder==W else f'snapshots/{identity}')
            meta=read(loc/'metadata.json'); raw=(folder/'source_review'/cfg.get('file',sid+'.source.txt')).read_bytes()
            if digest(raw)!=cfg['sha256'] or meta['id']!=identity or meta['full_name'].lower()!=repo.lower(): raise ValueError(f'{sid} provenance mismatch')
            if read(loc/'commit.json')['sha']!=cfg['commit']: raise ValueError(f'{sid} commit mismatch')
            tree=read(loc/'tree.json'); blob=next(x['sha'] for x in tree['tree'] if x['path']==ref['path']); actual_blob=hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()
            if blob!=actual_blob: raise ValueError(f'{sid} blob mismatch')
            rows=[c for c in cases if c['segment_id']==sid]; expected=contracts[cfg['contract']]
            if sorted(c['case'] for c in rows)!=list(range(len(expected))): raise ValueError(f'{sid} incomplete cases')
            for c in rows:
                e=expected[c['case']]; ok=c['error'] is None and type(c['actual']) is type(e['expected']) and c['actual']==e['expected']
                if c['args']!=e['args'] or c['expected']!=e['expected'] or c['passed']!=ok or c['contract']!=cfg['contract']: raise ValueError(f'{sid} case mismatch')
            counts=(sum(c['passed'] for c in rows),len(rows),sum(c['error'] is not None for c in rows))
            if counts!=(r['passed'],r['total'],r['errors']): raise ValueError(f'{sid} counts mismatch')
            if counts[0]!=counts[1] or counts[2]: rejected.append({'id':sid,'repo':repo,'reason':'contract_failed','passed':counts[0],'total':counts[1]}); continue
            if meta.get('fork') or meta.get('private') or meta.get('archived') or (meta.get('license') or {}).get('spdx_id') not in {'MIT','BSD-3-Clause','BSD-2-Clause','Apache-2.0'}: raise ValueError(f'{sid} eligibility mismatch')
            if folder==W:
                lines=raw.decode().splitlines(keepends=True); start=next(i for i,l in enumerate(lines) if l.startswith('def '+cfg['function']+'(')); end=next((i for i in range(start+1,len(lines)) if re.match(r'^(def |class |if __name__|[^\s#].*?=)',lines[i])),len(lines)); module=ast.parse(''.join(lines[start:end]))
            else:
                nodes=[n for n in ast.parse(raw.decode()).body if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in cfg['functions']]
                if [n.name for n in nodes]!=cfg['functions']: raise ValueError(f'{sid} definition mismatch')
                module=ast.Module(body=nodes,type_ignores=[])
            for n in ast.walk(module):
                if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)) and ast.get_docstring(n) is not None: n.body.pop(0)
            text=ast.unparse(module); tokens=[]
            for t in tokenize.generate_tokens(io.StringIO(text).readline):
                if t.type==tokenize.NAME: tokens.append(t.string if keyword.iskeyword(t.string) else 'ID')
                elif t.type in (tokenize.NUMBER,tokenize.STRING): tokens.append('LITERAL')
                elif t.type==tokenize.OP: tokens.append(t.string)
                elif t.type in (tokenize.INDENT,tokenize.DEDENT,tokenize.NEWLINE): tokens.append(tokenize.tok_name[t.type])
            def walk(n):
                yield type(n).__name__
                for c in ast.iter_child_nodes(n): yield from walk(c)
            cohort[sid]=dict(id=sid,repo=repo,identity=identity,owner=repo.split('/')[0].lower(),commit=cfg['commit'],path=ref['path'],license=meta['license']['spdx_id'],contract=cfg['contract'],source_sha256=digest(raw),blob_sha=blob,normalized_tokens_sha256=digest(json.dumps(tokens).encode()),definition_sha256=digest(text.encode()),passed=counts[0],total=counts[1],meta=meta,tokens=set(cp.grams(tokens)),ast=collections.Counter(cp.grams(list(walk(module)))))
    if len({r['identity'] for r in cohort.values()})!=len(cohort): raise ValueError('duplicate repository identity')
    parent={k:k for k in cohort}
    def root(k):
        while parent[k]!=k:k=parent[k]
        return k
    for a,b in itertools.combinations(sorted(cohort),2):
        x,y=cohort[a],cohort[b]; t=cp.jaccard(x['tokens'],y['tokens']); s=cp.cosine(x['ast'],y['ast']); flags=[]
        for k in ['owner','source_sha256','blob_sha','normalized_tokens_sha256','definition_sha256']:
            if x[k]==y[k]:flags.append('same_'+k)
        if t>=.8:flags.append('high_token_overlap_review')
        if flags:parent[root(b)]=root(a)
        pairs.append(dict(anchor=a,candidate=b,reference_label=int(x['contract']==y['contract']),**cp.features(x['meta'],y['meta']),token_trigram_jaccard=t,ast_trigram_cosine=s,lineage_flags=';'.join(flags)))
    manifest=[{k:v for k,v in r.items() if k not in ('meta','tokens','ast')}|{'provisional_group':root(sid)} for sid,r in sorted(cohort.items())]
    out=W/'cohort_audit';out.mkdir(exist_ok=True)
    for name,rows in [('cohort',manifest),('pairs',pairs),('excluded',rejected)]:
        (out/(name+'.json')).write_text(json.dumps(rows,indent=2),encoding='utf-8');csvout(out/(name+'.csv'),rows)
    flagged=[p for p in pairs if p['lineage_flags']]; print('Verified cohort:',len(cohort),collections.Counter(x['contract'] for x in cohort.values())); print('Pairs:',len(pairs),'positive:',sum(p['reference_label'] for p in pairs));print('Provisional groups:',len(set(root(k) for k in cohort)))
    for p in flagged:print(p['anchor'],p['candidate'],p['lineage_flags'],round(p['token_trigram_jaccard'],4))
    print('Static checks only; common ancestry and prior-study overlap not ruled out. No ML or thresholds. Output:',out)
if __name__=='__main__':main()
