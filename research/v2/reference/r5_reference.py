"""Finite reference models; not production code, no external dependencies.
R5-A: atomic simulated action boundary (not remote atomicity).
R5-B: maximum number of pairwise disjoint observed provenance sets.
"""
from dataclasses import dataclass, replace
from itertools import combinations
from functools import lru_cache
from random import Random
from fractions import Fraction
from pathlib import Path
import json

@dataclass(frozen=True)
class State:
    epoch: int = 0
    version: int = 0
    time: int = 0
    approval: tuple | None = None  # epoch, version, action, expiry
    dispatched: bool = False  # one logical action, one durable reservation
    effect: int = 0
    receipt: str = 'none'  # none, pending, applied, unknown
    cancelled: bool = False

EVENTS = ('approve_a','approve_b','cancel','edit','tick','dispatch_a','dispatch_b','provider_apply','timeout','observe')

def step(s, event):
    if event.startswith('approve_') and not s.dispatched and not s.cancelled:
        return replace(s, approval=(s.epoch,s.version,event[-1],s.time+2))
    if event == 'cancel' and not s.cancelled:
        # Never erase or misreport an already dispatched operation.
        return replace(s, epoch=s.epoch+1, approval=None,cancelled=True)
    if event == 'edit':
        return replace(s, version=s.version+1)
    if event == 'tick':
        return replace(s,time=s.time+1)
    if event.startswith('dispatch_') and not s.dispatched and not s.cancelled and s.approval:
        e,v,a,expiry=s.approval
        if (e,v,a)==(s.epoch,s.version,event[-1]) and s.time<expiry:
            return replace(s,dispatched=True,approval=None,receipt='pending')
    # Provider supports idempotence; an in-flight call may complete after cancel.
    if event=='provider_apply' and s.dispatched and s.effect==0:
        return replace(s,effect=1)
    if event=='timeout' and s.receipt=='pending':
        return replace(s,receipt='unknown')
    if event=='observe' and s.dispatched and s.effect==1:
        return replace(s,receipt='applied')
    return s

def test_action():
    states={State()}; edges=0
    for _ in range(8):
        nxt=set()
        for s in states:
            for ev in EVENTS:
                t=step(s,ev); edges+=1
                assert t.effect in (0,1) and t.effect>=s.effect
                assert t.receipt!='applied' or t.effect==1
                assert not s.dispatched or t.dispatched
                if not s.dispatched and t.dispatched:
                    assert not s.cancelled and s.approval is not None
                    assert s.approval[:3]==(s.epoch,s.version,ev[-1])
                    assert s.time<s.approval[3]
                if s.cancelled and not s.dispatched: assert not t.dispatched
                if s.receipt=='applied': assert t.receipt=='applied'
                nxt.add(t)
        states=nxt
    def replay(*events):
        s=State()
        for ev in events: s=step(s,ev)
        return s
    assert not replay('approve_a','cancel','dispatch_a').dispatched
    assert not replay('approve_a','edit','dispatch_a').dispatched
    assert not replay('approve_a','tick','tick','dispatch_a').dispatched
    assert not replay('approve_a','dispatch_b').dispatched
    a=replay('approve_a','dispatch_a','cancel','timeout','provider_apply','observe')
    assert a.cancelled and a.receipt=='applied'
    assert replay('approve_a','dispatch_a','provider_apply','provider_apply').effect==1
    # Two indistinguishable gateway states after timeout; remote effect differs.
    x=replay('approve_a','dispatch_a','timeout')
    y=replay('approve_a','dispatch_a','provider_apply','timeout')
    assert replace(x,effect=0)==replace(y,effect=0) and x.effect!=y.effect
    return {'transitions_checked':edges,'final_states':len(states),'explicit_cases':7}

def packing(sets):
    """Unknown origins are None and excluded. Empty origins invalid."""
    known=[frozenset(s) for s in sets if s]
    @lru_cache(None)
    def go(i, used):
        if i==len(known): return 0
        best=go(i+1,used)
        if not (known[i]&used): best=max(best,1+go(i+1,used|known[i]))
        return best
    return go(0,frozenset())

def brute(sets):
    known=[set(s) for s in sets if s]
    for k in range(len(known),-1,-1):
        for group in combinations(known,k):
            if sum(map(len,group))==len(set().union(*group)): return k
    raise AssertionError

def test_provenance():
    rng=Random(20261215)
    for _ in range(1500):
        sets=[None if rng.randrange(7)==0 else frozenset(rng.sample(range(6),rng.randint(1,4))) for _ in range(rng.randint(0,9))]
        assert packing(sets)==brute(sets)
    assert packing([{1},{1,2},{2}])==2  # connected components would give 1
    assert packing([{1}]*5)==1
    assert packing([None]*5)==0
    return {'random_oracle_cases':1500,'explicit_cases':3}

def main():
    p=Fraction(99,100); n=100
    result={'action_model':test_action(),'provenance_packing':test_provenance(),
        'reliability_example':{'steps':n,'marginal_success':str(p),'lower_no_dependence':str(max(0,1-n*(1-p))), 'upper_no_dependence':str(p),'independent':float(p**n)},
        'limitations':['bounded finite model, not actual database','provider idempotency assumed','disjoint recorded sources do not imply statistical independence']}
    path=Path(__file__).with_name('r5_results.json'); path.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
if __name__=='__main__':main()
