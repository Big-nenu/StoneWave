"""Frozen real retrieval packets from R008, paired answer quality check.
All modes receive the same focus hint; only ranked evidence changes.
"""
import json,statistics,sys,time,requests
from pathlib import Path
from bench_prototype import ROWS
MODEL="nemotron-3.5-bolt:e4b"
SOURCE={f"explicit:{j}":text for j,text in enumerate((text for group in ROWS.values() for text in group),1)}
SCHEMA={"type":"object","properties":{"refs":{"type":"array","items":{"type":"string"},"maxItems":6},"answer":{"type":"string"}},"required":["refs","answer"],"additionalProperties":False}
PROMPT="""Answer the Spanish question in Spanish, using only the evidence texts.
Topic hints are context, not evidence, and may be wrong; explicit named project in the question overrides a hint.
If there is not enough evidence, answer 'No hay informacion suficiente.' and use no references.
Return only references that support the answer. Do not treat related information as proof.
Return JSON with refs and answer."""
def run():
    x=json.loads(Path("topic-prototype-20261204.json").read_text(encoding="utf-8"));rows=[]
    for j,r in enumerate(x["queries"]):
        out={k:r[k] for k in ("kind","query","focus","target")};out["arms"]={}
        for mode in ("global","augmented","balanced"):
            refs=r["arms"][mode]["refs"];state={"question":r["query"],"topic_hints":r["focus"],"evidence":[{"ref":i,"text":SOURCE[i]} for i in refs]}
            start=time.perf_counter();error=None;answer="";chosen=[]
            try:
                z=requests.post("http://localhost:11434/api/generate",json={"model":MODEL,"prompt":PROMPT+"\n"+json.dumps(state,ensure_ascii=False),"format":SCHEMA,"stream":False,"think":False,"options":{"temperature":0,"num_ctx":4096,"num_predict":160}},timeout=60)
                z.raise_for_status();data=json.loads(z.json()["response"]);answer=data["answer"];chosen=data["refs"]
                if not isinstance(answer,str) or not isinstance(chosen,list) or any(i not in refs for i in chosen):raise ValueError("Invalid output")
            except Exception as exc:error=str(exc)
            out["arms"][mode]={"answer":answer,"refs":chosen,"error":error,"ms":(time.perf_counter()-start)*1000,"exact_refs":not error and set(chosen)==set(r["target"])}
        rows.append(out);print(j+1,r["kind"],[(m,a["exact_refs"],a["answer"]) for m,a in out["arms"].items()],flush=True)
    metrics={m:{"exact_refs":sum(r["arms"][m]["exact_refs"] for r in rows),"errors":sum(bool(r["arms"][m]["error"]) for r in rows),"median_ms":statistics.median(r["arms"][m]["ms"] for r in rows)} for m in ("global","augmented","balanced")}
    print("FINAL",json.dumps(metrics),flush=True)
    return {"model":MODEL,"metrics":metrics,"rows":rows,"note":"Exact evidence refs is not answer correctness; inspect answer text separately. Frozen packets, synthetic oracle focus with three deliberate wrong hints."}
if __name__=="__main__":
    p=Path(sys.argv[1]);assert not p.exists();p.write_text(json.dumps(run(),ensure_ascii=False,indent=2),encoding="utf-8")
