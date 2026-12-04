"""Independent synthetic workload patterns for desk policies.
No model calls; all policies see the same previously confirmed use.
"""
import gc,json,random,sys,tempfile,time
from pathlib import Path
from bench_desk_priority import ROWS,ROOT,DAY
from unified_memory import UnifiedMemory
from test_unified_memory import Embed

def run(pattern,seed):
    with tempfile.TemporaryDirectory(prefix="sw_desk_pattern_") as d:
        p=Path(d);u=UnifiedMemory(p/"f.db",p/"e.db",embedder=Embed(),desk_priority=True)
        try:
            desk=u.desk_priority;m=u.continuity.explicit;ids=[]
            for j,text in enumerate(ROWS):
                chat=f"m{j}";u.record("p",chat,[{"message_id":"1","role":"user","content":text}])
                ids.append(m.save("p",chat,"1",text,chat)["item"]["id"])
            now=time.time()+10
            for i in ids[:2]:desk.pin("p",i,True,now=now)
            rng=random.Random(seed);hits=dict.fromkeys(("energy","recent","frequency","hybrid"),0)
            for day in range(60):
                for turn in range(3):
                    if pattern=="stable":
                        main=list(range(2,8));target=rng.choice(main if rng.random()<.8 else list(range(2,24)))
                    elif pattern=="cycling":
                        main=[range(2,8),range(8,14),range(14,20),range(20,24)][(day//5)%4]
                        target=rng.choice(list(main) if rng.random()<.85 else list(range(2,24)))
                    elif pattern=="burst":
                        main=[range(2,8),range(8,14),range(14,20),range(20,24)][(day+turn//2)%4]
                        target=rng.choice(list(main) if rng.random()<.9 else list(range(2,24)))
                    elif pattern=="mixed":
                        target=rng.choice(list(range(2,6)) if rng.random()<.45 else list(range(6,24)))
                    else:raise ValueError(pattern)
                    t=now+day*DAY+turn*7200;ref=f"explicit:{ids[target]}"
                    for policy in hits:
                        r=desk.select("p",char_budget=1600,limit=8,now=t,policy=policy,include_legacy=False)
                        hits[policy]+=ref in [x["ref"] for x in r["items"]]
                        assert r["item_chars"]<=1600
                    desk.confirm_use("p",ids[target],f"{day}:{turn}",now=t)
            return hits
        finally:u.close();del u;gc.collect()
if __name__=="__main__":
    dest=Path(sys.argv[1]);assert not dest.exists();out={}
    for j,pattern in enumerate(("stable","cycling","burst","mixed")):
        runs=[run(pattern,seed+j*100) for seed in (163,523,1409)]
        out[pattern]={"events":540,"runs":runs,"hits":{k:sum(r[k] for r in runs) for k in runs[0]}}
        print(pattern,out[pattern],flush=True)
    dest.write_text(json.dumps(out,indent=2),encoding="utf-8")
