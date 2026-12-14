"""Execute only the manually reviewed, hash-pinned function definitions.
Run in a disposable isolated environment, not as a general-purpose code sandbox.
"""
import ast, copy, hashlib, json, pathlib, random, re, sys
ROOT=pathlib.Path(__file__).resolve().parent
CONFIG = {'S01': {'sha256': 'b19f80769f26c6f4d0b8084069f81558cbe0e6af8013f65d3ece2e973f2e5ccc', 'contract': 'sorting', 'commit': 'd61c172239fce11d93dcbb968839bf6366b40ad1', 'function': 'quicksort'}, 'G01': {'sha256': 'c9b11d7bf05beb6c48348002c6ff2c8fe12da252da80dd3345b6b32b83221e5d', 'contract': 'gcd', 'commit': '9059f70e80e3be3c987b9e7c20d63f5053b0d440', 'function': 'greatest_common_divisor'}, 'G02': {'sha256': 'd5b2da91c9f75144cdef4ce90eb04f191f32ec764ce7dcffb469d20be955848c', 'contract': 'gcd', 'commit': 'bd1d152f9ec7331c69be662831610b003b10fc7a', 'function': 'gcd'}, 'M02': {'sha256': '0876b32235de44ce301e10d3e03f30049099683bc1efeb4852fae75467c33ca3', 'contract': 'membership', 'commit': '0149df2fdb4fe1429d9ea33ce3bfa91521713154', 'function': 'binarySearch'}}

def run():
    work=ROOT/'work'
    contracts=json.loads((work/'contracts.json').read_text(encoding='utf-8'))
    results=[]; summary=[]
    for sid,cfg in CONFIG.items():
        raw=(work/'source_review'/f'{sid}.source.txt').read_bytes()
        if hashlib.sha256(raw).hexdigest()!=cfg['sha256']:
            raise ValueError(f'{sid}: source hash mismatch; manual review required')
        src=raw.decode('utf-8'); lines=src.splitlines(keepends=True)
        start=next(i for i,line in enumerate(lines) if line.startswith('def '+cfg['function']+'('))
        end=next((i for i in range(start+1,len(lines)) if re.match(r'^(def |class |if __name__|[^\s#].*?=)',lines[i])),len(lines))
        segment=''.join(lines[start:end])
        tree=ast.parse(segment)
        if len(tree.body)!=1 or not isinstance(tree.body[0],ast.FunctionDef) or tree.body[0].name!=cfg['function']:
            raise ValueError(f'{sid}: unexpected extraction')
        ns={'random':random}; exec(compile(tree,sid,'exec'),ns)
        fn=ns[cfg['function']]; passed=errors=0
        random.seed(437193)
        for i,case in enumerate(contracts[cfg['contract']]):
            args=copy.deepcopy(case['args']); expected=case['expected']; actual=None; error=None
            try:
                value=fn(*args)
                if sid=='S01': actual=args[0]
                elif sid=='M02':
                    if value is False: actual=False
                    elif type(value) is int and 0<=value<len(args[0]) and args[0][value]==args[1]: actual=True
                    else: raise ValueError(f'Invalid returned index: {value!r}')
                else: actual=value
                ok=type(actual) is type(expected) and actual==expected
            except Exception as e:
                error=f'{type(e).__name__}: {e}'; ok=False; errors+=1
            passed+=int(ok)
            results.append(dict(segment_id=sid,contract=cfg['contract'],case=i,args=case['args'],expected=expected,actual=actual,passed=ok,error=error))
        total=len(contracts[cfg['contract']]); summary.append(dict(segment_id=sid,contract=cfg['contract'],commit=cfg['commit'],sha256=cfg['sha256'],function=cfg['function'],passed=passed,total=total,errors=errors,status='contract_pass' if passed==total else 'contract_failed'))
        print(sid,passed,'/',total,'passed;',errors,'errors')
    out=work/'functional_results'; out.mkdir(exist_ok=True)
    (out/'cases.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
    (out/'summary.json').write_text(json.dumps(dict(python=sys.version,results=summary),indent=2),encoding='utf-8')
if __name__=='__main__': run()
