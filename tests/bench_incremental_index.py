"""Real embedding experiment: paired incremental and complete rebuild after mutations."""
import json,sys,time,tempfile,sqlite3,gc,statistics
from pathlib import Path
from contextlib import closing
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from unified_memory import UnifiedMemory
from llm import Embedder
from incremental_fact_index import JOURNAL

def run():
    with tempfile.TemporaryDirectory(prefix="sw_incremental_") as d:
        embed=Embedder(model="embeddinggemma-2:270m")
        u=UnifiedMemory(Path(d)/"facts.db",Path(d)/"episodes.db",embedder=embed,incremental_index=True)
        try:
            texts=["Faro usa PostgreSQL y tiene un manual AX-1234.","El sensor de temperatura de Arena es TMP117.","La aplicacion de Faro usa Rust."]+[f"Ficha de logistica de la planta industrial {i}: palets, cajas y estanterias." for i in range(32)]
            vectors=embed.docs(texts);assert all(v is not None for v in vectors)
            encoded=[json.dumps(v) for v in vectors]
            with closing(sqlite3.connect(u.db)) as c:
                for i in range(5000):
                    k=i if i<3 else 3+(i-3)%32
                    c.execute("INSERT INTO facts(namespace,content,embedding,energy,last_used,pinned,created_at,source) VALUES(?,?,?,?,?,?,?,?)",("p",texts[k],encoded[k],.7,time.time(),1 if i!=1 else 0,100,f"fixture-{i}"))
                c.commit()
            u.record("p","chat",[{"message_id":"1","role":"user","content":"Manual de Faro disponible en https://example.net/faro"}]);assert not u.index("p")["error"]
            cold=u.retrieve_semantic("p","Faro",history=True);warm=u.retrieve_semantic("p","Faro",history=True)
            assert cold["profile"]["refresh_mode"]=="rebuild" and warm["profile"]["refresh_mode"]=="warm"
            rows=[]
            def step(name,mutate,query,check):
                t=time.perf_counter();mutate();write_ms=(time.perf_counter()-t)*1000
                a=u.retrieve_semantic("p",query,history=True);b=u.retrieve_semantic("p",query,history=True,cached=False)
                for k in ("semantic_refs","historical_refs","lexical_fact_refs","historical_lexical_refs","lexical_message_refs","literal_refs","explicit_refs","related"):
                    assert a[k]==b[k],(name,k)
                assert [{k:v for k,v in e.items() if k!="cosine"} for e in a["evidence"]]==[{k:v for k,v in e.items() if k!="cosine"} for e in b["evidence"]]
                assert check(a),name
                row=dict(operation=name,write_ms=write_ms,incremental_ms=a["elapsed_ms"],rebuild_ms=b["elapsed_ms"],profile=a["profile"],rebuild_profile=b["profile"],parity=True)
                rows.append(row);print(name,json.dumps(row),flush=True)
            def sql(query,args=()):
                with closing(sqlite3.connect(u.db)) as c:c.execute(query,args);c.commit()
            def inject():
                u.engine.inject("Faro clave de soporte BX-6543",namespace="p")
            step("insert",inject,"BX-6543",lambda r:any("BX-6543" in x["excerpt"] for x in r["evidence"]))
            # Update via legacy lifecycle, including retired history.
            def update():assert u.engine.update_memory(1,"Faro usa MariaDB y manual AZ-5678","p")["status"]=="updated"
            step("correction",update,"AZ-5678",lambda r:any(x["state"]=="active" and "AZ-5678" in x["excerpt"] for x in r["evidence"]))
            step("history",lambda:sql("UPDATE facts SET energy=.9 WHERE id=1"),"AX-1234",lambda r:any(x["state"]=="retired" and "AX-1234" in x["excerpt"] for x in r["evidence"]))
            def archive():
                sql("UPDATE facts SET energy=.01,last_used=? WHERE id=2",(time.time()-86400*90,))
                u.engine.decay("p")
            step("archive",archive,"TMP117",lambda r:any(x["location"]=="basement" and x["original_id"]==2 for x in r["evidence"]))
            def forget():assert u.engine.forget(1,"p")["status"]=="deleted"
            step("forget",forget,"AZ-5678",lambda r:not any("AZ-5678" in x["excerpt"] for x in r["evidence"]))
            step("external_commit",lambda:sql("UPDATE facts SET content='Faro utiliza Rust y compila para ARM' WHERE id=3"),"ARM",lambda r:any("ARM" in x["excerpt"] for x in r["evidence"]))
            with closing(sqlite3.connect(u.db)) as c:
                check=c.execute("PRAGMA integrity_check").fetchone()[0];count=c.execute(f"SELECT COUNT(*) FROM {JOURNAL}").fetchone()[0]
            assert check=="ok"
            return {"initial_cold_ms":cold["elapsed_ms"],"initial_warm_ms":warm["elapsed_ms"],"rows":rows,"metrics":{"operations":len(rows),"parity":sum(r["parity"] for r in rows),"median_incremental_ms":statistics.median(r["incremental_ms"] for r in rows),"median_rebuild_ms":statistics.median(r["rebuild_ms"] for r in rows),"refresh_modes":[r["profile"]["refresh_mode"] for r in rows],"processed_rows":[r["profile"]["processed_rows"] for r in rows],"journal_rows":count,"integrity":check}}
        finally:u.close();del u;gc.collect()
if __name__=="__main__":
    out=run()
    with Path(sys.argv[1]).open("x",encoding="utf-8") as f:json.dump(out,f,ensure_ascii=False,indent=2)
    print("FINAL",json.dumps(out["metrics"]),flush=True)
