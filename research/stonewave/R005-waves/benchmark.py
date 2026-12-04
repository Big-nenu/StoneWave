"""Frozen comparison, actual original SW query vs exploratory waves. Synthetic data only."""
import gc, json, math, re, sqlite3, sys, tempfile, time, shutil, statistics, unicodedata, subprocess
from pathlib import Path
from collections import defaultdict
import numpy as np
from corpus import ROWS, LINKS, QUESTIONS
ROOT=Path(__file__).resolve().parents[3]/"StoneWave"
sys.path.insert(0,str(ROOT))
import mem_engine as sw
from llm import Embedder

MODEL="embeddinggemma-2:270m"
IDS=[r[0] for r in ROWS]; POS={v:i for i,v in enumerate(IDS)}
DATA={i:(level,text,e) for i,level,text,e in ROWS}
STOP=set("que cual cuales como cuando donde el la los las de del un una se en y o a por para al es esta tiene era usa utiliza con su sus te me nos lo".split())
def tokens(s):
    s="".join(c for c in unicodedata.normalize("NFKD",s.casefold()) if not unicodedata.combining(c))
    return [t for t in re.findall(r"[a-z0-9]+",s) if t not in STOP and len(t)>1]
def norm(x):
    return x/np.maximum(np.linalg.norm(x,axis=-1,keepdims=True),1e-12)
def ordered(scores,allowed,threshold=-1,limit=8):
    return sorted([(i,float(scores[POS[i]])) for i in allowed if scores[POS[i]]>=threshold],key=lambda x:(-x[1],x[0]))[:limit]
def rrf(waves):
    scores=defaultdict(float)
    for weight,rank in waves:
        for k,(i,_) in enumerate(rank,1):scores[i]+=weight/(10+k)
    return scores
def ranked(score,limit=3):
    return sorted(score,key=lambda i:(-score[i],i))[:limit]

def run():
    started=time.perf_counter()
    embed=Embedder(model=MODEL)
    docs=embed.docs([r[2] for r in ROWS])
    if not all(v is not None and len(v)==768 for v in docs):raise RuntimeError("Incomplete document embeddings")
    x=np.asarray(docs,dtype=np.float32)
    mu=x[:40].mean(axis=0)*40/(40+sw.CENTER_PRIOR)
    raw=norm(x);center=norm(x-mu)
    base=Path(tempfile.mkdtemp(prefix="sw_waves_"))
    try:
        db=base/"seed.db";e=sw.StoneWaveEngine(db_path=str(db),embedder=embed)
        with sqlite3.connect(db) as c:
            # Insert exact records: isolates retrieval from SW's duplicate consolidation.
            for j,(i,level,text,energy) in enumerate(ROWS,1):
                v=json.dumps(docs[j-1])
                if level=="A":c.execute("INSERT INTO facts(id,namespace,content,energy,embedding,last_used,pinned,created_at,source) VALUES(?,?,?,?,?,?,?,?,?)",(j,"test",text,energy,v,1,0,1,i))
                elif level=="B":c.execute("INSERT INTO archived_facts(id,namespace,content,energy,embedding,reason,original_fact_id,created_at,source) VALUES(?,?,?,?,?,?,?,?,?)",(j,"test",text,energy,v,"desuso",j,1,i))
                elif level=="T":c.execute("INSERT INTO trash(id,namespace,content,energy,embedding,reason,deleted_at) VALUES(?,?,?,?,?,?,?)",(j,"test",text,energy,v,"reemplazado",1))
            for a,b in LINKS:
                c.execute("INSERT INTO links VALUES(?,?,?,?)",(POS[a]+1,POS[b]+1,.7,"relacionado"))
        c.close();e.close();gc.collect()
        adj=defaultdict(set)
        for a,b in LINKS:adj[a].add(b);adj[b].add(a)
        with sqlite3.connect(":memory:") as fts:
            fts.execute("CREATE VIRTUAL TABLE corpus USING fts5(id UNINDEXED, body, tokenize='unicode61 remove_diacritics 2')")
            fts.executemany("INSERT INTO corpus VALUES (?,?)",[(i,t) for i,_,t,_ in ROWS])
            def lexical(q,allowed):
                words=list(dict.fromkeys(tokens(q)))
                if not words:return []
                matches=fts.execute("SELECT id,bm25(corpus) FROM corpus WHERE corpus MATCH ? ORDER BY bm25(corpus)",(" OR ".join('"'+w+'"' for w in words),)).fetchall()
                return [(i,-s) for i,s in matches if i in allowed][:8]
            active={i for i,l,_,_ in ROWS if l=="A"}
            answers=[];text_to_id={r[2]:r[0] for r in ROWS}
            # Compute actual original query and all variants using shared real query embeddings.
            # Engine query runs on independent copy per question (no energy/revival carryover).
            for key,q,expected,forbidden in QUESTIONS:
                path=base/(key+".db");shutil.copy2(db,path)
                orig=sw.StoneWaveEngine(db_path=str(path),embedder=embed)
                stones=orig._make_stones(q)
                # Same question embeddings for all variants, including original query.
                t0=time.perf_counter();vecs=embed.queries(stones);embed_ms=(time.perf_counter()-t0)*1000
                if not all(v is not None for v in vecs):raise RuntimeError("Query embedding failure")
                orig.get_embeddings=lambda _:vecs
                t=time.perf_counter();o=orig.query(q,"test");oms=(time.perf_counter()-t)*1000
                original=[text_to_id[r[3]] for r in o] if isinstance(o,list) else []
                orig.close();del orig;gc.collect()
                raw_scores=raw@norm(np.asarray(vecs[0],dtype=np.float32))
                sem=center@norm(np.asarray(vecs[0],dtype=np.float32)-mu)
                # Thresholds are exploratory, not calibrated confidence.
                t=time.perf_counter()
                s=ordered(raw_scores,active,.0,3);raw_ms=(time.perf_counter()-t)*1000
                t=time.perf_counter()
                c=ordered(sem,active,sw.MIN_SIM,3);center_ms=(time.perf_counter()-t)*1000
                t=time.perf_counter()
                h=rrf([(1,ordered(sem,active,sw.MIN_SIM)),(0.65,lexical(q,active))])
                hybrid=ranked(h);hybrid_ms=(time.perf_counter()-t)*1000
                def propagate(scores,allowed):
                    # Two bounded spreading-activation hops, no overwriting sources.
                    final=dict(scores);front=dict(sorted(scores.items(),key=lambda z:-z[1])[:3])
                    for _ in range(2):
                        nxt=defaultdict(float)
                        for i,v in front.items():
                            near=adj[i]&allowed
                            for n in near:nxt[n]+=.35*v/max(1,len(near))
                        for i,v in nxt.items():final[i]=final.get(i,0)+v
                        front=nxt
                    return final
                t=time.perf_counter();graph=ranked(propagate(h,active));graph_ms=(time.perf_counter()-t)*1000
                t=time.perf_counter()
                past=bool(re.search(r"\b(antes|anterior|antigu[oa]|era|usaba|utilizaba|originalmente|estaba)\b",q.lower()))
                def wave(levels,expanded):
                    allowed={i for i,l,_,_ in ROWS if l in levels}
                    w=[(1,ordered(sem,allowed,.18)),(.65,lexical(q,allowed))]
                    if expanded:
                        for v in vecs[1:]:
                            w.append((.18,ordered(center@norm(np.asarray(v,dtype=np.float32)-mu),allowed,.20)))
                    score=rrf(w)
                    # Exact identifier, URL, and filename hits remain independently valuable.
                    for i in allowed:
                        ids=re.findall(r"https?://\S+|\b[A-Z]{2,}-\d+\b|\b[\w-]+(?:\.[\w-]+){2,}\b",DATA[i][1])
                        if any(s.casefold() in q.casefold() for s in ids):score[i]+=.2
                    return propagate(score,allowed),allowed
                # Adaptive expansion based on centered score and margin; not oracle query labels.
                a=ordered(sem,active,-1,2);strong=bool(a and a[0][1]>=.40 and (len(a)==1 or a[0][1]-a[1][1]>=.09))
                expanded=not strong
                levels=["A"];sc,allowed=wave(levels,expanded)
                # History intent expands to archives and trash; normal lookup excludes trash.
                # Weak active evidence explores basement and conversation journal.
                if past or not strong:
                    levels+=["B","E"];sc,allowed=wave(levels,expanded)
                if past:
                    levels+=["T"];sc,allowed=wave(levels,expanded)
                # Gate on absolute similarity or exact identifier rather than fusion rank alone.
                selected=[]
                for i in ranked(sc,8):
                    literal=any(w in tokens(DATA[i][1]) for w in tokens(q))
                    if sem[POS[i]]>=.29 or (sem[POS[i]]>=.22 and literal) or sc[i]>.19:
                        selected.append(i)
                adaptive=selected[:3];adapt_ms=(time.perf_counter()-t)*1000
                results={"semantic_raw":[i for i,_ in s],"semantic_centered":[i for i,_ in c],"original":original,"hybrid":hybrid,"hybrid_graph":graph,"adaptive":adaptive}
                row={"id":key,"query":q,"expected":expected,"forbidden":forbidden,"results":results,"adaptive_levels":levels,"expanded":expanded,"stones":len(stones),"embedding_ms":round(embed_ms,3),"rank_ms":{"semantic_raw":raw_ms,"semantic_centered":center_ms,"original":oms,"hybrid":hybrid_ms,"hybrid_graph":graph_ms,"adaptive":adapt_ms}}
                answers.append(row)
                print(key,json.dumps(results,ensure_ascii=True),flush=True)
        def metrics(rows,method):
            yes=[r for r in rows if r["expected"]];no=[r for r in rows if not r["expected"]]
            return {"queries":len(rows),"answerable":len(yes),"top1":sum(bool(r["results"][method]) and r["results"][method][0] in r["expected"] for r in yes),"top3":sum(bool(set(r["expected"])&set(r["results"][method])) for r in yes),"all_required":sum(set(r["expected"])<=set(r["results"][method]) for r in yes),"forbidden_top1":sum(bool(r["results"][method]) and r["results"][method][0] in r["forbidden"] for r in rows),"abstain":sum(not r["results"][method] for r in no),"unanswerable":len(no),"median_rank_ms":round(statistics.median(r["rank_ms"][method] for r in rows),3)}
        groups={"all":answers,"active":answers[:20],"basement":answers[20:24],"history":answers[24:27],"conversation":answers[27:30],"unknown":answers[30:]}
        report={"model":MODEL,"original_commit":subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True).strip(),"corpus_size":len(ROWS),"queries":answers,"metrics":{g:{m:metrics(rows,m) for m in answers[0]["results"]} for g,rows in groups.items()},"total_seconds":round(time.perf_counter()-started,2),"limits":["Synthetic corpus and curated links, exploratory thresholds, no held-out tuning, no generated answers scored.","Ranking times exclude cached common embeddings; original includes SQLite reads and writes; variants in memory.","Adaptive uses heuristic historical cues, no independent semantic validity judge. History and conversation access differs by method."]}
        return report
    finally:shutil.rmtree(base,ignore_errors=True)
if __name__=="__main__":
    report=run()
    with Path(sys.argv[1]).open("x",encoding="utf-8") as f:json.dump(report,f,ensure_ascii=False,indent=2)
    print(json.dumps(report["metrics"],ensure_ascii=True),flush=True)
    print("DONE",report["total_seconds"],flush=True)
