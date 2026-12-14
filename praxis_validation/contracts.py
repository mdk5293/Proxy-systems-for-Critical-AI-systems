"""Deterministic functional contracts. No external candidate execution."""
import random, math, json, pathlib

def cases():
    rng=random.Random(437193)
    sort=[[],[7],[5,2,9,1],[3,1,3,2],[-2,5,-7,0],[1,2,3],[3,2,1]]
    sort += [[rng.randint(-100,100) for _ in range(rng.randint(0,40))] for _ in range(100)]
    search=[([],0),([1],1),([1],2),([-5,0,3,3,9],3),([-5,0,3,3,9],4)]
    search += [(sorted([rng.randint(-20,20) for _ in range(rng.randint(0,40))]),rng.randint(-25,25)) for _ in range(100)]
    gcd=[(1,1),(12,18),(17,19),(100,25),(25,100),(48,48)]
    gcd += [(rng.randint(1,10000),rng.randint(1,10000)) for _ in range(100)]
    return {'sorting':[{'args':[a],'expected':sorted(a)} for a in sort], 'membership':[{'args':[a,b],'expected':b in a} for a,b in search], 'gcd':[{'args':[a,b],'expected':math.gcd(a,b)} for a,b in gcd]}
if __name__=='__main__':
    data=cases(); out=pathlib.Path(__file__).resolve().parent/'work'; out.mkdir(exist_ok=True)
    (out/'contracts.json').write_text(json.dumps(data,indent=2),encoding='utf-8')
    print({k:len(v) for k,v in data.items()})
