"""Fetch pinned candidate source blobs for review only. Never import or execute them."""
import ast, hashlib, json, pathlib, subprocess, base64
ROOT=pathlib.Path(__file__).resolve().parent
WORK=ROOT/'work'
SELECTION=[('S01','asweigart/quicksort','sorting','src/poisonedquicksort/__init__.py'),('G01','TheAlgorithms/Python','gcd','maths/greatest_common_divisor.py'),('G02','keon/algorithms','gcd','algorithms/math/gcd.py'),('M02','mr-karan/Algorithm-Implementations--Python','membership','binarySearch.py')]
def fetch(repo,sha):
    return json.loads(subprocess.check_output(['gh','api',f'repos/{repo}/git/blobs/{sha}'],encoding='utf-8',timeout=90))
def main():
    inventory={r['repo']:r for r in json.loads((WORK/'inventory.json').read_text(encoding='utf-8-sig'))}
    out=WORK/'source_review'; out.mkdir(exist_ok=True)
    results=[]
    for sid,repo,contract,path in SELECTION:
        r={'segment_id':sid,'repo':repo,'contract':contract,'path':path,'status':'pending_review'}
        try:
            entry=inventory[repo]; r['commit']=entry['sha']; r['license']=entry['license']
            if entry['license'] not in ('MIT','BSD-3-Clause'): raise ValueError('license not approved for preliminary fetch')
            folder=WORK/repo.replace('/','__')
            commit=json.loads((folder/'commit.json').read_text(encoding='utf-8-sig'))
            tree=json.loads((folder/'tree.json').read_text(encoding='utf-8-sig'))
            if commit['sha']!=entry['sha'] or tree['sha']!=commit['commit']['tree']['sha']: raise ValueError('snapshot mismatch')
            node=next(x for x in tree['tree'] if x['path']==path and x['type']=='blob')
            data=fetch(repo,node['sha']); raw=base64.b64decode(data['content']); blob=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\x00'+raw).hexdigest()
            if blob!=node['sha']: raise ValueError('blob hash mismatch')
            (out/(sid+'.source.txt')).write_bytes(raw)
            r.update(blob_sha=blob,sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw))
            try:
                parsed=ast.parse(raw,filename=path)
                r['functions']=[{'name':n.name,'line':n.lineno} for n in ast.walk(parsed) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))]
                r['imports']=[ast.unparse(n) for n in ast.walk(parsed) if isinstance(n,(ast.Import,ast.ImportFrom))]
                r['status']='source_captured_pending_manual_review'
            except SyntaxError as e:
                r.update(status='source_captured_parse_error',parse_error=str(e))
        except Exception as e: r.update(status='error',error=str(e))
        results.append(r); print(sid,repo,r['status'])
    (out/'review.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
    print('Review:',out/'review.json')
if __name__=='__main__': main()
