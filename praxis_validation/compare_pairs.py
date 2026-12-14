"""Exploratory controlled-corpus comparison; no external code execution or API calls."""
import ast, collections, csv, datetime, hashlib, io, itertools, json, keyword, math, pathlib, re, tokenize
from verify_functions import CONFIG
ROOT=pathlib.Path(__file__).resolve().parent
WORK=ROOT/'work'
STOP=set('the and for with from into using based tool repo repository project system software application framework library package code python javascript typescript java rust csharp cpp go php ruby an a to of in on at by or is are this that it be'.split())
RULES={
'ui':'streamlit gradio dash panel data-visualization ui-components data-app data-apps data-analysis',
'llm':'llm gpt transformer instruction rag prompt chatbot language-model',
'deep-learning':'deep-learning neural cnn rnn torch tensorflow keras',
'computer-vision':'computer-vision image vision detection segmentation ocr opencv',
'nlp':'nlp natural-language tokenization embedding summarization translation spacy',
'mlops':'mlops pipeline orchestration serving deployment tracking experiment',
'editor':'editor ide code-editor text-editor syntax-highlighting lsp language-server',
'data-science':'data-science notebook analysis feature-engineering pandas sklearn',
'reinforcement':'reinforcement rl policy agent gym',
'recommender':'recommender recommendation-system collaborative-filtering ranking-system'}
WEIGHTS={'topic_jaccard':900,'lexical_jaccard':650,'language_match':250,'star_similarity':175,'recency_similarity':125,'subdomain_match':225}
def read(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def jaccard(a,b):
    a,b=set(a),set(b); return len(a&b)/len(a|b) if a|b else 0.0
def words(s): return {v for v in re.sub(r'[^a-z0-9\-+ ]',' ',(s or '').lower()).split() if len(v)>=3 and v not in STOP}
def lexical(m): return words(re.sub('[-_]',' ',m['name']))|words(m.get('description'))
def subdomain(m):
    text=' '.join([*(m.get('topics') or []),m.get('description') or '',m.get('language') or '']).lower()
    return next((k for k,v in RULES.items() if any(w in text for w in v.split())), '')
def features(a,b):
    ta,tb=({v.lower() for v in (m.get('topics') or []) if v.strip()} for m in (a,b))
    sa,sb=(m['stargazers_count'] for m in (a,b)); days=abs((datetime.datetime.fromisoformat(a['updated_at'].replace('Z','+00:00'))-datetime.datetime.fromisoformat(b['updated_at'].replace('Z','+00:00'))).total_seconds())/86400
    x,y=subdomain(a),subdomain(b)
    f=dict(topic_jaccard=jaccard(ta,tb),lexical_jaccard=jaccard(lexical(a),lexical(b)),language_match=float(bool(a.get('language') and b.get('language') and a['language'].lower()==b['language'].lower())),star_similarity=max(0,1-abs(math.log10(sa+1)-math.log10(sb+1))/2) if sa>0 and sb>0 else 0.0,recency_similarity=next((v for limit,v in [(30,1),(90,.8),(180,.6),(365,.4)] if days<=limit),.2),subdomain_match=float(bool(x and x==y)))
    f['metadata_base_score']=sum(f[k]*v for k,v in WEIGHTS.items()); f['anchor_subdomain']=x; f['candidate_subdomain']=y; f['both_topics_empty']=not ta and not tb
    return f

def grams(seq,n=3): return list(zip(*(seq[i:] for i in range(n))))
def extract(sid):
    cfg=CONFIG[sid]; raw=(WORK/'source_review'/f'{sid}.source.txt').read_bytes()
    if hashlib.sha256(raw).hexdigest()!=cfg['sha256']: raise ValueError(f'{sid}: hash mismatch')
    lines=raw.decode('utf-8').splitlines(keepends=True)
    start=next(i for i,line in enumerate(lines) if line.startswith('def '+cfg['function']+'('))
    end=next((i for i in range(start+1,len(lines)) if re.match(r'^(def |class |if __name__|[^\s#].*?=)',lines[i])),len(lines))
    tree=ast.parse(''.join(lines[start:end]))
    if len(tree.body)!=1 or not isinstance(tree.body[0],ast.FunctionDef) or tree.body[0].name!=cfg['function']: raise ValueError('unexpected extraction')
    for node in ast.walk(tree):
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)) and ast.get_docstring(node) is not None: node.body.pop(0)
    tokens=[]
    for t in tokenize.generate_tokens(io.StringIO(ast.unparse(tree)).readline):
        if t.type==tokenize.NAME: tokens.append(t.string if keyword.iskeyword(t.string) else 'ID')
        elif t.type in (tokenize.NUMBER,tokenize.STRING): tokens.append('LITERAL')
        elif t.type==tokenize.OP: tokens.append(t.string)
        elif t.type in (tokenize.INDENT,tokenize.DEDENT,tokenize.NEWLINE): tokens.append(tokenize.tok_name[t.type])
    def walk(n):
        yield type(n).__name__
        for c in ast.iter_child_nodes(n): yield from walk(c)
    return set(grams(tokens)),collections.Counter(grams(list(walk(tree))))
def cosine(a,b):
    d=math.sqrt(sum(v*v for v in a.values())*sum(v*v for v in b.values())); return sum(v*b[k] for k,v in a.items())/d if d else 0.0

def main():
    reviews={r['segment_id']:r for r in read(WORK/'source_review'/'review.json')}; inventory={r['repo']:r for r in read(WORK/'inventory.json')}
    summary=read(WORK/'functional_results'/'summary.json')['results']; cases=read(WORK/'functional_results'/'cases.json'); contracts=read(WORK/'contracts.json')
    eligible={}; meta={}; code={}
    for r in summary:
        sid=r['segment_id']; cfg=CONFIG[sid]; review=reviews[sid]; inv=inventory[review['repo']]
        if any(r[k]!=cfg[k] for k in ('commit','sha256','function','contract')) or review['sha256']!=cfg['sha256'] or inv['sha']!=cfg['commit']: raise ValueError(f'{sid}: provenance mismatch')
        rows=[c for c in cases if c['segment_id']==sid]; expected=contracts[r['contract']]
        if len(rows)!=len(expected) or sorted(c['case'] for c in rows)!=list(range(len(expected))): raise ValueError(f'{sid}: incomplete cases')
        for c in rows:
            e=expected[c['case']]; ok=c['error'] is None and type(c['actual']) is type(e['expected']) and c['actual']==e['expected']
            if c['args']!=e['args'] or c['expected']!=e['expected'] or c['passed']!=ok: raise ValueError(f'{sid}: case mismatch')
        if (sum(c['passed'] for c in rows),len(rows),sum(c['error'] is not None for c in rows))!=(r['passed'],r['total'],r['errors']): raise ValueError(f'{sid}: summary mismatch')
        if r['status']!='contract_pass' or r['passed']!=r['total'] or r['errors']: continue
        eligible[sid]=r; meta[sid]=read(WORK/review['repo'].replace('/','__')/'metadata.json'); code[sid]=extract(sid)
    pairs=[]
    for a,b in itertools.combinations(sorted(eligible),2):
        pairs.append(dict(anchor=a,candidate=b,reference_label=int(eligible[a]['contract']==eligible[b]['contract']),**features(meta[a],meta[b]),token_trigram_jaccard=jaccard(code[a][0],code[b][0]),ast_trigram_cosine=cosine(code[a][1],code[b][1])))
    out=WORK/'similarity_results'; out.mkdir(exist_ok=True)
    (out/'pairs.json').write_text(json.dumps(pairs,indent=2),encoding='utf-8')
    if pairs:
        with (out/'pairs.csv').open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=list(pairs[0]));w.writeheader();w.writerows(pairs)
    for p in pairs: print(p['anchor'],p['candidate'], 'label=',p['reference_label'],'metadata=',round(p['metadata_base_score'],2),'token=',round(p['token_trigram_jaccard'],4),'AST=',round(p['ast_trigram_cosine'],4))
    print('Exploratory only: controlled-corpus base score; no live retrieval, penalties, caps, thresholds or ML.')
if __name__=='__main__': main()
