"""Simulation of topic-level desk residency, separate from immediate focus.
Oracle-confirmed uses only. No retrieval, classifier, DB or model changes.
"""
import json,random,sys
from pathlib import Path
TOPICS=[f"topic{i}" for i in range(12)]
CAP=4
HALF=14.
FLOOR=.15
class Desk:
    def __init__(self):
        self.stats={};self.focus=None
    def energy(self,k,t):
        e,last,n=self.stats[k]
        return e*2**(-max(0,t-last)/HALF)
    def select(self,t,policy):
        keys=list(self.stats)
        recent=sorted(keys,key=lambda k:(-self.stats[k][1],k))
        frequent=sorted(keys,key=lambda k:(-self.stats[k][2],-self.stats[k][1],k))
        energy=sorted(keys,key=lambda k:(-self.energy(k,t),k))
        if policy=="recent":return recent[:CAP]
        if policy=="frequency":return frequent[:CAP]
        if policy=="energy":return [k for k in energy if self.energy(k,t)>=FLOOR][:CAP]
        out=[]
        for i in range(len(keys)):
            for k in (recent[i],frequent[i]):
                if k not in out:out.append(k)
        return out[:CAP]
    def active_desk(self,t,policy):
        ready=self.select(t,policy)
        if self.focus is None:return ready
        return [self.focus]+[k for k in ready if k!=self.focus][:CAP-1]
    def use(self,k,t):
        # Temporary focus can always reactivate, even if not on desk.
        self.focus=k
        e=self.energy(k,t) if k in self.stats else .5
        n=self.stats[k][2] if k in self.stats else 0
        self.stats[k]=(min(1.,e+.1),t,n+1)
    def clear_focus(self):self.focus=None

def run(pattern,seed):
    rng=random.Random(seed);desk=Desk()
    policies=("recent","frequency","energy","hybrid")
    counts={p:{"hits":0,"occupancy":0} for p in policies}
    # Generate session starts independently of prediction. Session continuations
    # are not counted as independent predictions; only confirmed topic use boosts.
    total=0
    for day in range(90):
        for slot in range(3):
            if pattern=="stable":
                pool=TOPICS[:4] if rng.random()<.85 else TOPICS
            elif pattern=="rotating":
                start=(day//10*3)%len(TOPICS)
                pool=[TOPICS[(start+i)%len(TOPICS)] for i in range(3)] if rng.random()<.85 else TOPICS
            elif pattern=="mixed":
                pool=TOPICS[:2] if rng.random()<.4 else TOPICS
            elif pattern=="bursts":
                start=(day//2*3)%len(TOPICS)
                pool=[TOPICS[(start+i)%len(TOPICS)] for i in range(3)] if rng.random()<.85 else TOPICS
            else:raise ValueError(pattern)
            t=day+slot/3;k=rng.choice(pool);total+=1
            for policy in policies:
                ready=desk.select(t,policy)
                counts[policy]["hits"]+=k in ready
                counts[policy]["occupancy"]+=len(ready)
                assert len(ready)<=CAP
            desk.use(k,t);assert desk.focus==k
            desk.clear_focus()
    return {"events":total,"metrics":counts}

def lifecycle():
    desk=Desk()
    # One project used daily for 15 days, then dormant for three months.
    for d in range(15):desk.use("SW",d)
    desk.clear_focus()
    records={"SW":["ref:1","ref:2","ref:3"]}
    before=list(records["SW"])
    rows=[]
    for d in range(15,105):
        for k in ["SA","SB","SV","SG","Other"]:
            desk.use(k,d)
        desk.clear_focus()
        if d in (15,30,60,90,104):
            rows.append({"day":d,"sw_energy":desk.energy("SW",d),"desk":desk.select(d,"energy"),"focus":desk.focus})
    assert "SW" not in desk.select(105,"energy")
    desk.use("SW",105)
    assert desk.focus=="SW" and records["SW"]==before
    assert desk.active_desk(105,"energy")[0]=="SW" and len(desk.active_desk(105,"energy"))<=CAP
    return {"snapshots":rows,"reactivation":{"day":105,"focus":desk.focus,"energy":desk.energy("SW",105),"desk":desk.select(105,"energy"),"active_desk":desk.active_desk(105,"energy"),"unchanged_refs":records["SW"]},"note":"Conceptual: references are fixture data; no DB read or write tested."}
if __name__=="__main__":
    dest=Path(sys.argv[1]);assert not dest.exists()
    out={}
    for pattern in ("stable","rotating","mixed","bursts"):
        runs=[run(pattern,seed) for seed in (419,821,1049)]
        out[pattern]={"events":sum(r["events"] for r in runs),"hits":{p:sum(r["metrics"][p]["hits"] for r in runs) for p in runs[0]["metrics"]},"runs":runs}
        print(pattern,out[pattern]["hits"],flush=True)
    x=lifecycle();print("LIFECYCLE",json.dumps(x),flush=True)
    dest.write_text(json.dumps({"patterns":out,"lifecycle":x,"capacity":CAP,"half_life_days":HALF,"floor":FLOOR},indent=2),encoding="utf-8")
