"""Matched retrieval ablation. Real SW ranker, same eligible records, same top-3 budget.
Flat temporary fact table for original ranker isolates algorithm, not storage lifecycle.
Hindsight-inspired arms, not Hindsight server or temporal arm. No generative model.
"""
import sys,json,time,statistics,sqlite3,tempfile,gc,re,unicodedata
from collections import defaultdict
from contextlib import closing
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.append(str(ROOT.parent/"Research"/"stonewave"/"R005-waves"))
import mem_engine as sw
from llm import Embedder
from bench_cross_encoder import load_model
from bench_unified_librarian import HIST
import corpus as previous
import librarian_corpus as independent
import adaptive_corpus as adaptive
import retrieval_ablation_corpus as fresh
STOP=set("que cual cuales como cuando donde el la los las de del un una se en y o a por para al es esta tiene era usa utiliza con su sus te me nos lo".split())
def tokens(s):
    s="".join(c for c in unicodedata.normalize("NFKD",s.casefold()) if not unicodedata.combining(c))
    return list(dict.fromkeys(t for t in re.findall(r"[^\W_]+",s) if t not in STOP and len(t)>1))
def norm(x):
    return x/np.maximum(np.linalg.norm(x,axis=-1,keepdims=True),1e-12)
def ordered(scores,allowed,cap=12):
    return sorted(allowed,key=lambda i:(-scores[i],i))[:cap]
def rrf(*ranks):
    out=defaultdict(float)
    for rank in ranks:
        for k,i in enumerate(rank,1):out[i]+=1/(60+k)
    return dict(out)
def rankdict(scores,cap=12):
    return sorted(scores,key=lambda i:(-scores[i],i))[:cap]
def run(corpus,predict):
    embed=Embedder(model="embeddinggemma-2:270m")
    ids=[i for i,*_ in corpus.ROWS];pos={i:j for j,i in enumerate(ids)}
    data={i:(l,t,e) for i,l,t,e in corpus.ROWS}
    docs=embed.docs([data[i][1] for i in ids]);assert all(v is not None for v in docs)
    x=np.asarray(docs,dtype=np.float32);raw=norm(x);active=np.asarray([pos[i] for i in ids if data[i][0]=="A"]);mu=x[active].mean(axis=0)*len(active)/(len(active)+sw.CENTER_PRIOR);center=norm(x-mu)
    adj=defaultdict(set)
    for a,b in corpus.LINKS:adj[a].add(b);adj[b].add(a)
    with tempfile.TemporaryDirectory(prefix="sw_ablation_") as d:
        engine=sw.StoneWaveEngine(db_path=str(Path(d)/"flat.db"),embedder=embed)
        try:
            with closing(sqlite3.connect(engine.db_path)) as c:
                for j,i in enumerate(ids,1):
                    l,t,e=data[i]
                    c.execute("INSERT INTO facts(id,namespace,content,energy,embedding,last_used,pinned,created_at,source) VALUES(?,?,?,?,?,?,?,?,?)",(j,"test",t,e,json.dumps(docs[j-1]),1,0,1,i))
                for a,b in corpus.LINKS:c.execute("INSERT INTO links VALUES(?,?,?,?)",(pos[a]+1,pos[b]+1,.7,"relacionado"))
                c.commit()
            with closing(sqlite3.connect(":memory:")) as fts:
                fts.execute("CREATE VIRTUAL TABLE docs USING fts5(id UNINDEXED,body,tokenize='unicode61 remove_diacritics 2')")
                fts.executemany("INSERT INTO docs VALUES(?,?)",[(i,data[i][1]) for i in ids])
                out=[]
                for key,q,expected,forbidden in corpus.QUESTIONS:
                    history=bool(re.search(HIST,q.lower()))
                    allowed={i for i in ids if data[i][0]!="T" or history}
                    assert set(expected)<=allowed,(key,expected)
                    stones=engine._make_stones(q)
                    t=time.perf_counter();single=embed.queries([q]);single_ms=(time.perf_counter()-t)*1000
                    t=time.perf_counter();multi=embed.queries(stones);multi_ms=(time.perf_counter()-t)*1000
                    assert all(v is not None for v in single+multi)
                    assert np.allclose(single[0],multi[0],atol=2e-4)
                    t=time.perf_counter()
                    qv=np.asarray(multi,dtype=np.float32)
                    rs=dict(zip(ids,raw@norm(qv[0])));cs=dict(zip(ids,center@norm(qv[0]-mu)))
                    base_ms=(time.perf_counter()-t)*1000
                    results={};pools={};timings={}
                    def record(name,pool,ms,top=None):
                        pools[name]=list(pool);results[name]=list(pool[:3] if top is None else top);timings[name]=round(ms,4)
                    t=time.perf_counter();sem=ordered(rs,allowed);record("cosine",sem,single_ms+base_ms+(time.perf_counter()-t)*1000)
                    t=time.perf_counter();cent=ordered(cs,allowed);record("centered",cent,single_ms+base_ms+(time.perf_counter()-t)*1000)
                    t=time.perf_counter();words=tokens(q);lex=[i for i,s in fts.execute("SELECT id,bm25(docs) FROM docs WHERE docs MATCH ? ORDER BY bm25(docs),id",(" OR ".join('"'+w+'"' for w in words),)) if i in allowed][:12] if words else []
                    lex_ms=(time.perf_counter()-t)*1000
                    record("bm25",lex,lex_ms)
                    t=time.perf_counter();hybrid=rankdict(rrf(sem,lex));fusion_ms=(time.perf_counter()-t)*1000;record("hybrid",hybrid,single_ms+base_ms+lex_ms+fusion_ms)
                    t=time.perf_counter()
                    # Two-hop bounded spreading activation as separate retrieval arm.
                    front={i:1/(j+1) for j,i in enumerate(hybrid[:5])};g=defaultdict(float)
                    for _ in range(2):
                        nxt=defaultdict(float)
                        for i,v in front.items():
                            near=adj[i]&allowed
                            for n in near:nxt[n]+=.5*v/max(1,len(near))
                        for i,v in nxt.items():g[i]+=v
                        front=nxt
                    graph=rankdict(g);hg=rankdict(rrf(sem,lex,graph));graph_ms=(time.perf_counter()-t)*1000
                    record("hybrid_graph",hg,single_ms+base_ms+lex_ms+fusion_ms+graph_ms)
                    t=time.perf_counter();sv=norm(qv-mu)@center.T
                    waves=[]
                    for row in sv:
                        scores=dict(zip(ids,row));rank=ordered(scores,allowed,sw.WAVE_SIZE)
                        waves.append([(pos[i]+1,float(scores[i])) for i in rank if scores[i]>=sw.WAVE_MIN_SIM])
                    wave_ms=(time.perf_counter()-t)*1000
                    # Actual original _rank, identical storage, weights, associations and energy.
                    for name,ws,emb_ms in [("one_stone",waves[:1],single_ms),("multi_stone",waves,multi_ms)]:
                        t=time.perf_counter();r=engine._rank(ws,"test","facts",use_links=True)
                        top=[ids[i-1] for _,i,_,_ in r if ids[i-1] in allowed]
                        score=defaultdict(float)
                        for j,w in enumerate(ws):
                            for i,s in w:score[ids[i-1]]+=s*(1 if j==0 else sw.ANGLE_WEIGHT)
                        pool=list(dict.fromkeys(top+rankdict(score)))[:12]
                        record(name,pool,emb_ms+wave_ms+(time.perf_counter()-t)*1000,top)
                    # Same reranker and candidate cap. No labels, no state-specific oracle.
                    for name,source in [("semantic_rerank","cosine"),("hybrid_rerank","hybrid"),("graph_rerank","hybrid_graph"),("waves_rerank","multi_stone")]:
                        pool=pools[source];t=time.perf_counter();logits=predict(q,[data[i][1] for i in pool]);rank=[i for i,s in sorted(zip(pool,logits),key=lambda z:(-z[1],z[0]))];extra=(time.perf_counter()-t)*1000
                        record(name,rank,timings[source]+extra)
                    out.append(dict(id=key,question=q,expected=expected,forbidden=forbidden,history=history,stones=len(stones),results=results,pools=pools,ms=timings,single_embed_ms=single_ms,multi_embed_ms=multi_ms))
                    print(key,"one",results["one_stone"],"multi",results["multi_stone"],"hybrid",results["hybrid"],"rerank",results["hybrid_rerank"],flush=True)
                return out
        finally:engine.close();del engine;gc.collect()
def metrics(rows,name):
    yes=[r for r in rows if r["expected"]];no=[r for r in rows if not r["expected"]]
    def got(r):return set(r["results"][name])
    return dict(answerable=len(yes),top1=sum(bool(r["results"][name]) and r["results"][name][0] in r["expected"] for r in yes),hit3=sum(bool(got(r)&set(r["expected"])) for r in yes),complete3=sum(set(r["expected"])<=got(r) for r in yes),pool_complete=sum(set(r["expected"])<=set(r["pools"][name]) for r in yes),forbidden3=sum(bool(got(r)&set(r["forbidden"])) for r in rows),forbidden1=sum(bool(r["results"][name]) and r["results"][name][0] in r["forbidden"] for r in rows),unknown=len(no),empty_unknown=sum(not got(r) for r in no),median_ms=round(statistics.median(r["ms"][name] for r in rows),2))
def report(rows):return {name:metrics(rows,name) for name in rows[0]["results"]}
if __name__=="__main__":
    dest=Path(sys.argv[1]);assert not dest.exists();t=time.perf_counter();predict=load_model();out={}
    for name,c in [("previous",previous),("independent",independent),("adaptive",adaptive),("fresh",fresh)]:
        rows=run(c,predict);out[name]={"rows":rows,"metrics":report(rows)}
        dest.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
        print("GROUP",name,json.dumps(out[name]["metrics"]),flush=True)
    rows=[r for v in out.values() for r in v["rows"]];out["all"]={"metrics":report(rows),"seconds":round(time.perf_counter()-t,2)}
    dest.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8");print("FINAL",json.dumps(out["all"]),flush=True)
