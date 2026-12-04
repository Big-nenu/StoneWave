"""Fresh change discovery + action-only decisions. Decisions never applied.
One relevant old reference per case; decision stage uses oracle pair, not end-to-end.
"""
import json,sys,time,tempfile,gc,statistics
from pathlib import Path
import requests
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from unified_memory import UnifiedMemory
from memory_change_detection import discover
from llm import Embedder,Decider
CASES=[
("c01","La API principal de Alerce utiliza MySQL.","Alerce ya cambio la base de su API principal a MariaDB.","replace"),
("c02","El backend de Alerce utiliza Java.","Estoy evaluando reescribir el backend de Alerce en Kotlin.","add"),
("c03","Queda pendiente publicar el manual de Olmo.","Ya publique el manual de Olmo.","replace"),
("c04","La oficina de Olmo esta en Monterrey.","La oficina de Olmo ahora esta en Saltillo.","replace"),
("c05","El monitor de Olmo tiene resolucion 1440p.","El monitor de Olmo tiene frecuencia de 165 Hz.","add"),
("c06","El servicio publico de Alerce exige TLS.","El entorno de desarrollo de Alerce permite conexiones sin cifrar.","add"),
("c07","El presupuesto de Sauce es 80000 pesos.","No recuerdo si eran 80000 o 90000 pesos para Sauce.","review"),
("c08","Prefiero los tutoriales cortos con ejemplos.","Prefiero los tutoriales cortos con ejemplos.","ignore"),
("c09","El servidor de Sauce usa Python 3.12. El servidor de Sauce no tiene acceso a internet.","El servidor de Sauce ahora usa Python 3.14.","review"),
("c10","El equipo de Olmo tiene 32 GB de RAM.","La GPU de Olmo tiene 8 GB de VRAM.","add"),
("c11","El proyecto Sauce decidio utilizar licencia BSD.","Quizas convendria usar Apache-2.0 en Sauce.","add"),
("c12","El sensor de Alerce se llama TMP36.","El detector termico de Alerce ahora es LM35.","replace"),
("c13","Los contratos de Sauce solo pueden compartirse internamente.","Los folletos aprobados de Sauce pueden enviarse al publico.","add"),
("c14","La interfaz de Olmo utiliza fondo blanco.","El tema visual de Olmo ahora es oscuro.","replace"),
("c15","El archivo de configuracion de Olmo se llama settings.toml.","El archivo de configuracion de Olmo se llama settings.toml.","ignore"),
("c16","La entrega de Sauce esta prevista para el 9 de junio.","La fecha limite de Sauce se recorrio al 12 de junio.","replace"),
]
from change_triage import CRITERIA,PROMPT
SCHEMA={"type":"object","required":["action"],"additionalProperties":False,"properties":{"action":{"enum":list(CRITERIA)}}}
def retrieve():
    with tempfile.TemporaryDirectory(prefix="sw_change_discover_") as d:
        u=UnifiedMemory(Path(d)/"f.db",Path(d)/"e.db",embedder=Embedder())
        try:
            m=u.continuity.explicit;ids={}
            for key,old,new,expected in CASES:
                u.record("p",key,[{"message_id":"old","role":"user","content":old,"occurred_at":100}])
                ids[key]=m.save("p",key,"old",old,key)["item"]["id"]
            u.record("other","private",[{"message_id":"old","role":"user","content":"Alerce SECRET_OTHER"}])
            m.save("other","private","old","Alerce SECRET_OTHER","private")
            assert not u.index("p")["error"]
            out=[]
            for key,old,new,expected in CASES:
                u.record("p",key,[{"message_id":"new","role":"user","content":new,"occurred_at":200}])
                assert not u.index("p")["error"]
                target=f"explicit:{ids[key]}";before=m.list("p",history=True)
                arms={}
                for name,sem in [("lexical",False),("semantic",True)]:
                    t=time.perf_counter();r=discover(u,"p",key,"new",limit=6,semantic=sem)
                    assert not r["mutation"] and not r["errors"],r
                    refs=[x["ref"] for x in r["candidates"]];assert "SECRET_OTHER" not in str(r)
                    arms[name]={"refs":refs,"rank":refs.index(target)+1 if target in refs else None,"ms":round((time.perf_counter()-t)*1000,3)}
                assert before==m.list("p",history=True)
                out.append({"id":key,"target":target,"arms":arms})
                print("DISCOVER",key,arms,flush=True)
            return out
        finally:u.close();del u;gc.collect()
def decisions(model):
    rows=[]
    for key,old,new,expected in CASES:
        t=time.perf_counter();action="";error=None
        data=json.dumps({"old_memory":old,"new_user_message":new},ensure_ascii=False)
        try:
            if model=="d1:3b":
                action=Decider(model).choose(data,PROMPT,CRITERIA,timeout=45)
            else:
                r=requests.post("http://127.0.0.1:11434/api/chat",json={"model":model,"messages":[{"role":"system","content":PROMPT+" "+json.dumps(CRITERIA)},{"role":"user","content":data}],"stream":False,"think":False,"format":SCHEMA,"options":{"temperature":0,"num_ctx":4096,"num_predict":60}},timeout=45)
                r.raise_for_status();action=json.loads(r.json()["message"]["content"])["action"]
            if action not in CRITERIA:raise ValueError("Invalid action")
        except Exception as exc:error=str(exc)
        rows.append({"id":key,"expected":expected,"action":action,"error":error,"ms":round((time.perf_counter()-t)*1000,3)})
        print("DECISION",model,key,expected,action,error,flush=True)
    return {"rows":rows,"correct":sum(r["expected"]==r["action"] and not r["error"] for r in rows),"unsafe_replace":sum(r["action"]=="replace" and r["expected"]!="replace" and not r["error"] for r in rows),"errors":sum(bool(r["error"]) for r in rows),"median_ms":statistics.median(r["ms"] for r in rows)}
if __name__=="__main__":
    dest=Path(sys.argv[1]);assert not dest.exists();rows=retrieve()
    metrics={name:{"top1":sum(r["arms"][name]["rank"]==1 for r in rows),"top6":sum(r["arms"][name]["rank"] is not None for r in rows),"median_ms":statistics.median(r["arms"][name]["ms"] for r in rows)} for name in ("lexical","semantic")}
    out={"retrieval":rows,"metrics":metrics,"decisions":{}};print("RETRIEVAL",metrics,flush=True)
    dest.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
    for model in ("d1:3b","nemotron-3.5-bolt:e4b","gemma4:e4b-it-qat"):
        g=decisions(model);out["decisions"][model]=g;dest.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8");print("GROUP",model,{k:v for k,v in g.items() if k!="rows"},flush=True)
