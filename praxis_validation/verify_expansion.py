"""Reviewed pilot functions only. Run in an isolated disposable environment.
No network, credentials or unrelated repository code required. Not a security sandbox.
"""
import ast, copy, hashlib, json, pathlib, sys, typing
ROOT=pathlib.Path(__file__).resolve().parent
RUN='20261214T212649314462Z'
CONFIG = {'SX01': {'sha256': '5acab01c930a877b76874406fdda47ee039e4708acc40c87777a0eaff06e4890', 'commit': '23a7390bc54c49b376edc899373d7409eab748b4', 'contract': 'sorting', 'repo': 'LucasPilla/Sorting-Algorithms-Visualizer', 'path': 'src/algorithms/mergeSort.py', 'license': 'MIT', 'functions': ['mergeSort', 'merge']}, 'SX03': {'sha256': '42961328170189457c8c94f6a39c27d2a6fa4b4b433c87574ec6b3e07f408213', 'commit': '9d87456507c746f2fecdfff02707ee04085bb531', 'contract': 'sorting', 'repo': 'cortesi/sortvis', 'path': 'libsortvis/algos/mergesort.py', 'license': 'MIT', 'functions': ['mergesort']}, 'MX02': {'sha256': 'b10775041ab8fd11cd6020020f87ad8dd6e87ec95d648330d7dc2a2baf546ca8', 'commit': 'e6e83a82577775cd6cf271e8a4f554befe64c455', 'contract': 'membership', 'repo': 'rogercoding/Linear-Search', 'path': 'linearsearch.py', 'license': 'MIT', 'functions': ['linear_search']}, 'GX01': {'sha256': '4cfac8c5462666a761cae116c881aae021460fb435380379eec15ef9bd829e4c', 'commit': '892bcc0189c97f77c231faae8b6401d76864f1b9', 'contract': 'gcd', 'repo': 'NitroBrain/gcd-calculator', 'path': 'src/gcd_calculator/gcd.py', 'license': 'MIT', 'functions': ['gcd']}, 'GX02': {'sha256': '7a198776be1fe11392b68e07955e0c9f5816c1677e5b415da9072a0e1be39275', 'commit': '05855f73934727eb7707185cc75ef380738e768a', 'contract': 'gcd', 'repo': 'lapets/egcd', 'path': 'src/egcd/egcd.py', 'license': 'MIT', 'functions': ['egcd']}}
class LoggingList(list):
    def log(self):
        pass  # suppress visualization only; no changes to list contents

def run():
    work=ROOT/'work'; folder=work/'expansion'/RUN
    raw_contracts=(work/'contracts.json').read_bytes()
    contracts=json.loads(raw_contracts); results=[]; summary=[]
    for sid,cfg in CONFIG.items():
        raw=(folder/'source_review'/f'{sid}.source.txt').read_bytes()
        if hashlib.sha256(raw).hexdigest()!=cfg['sha256']:
            raise ValueError(f'{sid}: source hash mismatch; review required')
        tree=ast.parse(raw.decode('utf-8'))
        nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in cfg['functions']]
        if [n.name for n in nodes]!=cfg['functions']:
            raise ValueError(f'{sid}: unexpected functions')
        ns={'Tuple':typing.Tuple}
        exec(compile(ast.Module(body=nodes,type_ignores=[]),sid,'exec'),ns)
        fn=ns[cfg['functions'][0]]; passed=errors=0
        for i,case in enumerate(contracts[cfg['contract']]):
            args=copy.deepcopy(case['args']); expected=case['expected']; actual=None; error=None
            try:
                if sid=='SX01':
                    for _ in fn(args[0],0,len(args[0])-1): pass
                    actual=args[0]
                elif sid=='SX03':
                    data=LoggingList(args[0]); fn(data); actual=list(data)
                elif sid=='MX02':
                    index=fn(*args)
                    if type(index) is not int: raise ValueError('Noninteger index')
                    if index==-1: actual=False
                    elif 0<=index<len(args[0]) and args[0][index]==args[1]: actual=True
                    else: raise ValueError('Invalid returned index')
                elif sid=='GX02':
                    value=fn(*args); actual=value[0]
                else: actual=fn(*args)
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
