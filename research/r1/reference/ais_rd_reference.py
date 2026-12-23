"""Independent R&D reference, no network, no dependencies. Python 3.10+.
Run: python ais_rd_reference.py [optional path to original ZIP]
Not production code. Synthetic test data only.
"""
from fractions import Fraction
from itertools import product, combinations
from random import Random
from collections import defaultdict, deque
from math import log, sqrt, pi
import json, sys, zipfile, types


def coverage_bounds(weights, passed, impossible):
    p, f, u = set(passed), set(impossible), set(weights)
    if not u or any(type(w) is not int or w <= 0 for w in weights.values()):
        raise ValueError('invalid weights')
    if p & f or not (p | f) <= u:
        raise ValueError('inconsistent states')
    total = sum(weights.values())
    return (Fraction(sum(weights[i] for i in p), total),
            Fraction(total-sum(weights[i] for i in f), total))


def threshold_verdict(lo, hi, threshold):
    if not 0 <= lo <= hi <= 1 or not 0 < threshold <= 1:
        raise ValueError('invalid threshold or bounds')
    return 'pass' if lo >= threshold else 'fail' if hi < threshold else 'unknown'


def minimum_inspection(weights, costs, deficit):
    """Optimistic minimum cost of a sufficient subset, assuming all selected pass.
    Integer weights/costs. Returns cost and IDs, or None if infeasible.
    Reference DP only: path tuples are copied; not suitable for large deficits.
    """
    if set(weights) != set(costs) or type(deficit) is not int or deficit < 0:
        raise ValueError('invalid input')
    if any(type(w) is not int or w <= 0 for w in weights.values()) or any(type(c) is not int or c < 0 for c in costs.values()):
        raise ValueError('invalid weight/cost')
    dp = {0: (0, ())}
    for key in sorted(weights):
        old = dp.copy()
        for attained, (cost, ids) in old.items():
            new = min(deficit, attained + weights[key])
            candidate = (cost + costs[key], ids + (key,))
            if new not in dp or candidate < dp[new]:
                dp[new] = candidate
    return dp.get(deficit)


def descendants(graph, changed):
    """Conservative invalidation closure, graph maps tasks to predecessors."""
    if not set(changed) <= set(graph):
        raise ValueError('unknown changed task')
    children = defaultdict(list)
    for child, parents in graph.items():
        for parent in parents:
            if parent not in graph:
                raise ValueError('unknown predecessor')
            children[parent].append(child)
    seen = set(changed)
    queue = deque(seen)
    while queue:
        for child in children[queue.popleft()]:
            if child not in seen:
                seen.add(child)
                queue.append(child)
    return seen


def exact_within(a, b, abs_tol, rel_tol):
    a,b,t,r = map(Fraction,(a,b,abs_tol,rel_tol))
    if t<0 or not 0<=r<1:
        raise ValueError('invalid tolerance')
    return abs(b-a) <= max(t,r*max(abs(a),abs(b)))


def anytime_hoeffding(failures, n, alpha=.05):
    """Elementary time-uniform bound by union bound; iid Bernoulli fixed p only."""
    if type(n) is not int or type(failures) is not int or not 0<=failures<=n or n<1 or not 0<alpha<1:
        raise ValueError('invalid observations')
    alpha_n=6*alpha/(pi*pi*n*n)
    radius=sqrt(log(2/alpha_n)/(2*n))
    p=failures/n
    return max(0,p-radius),min(1,p+radius)


def check_bounds():
    count=0
    for n in range(1,7):
        weights={i:i+1 for i in range(n)}
        for states in product(range(3),repeat=n):
            p={i for i,s in enumerate(states) if s==0}; f={i for i,s in enumerate(states) if s==1}; unk=set(weights)-p-f
            lo,hi=coverage_bounds(weights,p,f)
            worlds=[Fraction(sum(weights[i] for i in p | {j for j,v in zip(sorted(unk),bits) if v}),sum(weights.values())) for bits in product((False,True),repeat=len(unk))]
            assert (lo,hi)==(min(worlds),max(worlds))
            for threshold in (Fraction(1,4),Fraction(1,2),Fraction(3,4),Fraction(1)):
                expected='pass' if all(w>=threshold for w in worlds) else 'fail' if all(w<threshold for w in worlds) else 'unknown'
                assert threshold_verdict(lo,hi,threshold)==expected
                count+=1
    return count


def check_dp():
    rng=Random(1703)
    for _ in range(500):
        n=rng.randrange(1,10); weights={i:rng.randrange(1,10) for i in range(n)}; costs={i:rng.randrange(0,20) for i in range(n)}; d=rng.randrange(0,sum(weights.values())+3)
        candidates=[(sum(costs[i] for i in s),s) for k in range(n+1) for s in combinations(weights,k) if sum(weights[i] for i in s)>=d]
        ref=min(candidates,default=None); actual=minimum_inspection(weights,costs,d)
        assert (actual is None)==(ref is None)
        if actual is not None:
            assert actual[0]==ref[0] and sum(weights[i] for i in actual[1])>=d and len(set(actual[1]))==len(actual[1])
    return 500


def check_closure():
    rng=Random(2911)
    for _ in range(1000):
        n=rng.randrange(1,50); graph={i:[j for j in range(i) if rng.random()<.1] for i in range(n)}; changed={i for i in graph if rng.random()<.1}
        ref=set(changed)
        while True:
            updated=ref|{i for i,parents in graph.items() if ref.intersection(parents)}
            if ref==updated: break
            ref=updated
        assert descendants(graph,changed)==ref
    return 1000


def snapshot_checks(path):
    # Only loads the four inspected pure Python algorithm modules from the supplied source archive.
    def module(z,name):
        m=types.ModuleType(name)
        source=z.read('agent-infrastructure-suite/backend/engines/'+name+'.py')
        exec(compile(source,name+'.py','exec'),m.__dict__)
        return m
    with zipfile.ZipFile(path) as z:
        coverage,economics,experiments,transfers=(module(z,n) for n in ('coverage','economics','experiments','transfers'))
    a={'item':'x','status':'success','sha256':'a'*64,'format':'json'}; b=dict(a,sha256='b'*64,format='csv')
    row=dict(charge_id='a',amount_micros=100,basis='billed',outcome='success',category='model',model='m',attempt='t')
    r=2.2204460492503126e-16
    return {'coverage_two_digests':coverage.coverage({'x':1},[('observer',[a,b])],critical=[]),
            'one_charge_settled':economics.costs([row]),
            'transfer_id_only':transfers.plan({'a':[],'b':['a'],'c':['b']},['a','b']),
            'vault_current_accepts':experiments.compare([9007199254740992],[9007199254740994],rel_tol=r)['within_tolerance'],
            'vault_exact_accepts':exact_within(9007199254740992,9007199254740994,0,r)}

if __name__=='__main__':
    result={'bound_threshold_cases':check_bounds(),'dp_vs_exhaustive':check_dp(),'invalidation_vs_fixed_point':check_closure()}
    assert not exact_within(9007199254740992,9007199254740994,0,2.2204460492503126e-16)
    result['exact_numeric_regression']=True
    result['anytime_example_5_of_100']=anytime_hoeffding(5,100)
    if len(sys.argv)>1: result['snapshot_observations']=snapshot_checks(sys.argv[1])
    print(json.dumps(result,indent=2))
