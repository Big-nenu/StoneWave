"""Real EmbeddingGemma + original SW wave ranking + catalog routing, isolated DBs."""
import json,sqlite3,time,tempfile,gc,sys,statistics,re,shutil
from pathlib import Path
from contextlib import closing
import numpy as np
from benchmark import sw,Embedder,MODEL,tokens
from catalog import Catalog,install,key
from librarian import retrieve,metrics,HIST,SOURCE,folded
import corpus as previous
import librarian_corpus as independent

def run_group(corpus):
    embed=Embedder(model=MODEL);docs=embed.docs([r[2] for r in corpus.ROWS])
    if not all(v is not None for v in docs):raise RuntimeError("Missing document embeddings")
    root=Path(tempfile.mkdtemp(prefix="sw_catalog_real_"));db=str(root/"fixture.db")
    engine=sw.StoneWaveEngine(db_path=db,embedder=embed);install(db)
    ids={i+1:r[0] for i,r in enumerate(corpus.ROWS)};rev={v:k for k,v in ids.items()};data={r[0]:r for r in corpus.ROWS}
    rows=[];parity=[]
    try:
        with closing(sqlite3.connect(db)) as c:
            for j,(i,level,t,e) in enumerate(corpus.ROWS,1):
                v=json.dumps(docs[j-1])
                if level=="A":c.execute("INSERT INTO facts(id,namespace,content,energy,embedding,last_used,pinned,created_at,source) VALUES(?,?,?,?,?,?,?,?,?)",(j,"test",t,e,v,1,0,1,i))
                elif level=="B":c.execute("INSERT INTO archived_facts(id,namespace,content,energy,embedding,reason,original_fact_id,created_at,source) VALUES(?,?,?,?,?,?,?,?,?)",(j,"test",t,e,v,"desuso",j,1,i))
                elif level=="T":c.execute("INSERT INTO trash(id,namespace,content,energy,embedding,reason,deleted_at) VALUES(?,?,?,?,?,?,?)",(j,"test",t,e,v,"reemplazado",1))
                else:c.execute("INSERT INTO experimental_episode_refs VALUES(?,?,?,?,?)",(j,"test",t,v,i))
            for a,b in corpus.LINKS:c.execute("INSERT INTO links VALUES(?,?,?,?)",(rev[a],rev[b],.7,"relacionado"))
            c.commit()
        cat=Catalog(db,"test",embed.scheme)
        # FTS for this fixture only, no persistent duplicated content.
        with closing(sqlite3.connect(":memory:")) as fts:
            fts.execute("CREATE VIRTUAL TABLE docs USING fts5(id UNINDEXED,body,tokenize='unicode61 remove_diacritics 2')")
            fts.executemany("INSERT INTO docs VALUES(?,?)",[(r[0],r[2]) for r in corpus.ROWS])
            for qid,q,expected,forbidden in corpus.QUESTIONS:
                t=time.perf_counter();stones=engine._make_stones(q);vectors=embed.queries(stones)
                if not all(v is not None for v in vectors):raise RuntimeError("Missing query embeddings")
                embed_s=time.perf_counter()-t;t=time.perf_counter()
                scores=cat.score(vectors)
                past=bool(re.search(HIST,folded(q)));source=bool(re.search(SOURCE,folded(q)))
                words=list(dict.fromkeys(tokens(q)))
                lex=[i for i, in fts.execute("SELECT id FROM docs WHERE docs MATCH ? ORDER BY bm25(docs)",(" OR ".join('"'+w+'"' for w in words),))] if words else []
                literal=[ids[j] for _,j in cat.literal(q,past)]
                eligible=["A","B","E"]+(["T"] if past else [])
                pools={};signal={};ranked_original={}
                # A/B use original wave ranking, but global catalog produces the wave input.
                for level in eligible:
                    wave=cat.waves(scores,level,past)
                    if level in ("A","B"):
                        table="facts" if level=="A" else "archived_facts"
                        reference=engine._throw(vectors,"test",table)
                        same=all([a for a,_ in x]==[a for a,_ in y] and all(abs(u-v)<2e-5 for (_,u),(_,v) in zip(x,y)) for x,y in zip(wave,reference))
                        actual=engine._rank(wave,"test",table,use_links=(level=="A"))
                        control=engine._rank(reference,"test",table,use_links=(level=="A"))
                        parity.append(dict(query=qid,level=level,waves=same,rank=[x[1] for x in actual]==[x[1] for x in control]))
                        ranked_original[level]=[ids[x[1]] for x in actual]
                    else:ranked_original[level]=[]
                    loc=[i for i,r in enumerate(cat.valid) if r["location"]==level and r["state"] not in ("forgotten","contradicted")]
                    order=sorted(loc,key=lambda i:(-scores[0,i],cat.valid[i]["row_id"]))
                    direct=[ids[cat.valid[i]["row_id"]] for i in order[:6 if level=="A" else 2]]
                    # Retain direct results before original rank, so extra waves cannot displace an exact hit.
                    chosen=direct+ranked_original[level]+[i for i in lex if data[i][1]==level][:4 if level=="A" else 1]+[i for i in literal if data[i][1]==level]
                    pools[level]=list(dict.fromkeys(chosen))
                    best=float(scores[0,order[0]]) if order else -1
                    signal[level]=best+(.55 if any(data[i][1]==level for i in literal) else 0)+(.08 if level=="A" else 0)+(.12 if level=="T" and past else 0)+(.18 if level=="E" and source else 0)
                rank_s=time.perf_counter()-t
                case=dict(key=qid,q=q,expected=expected,forbidden=forbidden,past=past,source=source,pools=pools,signal=signal)
                result=retrieve(case,data,"indexed")
                row={**case,"methods":{"catalog_waves":result},"literal_evidence":literal,"original_rank":ranked_original,"stones":len(stones),"embedding_seconds":round(embed_s,4),"catalog_and_rank_seconds":round(rank_s,4)}
                rows.append(row)
                print(qid,json.dumps({"selected":result["ids"],"literal":literal,"expected":expected,"locations":result["levels"],"calls":result["calls"]}),flush=True)
        m=metrics(rows,"catalog_waves");yes=[r for r in rows if r["expected"]]
        m["literal_packet_hit"]=sum(bool(set(r["expected"])&(set(r["methods"]["catalog_waves"]["ids"])|set(r["literal_evidence"]))) for r in yes)
        m["literal_packet_complete"]=sum(set(r["expected"])<=set(r["methods"]["catalog_waves"]["ids"])|set(r["literal_evidence"]) for r in yes)
        m["parity_waves"]=sum(r["waves"] for r in parity);m["parity_rank"]=sum(r["rank"] for r in parity);m["parity_total"]=len(parity)
        m["median_embedding_ms"]=round(statistics.median(r["embedding_seconds"] for r in rows)*1000,2)
        return {"rows":rows,"parity":parity,"metrics":m}
    finally:
        engine.close();del engine;gc.collect();shutil.rmtree(root,ignore_errors=True)
if __name__=="__main__":
    dest=Path(sys.argv[1]);assert not dest.exists()
    start=time.perf_counter();out={}
    for name,c in [("independent",independent),("previous",previous)]:
        out[name]=run_group(c);dest.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
        print("GROUP",name,json.dumps(out[name]["metrics"]),flush=True)
    out["total_seconds"]=round(time.perf_counter()-start,2);dest.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
    print("DONE",out["total_seconds"],flush=True)
