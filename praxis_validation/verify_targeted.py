"""Run reviewed functions only in an isolated disposable environment. Not a security sandbox."""
import ast, copy, enum, hashlib, json, pathlib, sys, typing
ROOT=pathlib.Path(__file__).resolve().parent
RUN='20261214T214934326176Z'
CONFIG = {'MT01': {'repo': 'rogercoding/Binary-Search', 'identity': 906314319, 'commit': '3984fec4b4bc4d565336e774d194f215b4bb4fcb', 'license': 'MIT', 'contract': 'membership', 'path': 'Binarysearch.py', 'sha256': 'dd8be63faa2b4aeac5e2291a7fbcbcad12f10b80155212488930e43130398d80', 'file': '906314319_1.source.txt', 'functions': ['binary_search'], 'adapter': 'index'}, 'MT02': {'repo': 'anshumansinha3301/Alt-Binary-Search-Python', 'identity': 767459402, 'commit': '843f24056a8ed3158dab1e8084ffa4cf669a076b', 'license': 'Apache-2.0', 'contract': 'membership', 'path': 'Alt_Binary_Search.py', 'sha256': '472686d8010173473f7177372c8029b138b735a5cd3901ba8f2362363b389530', 'file': '767459402_1.source.txt', 'functions': ['bsearch_alt'], 'adapter': 'reverse'}, 'MT03': {'repo': 'LemonPi/python_binary_search', 'identity': 144064552, 'commit': '1acc564185efa9c3557aea5a31988d563bada101', 'license': 'MIT', 'contract': 'membership', 'path': 'binary_search/__init__.py', 'sha256': 'a7f2bf9e73f4345d740312a1fa071425b5241a1809d5277052cf7da7fdf492d3', 'file': '144064552_1.source.txt', 'functions': ['_identity', 'SearchStop', 'search'], 'adapter': 'lower'}, 'MT04': {'repo': 'gitPygun/BinarySearch', 'identity': 419393449, 'commit': '598fc1d9754a7f43ad843a1d4cc7f81cd5e64b75', 'license': 'MIT', 'contract': 'membership', 'path': 'binarySearch.py', 'sha256': '856d86aa1ebb7b0c2e4df6419396b34b5ed8b2cd8f40b438acd7eedf70c000d1', 'file': '419393449_1.source.txt', 'functions': ['binarySearch'], 'adapter': 'recursive'}, 'ST01': {'repo': 'YifeiLong/Merge-Sort', 'identity': 724135018, 'commit': '1df7881759a78868625be303f1bfba98651dd1ee', 'license': 'MIT', 'contract': 'sorting', 'path': 'src/merge_sort.py', 'sha256': '637bdf6121aa554b16ec09f2a83921cfecff7cecd9d55778a7bd4cce30fd6aea', 'file': '724135018_1.source.txt', 'functions': ['merge', 'merge_sort'], 'adapter': 'sort'}}
def run():
    work=ROOT/'work'; folder=work/'targeted'/RUN
    raw_contracts=(work/'contracts.json').read_bytes(); contracts=json.loads(raw_contracts)
    results=[]; summary=[]
    for sid,cfg in CONFIG.items():
        raw=(folder/'source_review'/cfg['file']).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=cfg['sha256']: raise ValueError(f'{sid}: source hash mismatch')
        tree=ast.parse(raw.decode('utf-8'))
        nodes=[n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in cfg['functions']]
        if [n.name for n in nodes]!=cfg['functions']: raise ValueError(f'{sid}: unexpected definitions')
        ns={'enum':enum,'t':typing}
        exec(compile(ast.Module(body=nodes,type_ignores=[]),sid,'exec'),ns)
        fn=ns[cfg['functions'][-1]]; passed=errors=0
        for i,case in enumerate(contracts[cfg['contract']]):
            args=copy.deepcopy(case['args']); expected=case['expected']; actual=None; error=None
            try:
                mode=cfg['adapter']
                if mode=='sort': actual=fn(*args)
                else:
                    arr,target=args
                    if mode=='reverse': index=fn(target,arr)
                    elif mode=='recursive': index=fn(arr,0,len(arr)-1,target)
                    else: index=fn(arr,target)
                    if type(index) is not int: raise ValueError('Noninteger index')
                    if mode=='lower':
                        if not 0<=index<=len(arr): raise ValueError('Invalid lower bound')
                        actual=index<len(arr) and arr[index]==target
                    elif index==-1: actual=False
                    elif 0<=index<len(arr) and arr[index]==target: actual=True
                    else: raise ValueError('Invalid returned index')
                ok=type(actual) is type(expected) and actual==expected
            except Exception as e:
                error=f'{type(e).__name__}: {e}'; ok=False; errors+=1
            passed+=int(ok)
            results.append(dict(segment_id=sid,contract=cfg['contract'],case=i,args=case['args'],expected=expected,actual=actual,passed=ok,error=error))
        total=len(contracts[cfg['contract']]); summary.append(dict(segment_id=sid,**cfg,passed=passed,total=total,errors=errors,status='contract_pass' if passed==total else 'contract_failed'))
        print(sid,passed,'/',total,'passed;',errors,'errors')
    out=folder/'functional_results'; out.mkdir(exist_ok=True)
    (out/'cases.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
    (out/'summary.json').write_text(json.dumps(dict(python=sys.version,contracts_sha256=hashlib.sha256(raw_contracts).hexdigest(),results=summary),indent=2),encoding='utf-8')
if __name__=='__main__': run()
