"""Counterfactual adaptive gate; actual measured selector results used for fallback."""
import json,statistics,sys
from pathlib import Path
def features(r):
    ranked=r["cross_scores"]
    return (ranked[0][1],ranked[0][1]-ranked[1][1],ranked[0][0]) if len(ranked)>1 else (-100,0,None)
def gate(r,t,m):
    s,g,i=features(r)
    return not r["history"] and s>=t and g>=m and i is not None and set(r["exact"])<={i}
def run(d):
    cal=d["calibration"];rows=d["holdout"];grid=[]
    for t in range(-2,13):
        for m in [i/2 for i in range(1,25)]:
            passed=[r for r in cal if gate(r,t,m)]
            if len(passed)>=5 and all({features(r)[2]}==set(r["expected"]) for r in passed):grid.append((len(passed),t,m))
    n,t,m=max(grid,key=lambda x:(x[0],x[1],x[2])) if grid else (0,100,100)
    for r in rows:
        bypass=gate(r,t,m);r["hybrid_bypass"]=bypass
        r["hybrid_ids"]=[features(r)[2]] if bypass else r["always"]["ids"]
        r["hybrid_calls"]=0 if bypass else r["always"]["calls"]
        r["hybrid_ms"]=r["retrieval_ms"]+r["cross_ms"]+(0 if bypass else r["always"]["extra_ms"])
    yes=[r for r in rows if r["expected"]];no=[r for r in rows if not r["expected"]]
    d["hybrid_metrics"]=dict(calibration_bypass=n,gate_logit=t,gate_gap=m,bypassed=sum(r["hybrid_bypass"] for r in rows),wrong_bypass=sum(r["hybrid_bypass"] and set(r["hybrid_ids"])!=set(r["expected"]) for r in rows),hit=sum(bool(set(r["expected"])&set(r["hybrid_ids"])) for r in yes),complete=sum(set(r["expected"])<=set(r["hybrid_ids"]) for r in yes),exact=sum(set(r["expected"])==set(r["hybrid_ids"]) for r in yes),abstain=sum(not r["hybrid_ids"] for r in no),forbidden=sum(bool(set(r["forbidden"])&set(r["hybrid_ids"])) for r in rows),calls=sum(r["hybrid_calls"] for r in rows),median_ms=round(statistics.median(r["hybrid_ms"] for r in rows),2),mean_ms=round(statistics.mean(r["hybrid_ms"] for r in rows),2))
    return d
if __name__=="__main__":
    d=run(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
    with Path(sys.argv[2]).open("x",encoding="utf-8") as f:json.dump(d,f,ensure_ascii=False,indent=2)
    print(json.dumps(d["hybrid_metrics"]))
