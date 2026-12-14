"""Fetch reviewed candidate paths from the frozen expansion run; never execute code."""
import ast, base64, hashlib, json, pathlib, subprocess, argparse
ROOT=pathlib.Path(__file__).resolve().parent/'work'/'expansion'
RUN='20261214T212649314462Z'
SELECTION={
'SX01':('LucasPilla/Sorting-Algorithms-Visualizer','src/algorithms/mergeSort.py'),
'SX02':('ZQPei/Sorting_Visualization','src/mergesort.py'),
'SX03':('cortesi/sortvis','libsortvis/algos/mergesort.py'),
'SX04':('zamhown/sorting-visualizer','sorting/mergesort.py'),
'SX05':('gwtw/py-sorting','sort/merge_sort.py'),
'SX06':('SSQ/Coursera-Stanford-Divide-and-Conquer-Sorting-and-Searching-and-Randomized-Algorithms','Programming Assignment 3/QuickSort.py'),
'MX02':('rogercoding/Linear-Search','linearsearch.py'),
'MX04':('SamarpanCoder2002/Searching-Algo-Visualizer','Searching_Algo_Visualizer.py'),
'GX01':('NitroBrain/gcd-calculator','src/gcd_calculator/gcd.py'),
'GX02':('lapets/egcd','src/egcd/egcd.py'),
'GX04':('jorgegomzar/EuclideanAlgorithm','script.py')}
HOLDS={'MX01':'tree construction; membership unverified','MX03':'beam search; membership unverified','MX05':'quantum circuit search; membership unverified','GX03':'Euclidean distance; GCD unverified'}
def read(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('--run',default=RUN); args=ap.parse_args()
    folder=ROOT/args.run; inventory={r['repo']:r for r in read(folder/'inventory.json') if r.get('sha')}; out=folder/'source_review'; out.mkdir(exist_ok=True)
    results=[]
    for sid,(repo,path) in SELECTION.items():
        r=dict(segment_id=sid,repo=repo,path=path)
        try:
            e=inventory[repo]; r.update(commit=e['sha'],contract=e['proposed_contract'],license=e['license'],identity=e['identity'])
            if e['license'] not in ('MIT','Apache-2.0','BSD-2-Clause','BSD-3-Clause','ISC'): raise ValueError('license hold')
            snap=folder/'snapshots'/str(e['identity']); m=read(snap/'metadata.json'); c=read(snap/'commit.json'); t=read(snap/'tree.json')
            if m['id']!=e['identity'] or c['sha']!=e['sha'] or t['sha']!=c['commit']['tree']['sha'] or t.get('truncated'): raise ValueError('snapshot mismatch or truncated tree')
            node=next(n for n in t['tree'] if n['path']==path and n['type']=='blob' and n.get('mode')=='100644' or n['path']==path and n['type']=='blob' and n.get('mode')=='100755')
            if node.get('size',0)>1000000: raise ValueError('file too large for review')
            data=json.loads(subprocess.check_output(['gh','api',f'repos/{repo}/git/blobs/{node["sha"]}'],encoding='utf-8',timeout=90)); raw=base64.b64decode(data['content']); blob=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
            if blob!=node['sha']: raise ValueError('blob hash mismatch')
            (out/f'{sid}.source.txt').write_bytes(raw); r.update(blob_sha=blob,sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw))
            try:
                tree=ast.parse(raw,filename=path); r.update(functions=[dict(name=n.name,line=n.lineno,end_line=n.end_lineno,signature=ast.unparse(n.args)) for n in ast.walk(tree) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))],imports=[ast.unparse(n) for n in ast.walk(tree) if isinstance(n,(ast.Import,ast.ImportFrom))],status='source_captured_pending_manual_review')
            except SyntaxError as exc: r.update(status='source_captured_parse_error',parse_error=str(exc))
        except Exception as exc: r.update(status='error',error=str(exc))
        results.append(r); print(sid,repo,r['status'])
    (out/'review.json').write_text(json.dumps(results,indent=2),encoding='utf-8'); (out/'holds.json').write_text(json.dumps(HOLDS,indent=2),encoding='utf-8'); print('Review:',out)
if __name__=='__main__': main()
