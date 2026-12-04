"""Real embedding, host-confirmed three-day lifecycle. Isolated SQLite."""
import sys,json,tempfile,gc
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from unified_memory import UnifiedMemory
from llm import Embedder
from memory_change_plan import prepare,apply
from memory_change_batch import prepare_batch,apply_batch
from evidence_sources import read
def run():
    with tempfile.TemporaryDirectory(prefix="sw_lifecycle_") as d:
        p=Path(d);f=p/"facts.db";e=p/"episodes.db"
        u=UnifiedMemory(f,e,embedder=Embedder(),incremental_index=True,binary_embeddings=True)
        try:
            m=u.continuity.explicit
            def record(day,t,text):
                u.record("test",day,[{"message_id":"1","role":"user","content":text,"occurred_at":t}])
            def change(day,action,quote,target=None,carry=None,request=None):
                plan=prepare(m,"test",day,"1",{"action":action,"target":target,"quote":quote,"carry":carry or []})
                return apply(m,plan,request or day,lambda x:True)["ids"]
            record("lunes",100,"Niebla usa SQLite. Niebla esta programado en Python.")
            old=change("lunes","add","Niebla usa SQLite. Niebla esta programado en Python.")[0]
            record("martes",200,"Estoy pensando migrar Niebla a PostgreSQL.")
            pending=change("martes","add","Estoy pensando migrar Niebla a PostgreSQL.")[0]
            assert m.read("test",old)["active"]
            record("miercoles",300,"Niebla ya usa PostgreSQL. Termine la migracion de Niebla a PostgreSQL.")
            batch=prepare_batch(m,"test","miercoles","1",[{"action":"replace","target":old,"quote":"Niebla ya usa PostgreSQL.","carry":["Niebla esta programado en Python."]},{"action":"replace","target":pending,"quote":"Termine la migracion de Niebla a PostgreSQL.","carry":[]}])
            carry,current,done=apply_batch(m,batch,"complete",lambda x:True)["ids"]
            assert not m.read("test",old)["active"] and not m.read("test",pending)["active"]
            assert set(x["id"] for x in m.list("test")["items"])=={carry,current,done}
            assert not u.index("test")["error"]
        finally:u.close();del u;gc.collect()
        u=UnifiedMemory(f,e,embedder=Embedder(),incremental_index=True)
        try:
            rows=[]
            for q,expected in [("Niebla lenguaje Python",carry),("Niebla motor PostgreSQL",current),("Niebla migracion terminada PostgreSQL",done)]:
                r=u.retrieve_semantic("test",q)
                assert r["status"]=="candidates",r["errors"]
                assert f"explicit:{expected}" in r["explicit_refs"],r
                assert not {f"explicit:{old}",f"explicit:{pending}"}&set(r["explicit_refs"])
                rows.append({"question":q,"expected":expected,"refs":r["explicit_refs"],"ms":r["elapsed_ms"]})
            r=read(u,"test",f"explicit:{old}",history=True);assert r["item"]["explicit_state"]=="retired"
            assert read(u,"test",f"explicit:{old}")["status"]=="missing"
            x=read(u,"test",'message:["lunes","1"]')["item"]
            assert {a["state"] for a in x["explicit_annotations"]}=={"retired","active"}
            assert read(u,"other",f"explicit:{current}")["status"]=="missing"
            return {"active":u.continuity.explicit.list("test")["items"],"history":u.continuity.explicit.list("test",history=True)["items"],"retrieval":rows,"old_source":x,"checks":"ok"}
        finally:u.close();del u;gc.collect()
if __name__=="__main__":
    x=run()
    with Path(sys.argv[1]).open("x",encoding="utf-8") as f:json.dump(x,f,ensure_ascii=False,indent=2)
    print("ACTIVE",[(r["id"],r["text"]) for r in x["active"]],"CHECKS",x["checks"],flush=True)
