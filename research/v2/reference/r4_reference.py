"""Independent research reference: not production code, no network/dependencies.
R-MCP-1: fixed-look, zero-defect stratified risk, exact arithmetic.
R-MCP-3: single-task fencing state-machine model, not a database implementation.
"""
from fractions import Fraction as F
from math import comb
from heapq import heappush, heappop
from itertools import product
from random import Random
from dataclasses import dataclass, replace
import json
from pathlib import Path


def worst_clean_risk(strata, D):
    """Max Pr(all checks clean) over allocations of at least D fixed defects.
    strata = [(population, predetermined sample size), ...]. Independent uniform
    draws without replacement within each fixed, disjoint stratum. Exact labels.
    """
    if not strata or any(type(N) is not int or type(n) is not int or not 0 <= n <= N or N <= 0 for N,n in strata):
        raise ValueError('strata')
    if type(D) is not int or not 1 <= D <= sum(N for N,n in strata):
        raise ValueError('D')
    def ratio(i, d):
        N,n = strata[i]
        return F(max(0,N-n-d), N-d)
    heap=[]; allocation=[0]*len(strata); p=F(1)
    for i,(N,n) in enumerate(strata): heappush(heap,(-ratio(i,0),i))
    for _ in range(D):
        neg,i=heappop(heap)
        p *= -neg
        allocation[i]+=1
        if allocation[i]<strata[i][0]: heappush(heap,(-ratio(i,allocation[i]),i))
    return p,tuple(allocation)


def brute(strata,D):
    best=F(-1)
    for ds in product(*(range(min(N,D)+1) for N,n in strata)):
        if sum(ds)!=D: continue
        p=F(1)
        for (N,n),d in zip(strata,ds): p*=F(comb(N-d,n),comb(N,n))
        best=max(p,best)
    return best


def min_single(N,D,alpha):
    lo,hi=0,N
    while lo<hi:
        n=(lo+hi)//2
        if F(comb(N-D,n),comb(N,n))<=alpha: hi=n
        else: lo=n+1
    return lo


def optimal_two(N1,N2,D,alpha,c1,c2):
    # For each n1, risk is nonincreasing in n2; binary search smallest admissible n2.
    # Exhaust n1: exact optimum for two strata, positive costs.
    best=None
    for n1 in range(N1+1):
        if worst_clean_risk([(N1,n1),(N2,N2)],D)[0]>alpha: continue
        lo,hi=0,N2
        while lo<hi:
            mid=(lo+hi)//2
            if worst_clean_risk([(N1,n1),(N2,mid)],D)[0]<=alpha: hi=mid
            else: lo=mid+1
        p,ds=worst_clean_risk([(N1,n1),(N2,lo)],D)
        row=(n1*c1+lo*c2,n1,lo,p,ds)
        if best is None or row[:3]<best[:3]: best=row
    return best


@dataclass(frozen=True)
class Task:
    owner: str|None=None
    epoch:int=0
    expiry:int=0
    revision:int=0
    accepted:tuple|None=None


def transition(s,action,now):
    kind,agent,token,revision=action
    if kind=='claim' and s.accepted is None and (s.owner is None or s.expiry<=now):
        return replace(s,owner=agent,epoch=s.epoch+1,expiry=now+2),True
    if kind=='publish' and s.accepted is None and s.owner==agent and s.epoch==token and now<s.expiry and s.revision==revision:
        return replace(s,accepted=(agent,token,revision)),True
    if kind=='invalidate':
        return replace(s,owner=None,revision=s.revision+1,accepted=None),True
    return s,False


def test_fencing():
    # Exhaust abstract state space up to six operations; each step advances logical clock.
    states={Task()}; count=0; rejected=0
    for now in range(6):
        nxt=set()
        for s in states:
            actions=[('invalidate','',0,0)]+[('claim',a,0,0) for a in ('a','b')]
            actions += [('publish',a,t,r) for a in ('a','b') for t in range(s.epoch+2) for r in range(s.revision+2)]
            for action in actions:
                z,ok=transition(s,action,now); count+=1
                if action[0]=='publish':
                    # Independent necessary conditions (not a proof of SQL atomicity).
                    expected=(s.owner==action[1] and s.epoch==action[2] and s.revision==action[3] and s.expiry>now and s.accepted is None)
                    assert ok==expected
                    if not ok: assert z==s; rejected+=1
                    else: assert z.accepted==(action[1],action[2],action[3])
                if s.accepted is not None and action[0]!='invalidate': assert z==s
                nxt.add(z)
        states=nxt
    # Explicit delayed publication after the lease has been reassigned.
    a,ok=transition(Task(),('claim','a',0,0),0); assert ok
    b,ok=transition(a,('claim','b',0,0),2); assert ok and b.epoch==2
    assert transition(b,('publish','a',1,0),2)==(b,False)
    z,ok=transition(b,('publish','b',2,0),2); assert ok
    assert transition(z,('publish','b',2,0),2)==(z,False)
    new,ok=transition(z,('invalidate','',0,0),3); assert ok
    assert transition(new,('publish','b',2,0),3)==(new,False)
    return {'transitions_checked':count,'rejected_publications':rejected,'final_distinct_states':len(states),'explicit_stale_worker_scenario':'pass'}


def subset_oracle():
    # Given an upper bound D on defects in N, any subset of size s may contain
    # min(D,s) defects. Exhaustively enumerate small binary populations.
    count=0
    for N in range(1,9):
        for D in range(N+1):
            valid=[bits for bits in product((0,1), repeat=N) if sum(bits)<=D]
            for size in range(1,N+1):
                assert max(sum(bits[:size]) for bits in valid)==min(D,size)
                count+=1
    return count


def main():
    rng=Random(20261215)
    for _ in range(2500):
        Ns=[rng.randint(1,8) for _ in range(rng.randint(1,4))]
        strata=[(N,rng.randrange(N+1)) for N in Ns]
        D=rng.randint(1,sum(Ns))
        p,ds=worst_clean_risk(strata,D)
        assert p==brute(strata,D)
        assert sum(ds)==D
    # independently enumerate every actual draw in one small worked case.
    from itertools import combinations
    strata=[(5,2),(4,2)]; D=3
    worst=F(0); total_checks=0
    for d1 in range(4):
        d2=D-d1
        population=[set(range(d1)),set(range(d2))]
        clean=total=0
        for x,y in product(combinations(range(5),2),combinations(range(4),2)):
            total+=1; clean+=int(not(population[0]&set(x) or population[1]&set(y)))
        total_checks+=total; worst=max(worst,F(clean,total))
    assert worst==worst_clean_risk(strata,D)[0]
    N1,N2,D=900,100,10
    alpha=F(1,20); c1,c2=10,200 # cents per check
    cost,n1,n2,p,ds=optimal_two(N1,N2,D,alpha,c1,c2)
    # Unsafe cheap-only proposal vs equal-proportion sampling (exact risk both).
    # Search best uniform allocation of ceil(fraction*N_i), grid of 1/1000.
    balanced=None
    for k in range(1001):
        x,y=(k*N1+999)//1000,(k*N2+999)//1000
        q,_=worst_clean_risk([(N1,x),(N2,y)],D)
        if q<=alpha: balanced=(x*c1+y*c2,x,y,q); break
    bcost,b1,b2,bp=balanced
    result={'stratified_oracle_cases':2500,'explicit_draws_enumerated':total_checks,
      'fixed_look_single_N10000_D100':min_single(10000,100,alpha),
      'example':{'population':[N1,N2],'unacceptable_defects':D,'alpha':str(alpha),'cost_cents':[c1,c2],
      'optimal_samples':[n1,n2],'optimal_cost_cents':cost,'worst_risk_exact':str(p),'worst_risk':float(p),'worst_defect_allocation':ds,
      'proportional_samples':[b1,b2],'proportional_cost_cents':bcost,'proportional_risk':float(bp),
      'cheap_only_risk':str(worst_clean_risk([(N1,N1),(N2,0)],D)[0])},
      'fencing_model':test_fencing(),'subset_bound_cases':subset_oracle()}
    print(json.dumps(result,indent=2)); Path(__file__).with_name('results.json').write_text(json.dumps(result,indent=2)+'\n')

if __name__=='__main__': main()
