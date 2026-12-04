"""Real local embeddings, original facts, and actual episode DB in one read facade."""
import sys,tempfile,json,time,gc,sqlite3
from pathlib import Path
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from unified_memory import UnifiedMemory
from llm import Embedder
def run():
    with tempfile.TemporaryDirectory(prefix="sw_unified_real_") as d:
        f=Path(d)/"facts.db";e=Path(d)/"episodes.db"
        u=UnifiedMemory(f,e,embedder=Embedder(model="embeddinggemma-2:270m"))
        try:
            for text,energy in [("Bruma utiliza Go y MariaDB en produccion.",.8),("El respaldo de Bruma utiliza SQLite.",.9),("La interfaz de Bruma es verde.",.8),("El antiguo sensor Loto era DS18B20.",.05),("El equipo de Vela usa Electron.",.8)]:
                u.engine.inject(text,energy=energy,namespace="test")
            rows=u._catalog("test")
            sensor=next(r["row_id"] for r in rows if "DS18B20" in r["content"])
            old=next(r["row_id"] for r in rows if "verde" in r["content"])
            with closing(sqlite3.connect(f)) as c:
                c.execute("UPDATE facts SET last_used=? WHERE id=?",(time.time()-90*86400,sensor));c.commit()
            u.engine.decay("test")
            u.engine.update_memory(old,"La interfaz de Bruma es azul.","test")
            u.record("test","previous",[{"message_id":"m1","role":"user","content":"El esquema YAML de Bruma esta en https://example.org/bruma/schema.yaml?rev=12"},{"message_id":"m2","role":"assistant","content":"Entendido, es el enlace al esquema YAML."}])
            u.record("test","next",[{"message_id":"m1","role":"user","content":"El ticket de soporte es QZ-7849."}])
            u.record("other","private",[{"message_id":"m1","role":"user","content":"PRIVATE_MARKER_913"}])
            u.continuity.explicit.save("test","next","m1","El ticket de soporte es QZ-7849.","r1")
            report=u.index("test");assert report["indexed"]==3,report
            u.index("other")
            u.close();u=UnifiedMemory(f,e,embedder=Embedder(model="embeddinggemma-2:270m"))
            cases=[("active","Que base usa Bruma en produccion?",False,lambda q:any("MariaDB" in x["content"] for x in q["locations"]["library"])),("basement","Que sensor usaba Loto?",False,lambda q:any("DS18B20" in x["content"] for x in q["locations"]["basement"])),("history","Que color tenia la interfaz de Bruma antes?",True,lambda q:any("verde" in x["content"] for x in q["locations"]["trash"])),("episode","Dame el enlace al esquema YAML de Bruma",False,lambda q:any(x["message_id"]=="m1" and x["conversation_id"]=="previous" for x in q["conversation_evidence"]["episode_matches"]["results"])),("explicit","Cual era el ticket QZ-7849?",False,lambda q:any("QZ-7849" in x["text"] for x in q["conversation_evidence"]["explicit"]["items"]))]
            results=[]
            for name,q,h,verify in cases:
                t=time.perf_counter();r=u.query("test",q,history=h);results.append({"case":name,"pass":bool(verify(r)) and not r["errors"] and "PRIVATE_MARKER" not in json.dumps(r),"seconds":round(time.perf_counter()-t,3),"status":r["status"]})
                print(results[-1],flush=True)
            results.append({"case":"source_exact","pass":u.store.read("test","previous","m1")["links"]==["https://example.org/bruma/schema.yaml?rev=12"]})
            results.append({"case":"no_revival","pass":u.locations("test").get("basement:archived")==1})
            u.store.delete_conversation("test","next")
            q=u.query("test","QZ-7849")
            results.append({"case":"deleted_source","pass":not q["conversation_evidence"]["explicit"]["items"] and "QZ-7849" not in str(q["conversation_evidence"])})
            print(json.dumps(results,ensure_ascii=True),flush=True)
            return results
        finally:u.close();del u;gc.collect()
if __name__=="__main__":
    r=run()
    with Path(sys.argv[1]).open("x",encoding="utf-8") as f:json.dump(r,f,indent=2)
    sys.exit(0 if all(x["pass"] for x in r) else 1)
