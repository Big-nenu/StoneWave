"""Real local embedding benchmark on actual unified stores; no LLM selection."""
import json,sys,time,statistics,sqlite3,tempfile,gc,re
from pathlib import Path
from contextlib import closing
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.append(str(ROOT.parent/"Research"/"stonewave"/"R005-waves"))
from unified_memory import UnifiedMemory
from llm import Embedder
from bench_unified_librarian import HIST
import corpus as previous
import librarian_corpus as independent
import adaptive_corpus as adaptive
import retrieval_ablation_corpus as fresh

def run(corpus,scale=False):
    with tempfile.TemporaryDirectory(prefix="sw_semantic_integrated_") as d:
        embed=Embedder(model="embeddinggemma-2:270m");u=UnifiedMemory(Path(d)/"facts.db",Path(d)/"episodes.db",embedder=embed)
        try:
            facts=[r for r in corpus.ROWS if r[1]!="E"];vec=embed.docs([r[2] for r in facts]);assert all(v is not None for v in vec)
            ids={};refs={}
            with closing(sqlite3.connect(u.db)) as c:
                for j,((i,loc,t,energy),v) in enumerate(zip(facts,vec),1):
                    ids[i]=j;v=json.dumps(v)
                    if loc=="A":
                        c.execute("INSERT INTO facts(id,namespace,content,energy,embedding,last_used,pinned,created_at,source) VALUES(?,?,?,?,?,?,?,?,?)",(j,"test",t,energy,v,1,0,1,i));refs[f"library:{j}"]=i
                    elif loc=="B":
                        c.execute("INSERT INTO archived_facts(id,namespace,content,energy,embedding,reason,original_fact_id,created_at,source) VALUES(?,?,?,?,?,?,?,?,?)",(j,"test",t,energy,v,"desuso",j,1,i));refs[f"basement:{j}"]=i
                    else:
                        c.execute("INSERT INTO trash(id,namespace,content,energy,embedding,reason,deleted_at) VALUES(?,?,?,?,?,?,?)",(j,"test",t,energy,v,"reemplazado",1));refs[f"trash:{j}"]=i
                for a,b in corpus.LINKS:c.execute("INSERT INTO links VALUES(?,?,?,?)",(ids[a],ids[b],.7,"relacionado"))
                if scale:
                    # 5000 total facts: repeated real unrelated document embeddings, not 5000 unique inferences.
                    texts=[f"Ficha de logistica de una planta industrial numero {i}: recepcion de palets, etiquetado de cajas y mantenimiento de estanterias." for i in range(32)]
                    vectors=embed.docs(texts);assert all(v is not None for v in vectors);vv=[json.dumps(v) for v in vectors]
                    for j in range(5000-len(facts)):
                        k=j%len(texts);c.execute("INSERT INTO facts(namespace,content,energy,embedding,last_used,pinned,created_at,source) VALUES(?,?,?,?,?,?,?,?)",("test",texts[k],.5,vv[k],1,0,1,f"distractor-{j}"))
                c.commit()
            for i,loc,t,_ in corpus.ROWS:
                if loc=="E":u.record("test","chat-"+i,[{"message_id":"1","role":"user","content":t}]);refs["message:"+json.dumps(["chat-"+i,"1"],separators=(",",":"))]=i
            index=u.index("test");assert not index["error"]
            before=u._catalog("test");out=[]
            questions=corpus.QUESTIONS if not scale else [r for r in corpus.QUESTIONS if r[0] in {"w01","w09","w12","w15","w18","w21"}]
            # Compare rebuilt and cached on identical queries; warm both historical modes.
            for h in (False,True):u.retrieve_semantic("test",questions[0][1],history=h)
            for key,q,expected,forbidden in questions:
                history=bool(re.search(HIST,q.lower()))
                cold=u.retrieve_semantic("test",q,history=history,cached=False)
                r=u.retrieve_semantic("test",q,history=history);assert r["embedding_calls"]==1 and not r["errors"],r["errors"]
                assert r["profile"]["cache_hit"] and not cold["profile"]["cache_hit"]
                parity=all(r[k]==cold[k] for k in ("semantic_refs","historical_refs","lexical_fact_refs","historical_lexical_refs","lexical_message_refs","literal_refs","explicit_refs","related"))
                assert parity,(key,r,cold)
                def translate(values):return [refs.get(v,v) for v in values]
                primary=translate(r["semantic_refs"]);past=translate(r["historical_refs"])
                # History is explicitly separate; choose historical arm for scoring only
                # when expected IDs are retired (diagnostic oracle, not runtime selection).
                top=(past if expected and all(i.startswith("t") for i in expected) else primary)[:3]
                pool=translate([v["ref"] for v in r["evidence"]])
                row=dict(id=key,question=q,expected=expected,forbidden=forbidden,primary=primary,historical=past,top3_diagnostic=top,pool=pool,ms=r["elapsed_ms"],count=len(pool),history=history,cold_ms=cold["elapsed_ms"],profile=r["profile"],cold_profile=cold["profile"],parity=parity)
                out.append(row);print(key,"pool",len(pool),"complete",set(expected)<=set(pool),"cold",cold["elapsed_ms"],"warm",r["elapsed_ms"],flush=True)
            assert before==u._catalog("test")
            return out
        finally:u.close();del u;gc.collect()
def metrics(rows):
    yes=[r for r in rows if r["expected"]];no=[r for r in rows if not r["expected"]]
    return dict(queries=len(rows),answerable=len(yes),top3_diagnostic_complete=sum(set(r["expected"])<=set(r["top3_diagnostic"]) for r in yes),candidate_hit=sum(bool(set(r["expected"])&set(r["pool"])) for r in yes),candidate_complete=sum(set(r["expected"])<=set(r["pool"]) for r in yes),forbidden_in_pool=sum(bool(set(r["forbidden"])&set(r["pool"])) for r in rows),unknown=len(no),empty_unknown=sum(not r["pool"] for r in no),median_ms=round(statistics.median(r["ms"] for r in rows),2),median_candidates=statistics.median(r["count"] for r in rows),max_candidates=max(r["count"] for r in rows),cold_median_ms=round(statistics.median(r["cold_ms"] for r in rows),2),parity=sum(r["parity"] for r in rows),cold_profile_median={k:round(statistics.median(r["cold_profile"][k] for r in rows),2) for k in ("catalog_load_ms","vector_prepare_ms","fts_build_ms","vector_search_ms","lexical_search_ms","embedding_ms","episode_ms")},warm_profile_median={k:round(statistics.median(r["profile"][k] for r in rows),2) for k in ("vector_search_ms","lexical_search_ms","embedding_ms","episode_ms")})
if __name__=="__main__":
    dest=Path(sys.argv[1]);assert not dest.exists();out={}
    for name,c in [("previous",previous),("independent",independent),("adaptive",adaptive),("fresh",fresh)]:
        rows=run(c);out[name]={"rows":rows,"metrics":metrics(rows)};dest.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
        print("GROUP",name,out[name]["metrics"],flush=True)
    allrows=[r for v in out.values() for r in v["rows"]];out["all"]=metrics(allrows)
    rows=run(fresh,scale=True);out["scale_5000"]={"rows":rows,"metrics":metrics(rows)}
    dest.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8");print("FINAL",out["all"],"SCALE",out["scale_5000"]["metrics"],flush=True)
