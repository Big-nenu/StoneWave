"""D1 over actual retrieved references, including distractors; no writes."""
import json,sys,time,statistics
from pathlib import Path
from bench_change_detection import CASES,ROOT,PROMPT,CRITERIA
from llm import Decider
if __name__=="__main__":
    p=Path(sys.argv[1]);assert not p.exists()
    data=json.loads((ROOT/"change-detection-20261204.json").read_text(encoding="utf-8"))
    old_by_ref={r["target"]:CASES[j][1] for j,r in enumerate(data["retrieval"])}
    model=Decider("d1:3b");rows=[]
    for j,r in enumerate(data["retrieval"]):
        key,old,new,expected=CASES[j]
        for ref in r["arms"]["semantic"]["refs"]:
            t=time.perf_counter()
            result=model.choose(json.dumps({"old_memory":old_by_ref[ref],"new_user_message":new},ensure_ascii=False),PROMPT,CRITERIA,timeout=45)
            target=ref==r["target"]
            # Every other old record is a different property, task or subject.
            label=expected if target else "add"
            row={"id":key,"ref":ref,"target":target,"expected":label,"action":result,"ms":round((time.perf_counter()-t)*1000,3)}
            rows.append(row);print(key,ref,label,result,flush=True)
    def metrics(rr):
        return {"count":len(rr),"correct":sum(x["expected"]==x["action"] for x in rr),"unsafe_replace":sum(x["expected"]!="replace" and x["action"]=="replace" for x in rr),"review":sum(x["action"]=="review" for x in rr),"errors":sum(x["action"] not in CRITERIA for x in rr),"median_ms":statistics.median(x["ms"] for x in rr)}
    out={"rows":rows,"target":metrics([x for x in rows if x["target"]]),"distractors":metrics([x for x in rows if not x["target"]])}
    p.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8");print("FINAL",out["target"],out["distractors"],flush=True)
