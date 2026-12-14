"""Capture public repository metadata and tree inventory; never execute candidate code."""
import csv, json, subprocess, datetime, pathlib, re, hashlib
ROOT=pathlib.Path(__file__).resolve().parent
OUT=ROOT/'work'; OUT.mkdir(exist_ok=True)
def gh(endpoint):
    return json.loads(subprocess.check_output(['gh','api',endpoint],text=True,encoding='utf-8',timeout=90))
def save(path,obj):
    path.write_text(json.dumps(obj,indent=2,ensure_ascii=False),encoding='utf-8')
rows=[]
for row in csv.DictReader((ROOT/'candidates.csv').open(encoding='utf-8')):
    repo=row['repo']; result=dict(row)
    try:
        if not re.fullmatch(r'[\w.-]+/[\w.-]+',repo): raise ValueError('invalid repo name')
        d=OUT/repo.replace('/','__'); d.mkdir(exist_ok=True)
        m=gh('repos/'+repo); save(d/'metadata.json',m)
        if m.get('private'): raise ValueError('not public')
        commit=gh('repos/'+repo+'/commits/'+m['default_branch']); sha=commit['sha']; save(d/'commit.json',commit)
        tree=gh('repos/'+repo+'/git/trees/'+commit['commit']['tree']['sha']+'?recursive=1'); save(d/'tree.json',tree)
        paths=[x['path'] for x in tree['tree'] if x['type']=='blob' and x['path'].endswith('.py')]
        (d/'python_paths.txt').write_text('\n'.join(paths),encoding='utf-8')
        result.update(identity=m['id'],canonical=m['full_name'],sha=sha,license=(m.get('license') or {}).get('spdx_id'),fork=m.get('fork'),archived=m.get('archived'),stars=m.get('stargazers_count'),python_paths=len(paths),tree_truncated=tree.get('truncated'),captured_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),status='metadata_captured_pending_review')
    except Exception as e: result.update(status='acquisition_error',error=str(e))
    rows.append(result); print(repo,result['status'])
save(OUT/'inventory.json',rows)
print('Inventory:',OUT/'inventory.json')
