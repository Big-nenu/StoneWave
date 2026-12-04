"""Matched JSON vs binary cold index measurements, isolated SQLite databases."""
import json,sys,time,sqlite3,tempfile,gc,statistics,shutil,os
from pathlib import Path
from contextlib import closing
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from unified_memory import UnifiedMemory
from llm import Embedder
from embedding_codec import convert_fixture, array

def measure(f,e,embed):
    u=UnifiedMemory(f,e,embedder=embed,incremental_index=True)
    try:
        queries=["Faro PostgreSQL","Arena sensor TMP117","manual AX-1234","Faro lenguaje Rust","inventario logistica planta","VRAM de Faro"]
        out=[]
        for q in queries:
            r=u.retrieve_semantic("p",q,cached=False)
            assert not r["errors"]
            out.append({"q":q,"ms":r["elapsed_ms"],"profile":r["profile"],"refs":r["semantic_refs"],"lex":r["lexical_fact_refs"],"literal":r["literal_refs"],"evidence":r["evidence"]})
        r=u.retrieve_semantic("p",queries[0])
        entry=u.fact_index.entries[("p",False)]
        matrix_bytes=sum(m.nbytes for _,m in entry.matrices.values())
        fts_bytes=entry.fts.execute("PRAGMA page_count").fetchone()[0]*entry.fts.execute("PRAGMA page_size").fetchone()[0]
        with closing(sqlite3.connect(f)) as c:
            payload=c.execute("SELECT sum(length(CAST(embedding AS BLOB))) FROM facts").fetchone()[0]
            assert c.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
        return dict(rows=out,median_ms=statistics.median(x["ms"] for x in out),profile_median={k:statistics.median(x["profile"][k] for x in out) for k in ("catalog_load_ms","vector_prepare_ms","fts_build_ms","vector_search_ms","embedding_ms")},vector_payload_bytes=payload,db_file_bytes=f.stat().st_size,matrix_bytes=matrix_bytes,fts_pages_bytes=fts_bytes)
    finally:u.close();del u;gc.collect()

def run():
    with tempfile.TemporaryDirectory(prefix="sw_binary_") as d:
        root=Path(d);f=root/"json.db";e=root/"episodes.db";b=root/"binary.db"
        embed=Embedder(model="embeddinggemma-2:270m");u=UnifiedMemory(f,e,embedder=embed)
        try:
            texts=["Faro usa PostgreSQL y tiene el manual AX-1234.","Arena utiliza el sensor TMP117.","Faro esta escrito en Rust."]+[f"Ficha de logistica de la planta industrial {i}: palets, cajas y estanterias." for i in range(64)]
            vectors=embed.docs(texts);assert all(v is not None for v in vectors);encoded=[json.dumps(v) for v in vectors]
            with closing(sqlite3.connect(f)) as c:
                c.executemany("INSERT INTO facts(namespace,content,embedding,energy,last_used,pinned,created_at,source) VALUES(?,?,?,?,?,?,?,?)",[("p",texts[k],encoded[k],.7,1,0,1,f"fixture-{i}") for i in range(5000) for k in [i if i<3 else 3+(i-3)%64]])
                c.commit()
        finally:u.close();del u;gc.collect()
        shutil.copy2(f,b);t=time.perf_counter();count=convert_fixture(b);conversion_ms=(time.perf_counter()-t)*1000;assert count==5000
        for path in (f,b):
            with closing(sqlite3.connect(path)) as c:c.execute("VACUUM")
        j=measure(f,e,embed);print("JSON",j["median_ms"],j["profile_median"],flush=True)
        n=measure(b,e,embed);print("BINARY",n["median_ms"],n["profile_median"],flush=True)
        for a,z in zip(j["rows"],n["rows"]):
            assert all(a[k]==z[k] for k in ("q","refs","lex","literal")),(a["q"],a["refs"],z["refs"])
            assert [{k:v for k,v in x.items() if k!="cosine"} for x in a["evidence"]]==[{k:v for k,v in x.items() if k!="cosine"} for x in z["evidence"]]
            for x,y in zip(a["evidence"],z["evidence"]):
                if x["cosine"] is not None:assert abs(x["cosine"]-y["cosine"])<1e-6
        result={"records":5000,"unique_texts":len(texts),"conversion_ms":conversion_ms,"parity":6,"json":j,"binary":n}
        print("FINAL",json.dumps({k:{p:v for p,v in result[k].items() if p!="rows"} for k in ("json","binary")}),flush=True)
        return result
if __name__=="__main__":
    out=run()
    with Path(sys.argv[1]).open("x",encoding="utf-8") as f:json.dump(out,f,ensure_ascii=False,indent=2)
