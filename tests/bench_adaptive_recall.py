"""Compare semantic ranking, always-selector and calibrated selective routing.
Calibration uses earlier synthetic corpora; new corpus frozen before inference.
The adaptive result reuses the measured selector outcome for fallback cases.
No installation, writes to production, or verified-answer claims.
"""
import sys,json,re,time,tempfile,sqlite3,gc,statistics
from pathlib import Path
from contextlib import closing
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.append(str(ROOT.parent/"Research"/"stonewave"/"R005-waves"))
from unified_memory import UnifiedMemory
from unified_librarian import search,literals
from llm import Embedder
import corpus as previous
import librarian_corpus as independent
import adaptive_corpus as holdout
from bench_unified_librarian import HIST

def norm(v):
    v=np.asarray(v,dtype=np.float32)
    return v/max(float(np.linalg.norm(v)),1e-12)

def prepare(corpus,with_selector=False):
    with tempfile.TemporaryDirectory(prefix="sw_adaptive_") as d:
        f=Path(d)/"facts.db";e=Path(d)/"episodes.db";embed=Embedder(model="embeddinggemma-2:270m")
        u=UnifiedMemory(f,e,embedder=embed)
        try:
            facts=[r for r in corpus.ROWS if r[1]!="E"];vec=embed.docs([r[2] for r in facts]);assert all(v is not None for v in vec)
            ids={};refs={};vectors={};texts={r[0]:r[2] for r in corpus.ROWS}
            with closing(sqlite3.connect(f)) as c:
                for j,((i,loc,t,energy),v) in enumerate(zip(facts,vec),1):
                    ids[i]=j;vectors[i]=norm(v);v=json.dumps(v)
                    if loc=="A":
                        c.execute("INSERT INTO facts(id,namespace,content,energy,embedding,last_used,pinned,created_at,source) VALUES(?,?,?,?,?,?,?,?,?)",(j,"test",t,energy,v,1,0,1,i));refs[f"library:{j}"]=i
                    elif loc=="B":
                        c.execute("INSERT INTO archived_facts(id,namespace,content,energy,embedding,reason,original_fact_id,created_at,source) VALUES(?,?,?,?,?,?,?,?,?)",(j,"test",t,energy,v,"desuso",j,1,i));refs[f"basement:{j}"]=i
                    else:
                        c.execute("INSERT INTO trash(id,namespace,content,energy,embedding,reason,deleted_at) VALUES(?,?,?,?,?,?,?)",(j,"test",t,energy,v,"reemplazado",1));refs[f"trash:{j}"]=i
                for a,b in corpus.LINKS:c.execute("INSERT INTO links VALUES(?,?,?,?)",(ids[a],ids[b],.7,"relacionado"))
                c.commit()
            for i,loc,t,_ in corpus.ROWS:
                if loc=="E":u.record("test","chat-"+i,[{"message_id":"1","role":"user","content":t}]);refs["message:"+json.dumps(["chat-"+i,"1"],separators=(",",":"))]=i
            assert not u.index("test")["error"]
            before=u._catalog("test");results=[]
            for key,q,expected,forbidden in corpus.QUESTIONS:
                h=bool(re.search(HIST,q.lower()));captured=[]
                orig=u.engine.get_embeddings
                def capture(stones):
                    values=orig(stones);captured.extend(values);return values
                u.engine.get_embeddings=capture
                t=time.perf_counter()
                try:packet=u.query("test",q,history=h,wide=True)
                finally:u.engine.get_embeddings=orig
                if not captured or captured[0] is None or packet["status"]=="partial":raise RuntimeError(str(packet["errors"]))
                qv=norm(captured[0]);scores={}
                for rows in packet["wide_locations"].values():
                    for r in rows:
                        i=refs[r["location"]+":"+str(r["row_id"])]
                        scores[i]=float(qv@vectors[i])
                episode=packet["conversation_evidence"]["episode_matches"]
                for hit in episode["semantic"]:
                    i=refs["message:"+json.dumps([hit["conversation_id"],hit["message_id"]],separators=(",",":"))]
                    scores[i]=float(hit["semantic_score"])
                exact=[i for i in scores if literals(q)&literals(texts[i])]
                ranked=sorted(scores,key=lambda i:(-scores[i],i));best=scores[ranked[0]] if ranked else -1.;margin=best-scores[ranked[1]] if len(ranked)>1 else 0.
                row=dict(id=key,q=q,expected=expected,forbidden=forbidden,history=h,ranked=ranked,exact=exact,best=best,margin=margin,score_pairs=[(i,scores[i]) for i in ranked],retrieval_ms=(time.perf_counter()-t)*1000)
                if with_selector:
                    # Same retrieved packet, avoid duplicate embedding calls.
                    original_query=u.query
                    u.query=lambda *a,**kw:packet
                    try:r=search(u,"test",q,history=h)
                    finally:u.query=original_query
                    row["always"]={"ids":[refs.get(x["ref"],x["ref"]) for x in r["evidence"]],"selected":[refs.get(x,x) for x in r["selected"]],"status":r["status"],"calls":len(r["trace"]),"extra_ms":r["total_seconds"]*1000,"error":r["error"]}
                results.append(row)
                print(key,"best",round(best,3),"margin",round(margin,3),"top",ranked[:3],"selector",row.get("always",{}).get("ids"),flush=True)
            assert before==u._catalog("test")
            return results
        finally:u.close();del u;gc.collect()

def calibrate(rows):
    # Generic score and gap cutoffs, chosen on calibration only.
    # Bypass only non-historical, top-1 complete, exact evidence set, no forbidden refs.
    candidates=[]
    for t in [i/100 for i in range(30,96,2)]:
        for m in [i/100 for i in range(2,41,2)]:
            passed=[r for r in rows if not r["history"] and r["best"]>=t and r["margin"]>=m and r["ranked"]]
            bad=sum(set(r["ranked"][:1])!=set(r["expected"]) for r in passed)
            if not bad and len(passed)>=5:candidates.append((len(passed),t,m))
    # Conservative: disable bypass if calibration cannot support it.
    gate=max(candidates,key=lambda v:(v[0],v[1],v[2])) if candidates else (0,2.,2.)
    # Semantic-only cutoff optimizes equal-weight complete-evidence and abstention on calibration.
    def score(t):
        yes=[r for r in rows if r["expected"]];no=[r for r in rows if not r["expected"]]
        return .5*sum(set(r["expected"])<=set(sem(r,t)) for r in yes)/len(yes)+.5*sum(not sem(r,t) for r in no)/len(no)
    cutoff=max([i/100 for i in range(20,96)],key=lambda t:(score(t),t))
    return {"calibration_bypass":gate[0],"gate_score":gate[1],"gate_margin":gate[2],"semantic_cutoff":cutoff}

def sem(r,t):
    if r["best"]<t:return list(r["exact"])
    return list(dict.fromkeys(r["ranked"][:3]+r["exact"]))
def apply(rows,settings):
    for r in rows:
        r["semantic"]={"ids":sem(r,settings["semantic_cutoff"]),"calls":0,"extra_ms":0.}
        bypass=not r["history"] and r["best"]>=settings["gate_score"] and r["margin"]>=settings["gate_margin"] and bool(r["ranked"])
        r["bypass"]=bypass
        r["adaptive"]={"ids":r["ranked"][:1],"calls":0,"extra_ms":0.,"status":"unverified_candidates"} if bypass else dict(r["always"])
    return rows
def metrics(rows,m):
    yes=[r for r in rows if r["expected"]];no=[r for r in rows if not r["expected"]]
    def got(r):return set(r[m]["ids"])
    return {"answerable":len(yes),"hit":sum(bool(got(r)&set(r["expected"])) for r in yes),"complete":sum(set(r["expected"])<=got(r) for r in yes),"exact":sum(got(r)==set(r["expected"]) for r in yes),"unknown":len(no),"abstain":sum(not got(r) for r in no),"forbidden":sum(bool(got(r)&set(r["forbidden"])) for r in rows),"calls":sum(r[m]["calls"] for r in rows),"median_ms":round(statistics.median(r["retrieval_ms"]+r[m]["extra_ms"] for r in rows),2),"mean_ms":round(statistics.mean(r["retrieval_ms"]+r[m]["extra_ms"] for r in rows),2)}
if __name__=="__main__":
    dest=Path(sys.argv[1]);assert not dest.exists();start=time.perf_counter()
    calibration=prepare(independent)+prepare(previous)
    settings=calibrate(calibration);print("CALIBRATION",settings,flush=True)
    # Checkpoint calibration before running new questions.
    out={"calibration":calibration,"settings":settings}
    dest.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
    rows=apply(prepare(holdout,True),settings)
    out["holdout"]=rows;out["metrics"]={m:metrics(rows,m) for m in ["semantic","always","adaptive"]}
    out["bypass"]={"total":sum(r["bypass"] for r in rows),"wrong":sum(r["bypass"] and set(r["ranked"][:1])!=set(r["expected"]) for r in rows)}
    out["seconds"]=round(time.perf_counter()-start,2)
    dest.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
    print("FINAL",json.dumps({"settings":settings,"metrics":out["metrics"],"bypass":out["bypass"],"seconds":out["seconds"]}),flush=True)
