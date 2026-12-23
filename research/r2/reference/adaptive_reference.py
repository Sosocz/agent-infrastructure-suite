"""AIS R2: exact small-instance adaptive inspection oracle, synthetic data only.
Assumptions: independent binary outcomes, fixed positive integer weights and costs,
perfect observations; no shared costs, prerequisites, contradictory evidence or time limits.
A policy chooses inspections, never an acceptance based on a probability.
"""
from fractions import Fraction as F
from functools import lru_cache
from itertools import permutations, product
from random import Random
import json


def optimal(weights, costs, probs, threshold):
    n = len(weights)
    @lru_cache(None)
    def solve(state):
        lo = sum(w for w,x in zip(weights,state) if x==1)
        hi = lo + sum(w for w,x in zip(weights,state) if x==-1)
        if lo >= threshold or hi < threshold:
            return F(0), None
        def option(i):
            good = state[:i]+(1,)+state[i+1:]
            bad = state[:i]+(0,)+state[i+1:]
            return costs[i]+probs[i]*solve(good)[0]+(1-probs[i])*solve(bad)[0],i
        return min(option(i) for i in range(n) if state[i]==-1)
    initial = (-1,)*n
    return solve(initial), solve


def world_oracle(weights, costs, probs, threshold):
    # Independent exhaustive enumeration of worlds and posterior partitions.
    worlds = list(product((0,1), repeat=len(weights)))
    masses = [F(1) for _ in worlds]
    truths = [sum(w*x for w,x in zip(weights,world))>=threshold for world in worlds]
    for j,world in enumerate(worlds):
        for p,x in zip(probs,world):
            masses[j] *= p if x else 1-p
    @lru_cache(None)
    def search(ids):
        if len({truths[j] for j in ids})==1:
            return F(0)
        m = sum(masses[j] for j in ids)
        choices=[]
        for i,c in enumerate(costs):
            yes=tuple(j for j in ids if worlds[j][i]); no=tuple(j for j in ids if not worlds[j][i])
            if not yes or not no: continue
            choices.append(c+(sum(masses[j] for j in yes)*search(yes)+sum(masses[j] for j in no)*search(no))/m)
        return min(choices)
    return search(tuple(range(len(worlds))))


def best_fixed(weights,costs,probs,threshold):
    n=len(weights)
    worlds=list(product((0,1),repeat=n))
    def expected(order):
        total=F(0)
        for world in worlds:
            mass=F(1)
            for p,x in zip(probs,world): mass*=p if x else 1-p
            lo,hi,spent=0,sum(weights),0
            for i in order:
                if lo>=threshold or hi<threshold: break
                spent+=costs[i]
                if world[i]: lo+=weights[i]
                else: hi-=weights[i]
            total+=mass*spent
        return total
    return min((expected(order),order) for order in permutations(range(n)))


def main():
    w=(1,1,1); c=(1,1,1); p=(F(1,2),F(9,10),F(1,10)); t=2
    (cost,first), solve=optimal(w,c,p,t)
    assert cost==F(21,10) and first==0
    assert solve((1,-1,-1))[1]==1 and solve((0,-1,-1))[1]==2
    fixed, order=best_fixed(w,c,p,t)
    assert fixed==F(5,2)
    rng=Random(20261215); strict=0
    for _ in range(100):
        n=rng.randint(2,5)
        w=tuple(rng.randint(1,5) for _ in range(n)); c=tuple(rng.randint(1,8) for _ in range(n)); p=tuple(F(rng.randint(1,9),10) for _ in range(n)); t=rng.randint(1,sum(w))
        (a,_),_=optimal(w,c,p,t)
        assert a==world_oracle(w,c,p,t)
        b,_=best_fixed(w,c,p,t)
        assert a<=b
        strict+=a<b
    print(json.dumps({'example_adaptive':str(cost),'example_best_fixed':str(fixed),'example_saving_percent':float((fixed-cost)/fixed*100),'random_cases':100,'oracle_matches':100,'adaptive_no_worse_than_best_fixed':100,'strict_improvement_cases':strict,'seed':20261215},indent=2))

if __name__=='__main__': main()
