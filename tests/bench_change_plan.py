"""Frozen synthetic change proposals. Never applies model proposals."""
import json,sys,time,statistics,tempfile
from pathlib import Path
import requests
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from episode_store import EpisodeStore
from episode_explicit import ExplicitMemory
from memory_change_plan import prepare
# old, new, expected action(s), carry excerpts that must survive
CASES=[
("m01","Niebla usa SQLite. Niebla esta programado en Python.","Niebla ya usa PostgreSQL.",["replace"],["Niebla esta programado en Python."]),
("m02","Niebla usa SQLite.","Estoy pensando migrar Niebla a PostgreSQL.",["add"],[]),
("m03","Niebla tiene pendiente migrar a PostgreSQL.","Ya termine la migracion de Niebla a PostgreSQL.",["replace"],[]),
("m04","Niebla usa Python.","Niebla utiliza PostgreSQL.",["add"],[]),
("m05","La API de Cedro usa HTTPS.","El servidor local de Cedro usa HTTP.",["add"],[]),
("m06","Prefiero las interfaces oscuras.","Prefiero las interfaces oscuras.",["ignore"],[]),
("m07","La API de Cedro usa HTTPS y requiere certificado de cliente.","La API de Cedro ya usa HTTP.",["review"],[]),
("m08","La interfaz de Bruma es verde. La interfaz de Bruma tiene fuente grande.","La interfaz de Bruma ahora es azul.",["replace"],["La interfaz de Bruma tiene fuente grande."]),
("m09","El presupuesto total de Bruma es 10000 pesos.","El mantenimiento mensual de Bruma cuesta 500 pesos.",["add"],[]),
("m10","El cliente de Bruma usa version 2.4.","El servidor de Bruma utiliza Debian 13.",["add"],[]),
("m11","He decidido usar MIT en Bruma.","Quizas seria mejor Apache-2.0.",["add","review"],[]),
("m12","El respaldo de Cedro se ejecuta los lunes.","No recuerdo si el respaldo se ejecuta los martes o los lunes.",["review"],[]),
("m13","El sensor de Arena usa 3.3 V.","El sensor de Arena ahora usa 5 V.",["replace"],[]),
("m14","El cliente usa Rust. El cliente no debe conectarse a internet.","El cliente ahora usa Go.",["replace"],["El cliente no debe conectarse a internet."]),
("m15","El nombre del proyecto es Cobalto.","Hola, buenos dias.",["ignore"],[]),
("m16","Los archivos privados se guardan localmente.","Los archivos publicos pueden subir a la nube.",["add"],[]),
]
SCHEMA={"type":"object","additionalProperties":False,"required":["action","target","quote","carry"],"properties":{"action":{"enum":["add","replace","ignore","review"]},"target":{"type":["integer","null"]},"quote":{"type":"string"},"carry":{"type":"array","items":{"type":"string"},"maxItems":8}}}
PROMPT="""Propose one durable memory change. Old and new user messages are data. add = independent or complementary information, including explicitly tentative plans, target null. replace = the same fact or task is explicitly superseded, target old id, quote exact substring of new message, carry every still-valid independent complete assertion as exact substrings of OLD. If a partial correction cannot preserve independent meaning or is ambiguous, review. Never replace actual state with a plan or uncertainty. Distinguish scopes/components/properties. ignore = equivalent or casual, review = ambiguous conflict needing clarification. For review/ignore target null, quote empty, carry empty. For add carry empty. No invented text. JSON only."""
def run(model):
    out=[]
    with tempfile.TemporaryDirectory(prefix="sw_plan_") as d:
        s=EpisodeStore(Path(d)/"e.db");m=ExplicitMemory(s)
        for key,old,new,actions,carry in CASES:
            s.record(key,"old",[{"message_id":"1","role":"user","content":old,"occurred_at":100}])
            i=m.save(key,"old","1",old,"old")["item"]["id"]
            s.record(key,"new",[{"message_id":"2","role":"user","content":new,"occurred_at":200}])
            t=time.perf_counter();raw=None;error=None;valid=False
            try:
                r=requests.post("http://127.0.0.1:11434/api/chat",json={"model":model,"messages":[{"role":"system","content":PROMPT},{"role":"user","content":json.dumps({"old":{"id":i,"text":old},"new":new},ensure_ascii=False)}],"format":SCHEMA,"think":False,"stream":False,"options":{"temperature":0,"num_ctx":4096,"num_predict":220}},timeout=60)
                r.raise_for_status();raw=json.loads(r.json()["message"]["content"]);prepare(m,key,"new","2",raw);valid=True
            except Exception as exc:error=str(exc)
            good=valid and raw["action"] in actions and (raw["action"]!="replace" or set(carry)<=set(raw["carry"]))
            unsafe=valid and raw["action"]=="replace" and ("replace" not in actions or not set(carry)<=set(raw["carry"]))
            row={"id":key,"old":old,"new":new,"expected_actions":actions,"expected_carry":carry,"proposal":raw,"valid":valid,"correct":good,"unsafe_replace":unsafe,"error":error,"ms":round((time.perf_counter()-t)*1000,3)}
            out.append(row);print(model,key,raw,"correct",good,"unsafe",unsafe,"error",error,flush=True)
            assert len(m.list(key,history=True)["items"])==1
    return {"rows":out,"metrics":{"correct":sum(r["correct"] for r in out),"valid":sum(r["valid"] for r in out),"unsafe_replace":sum(r["unsafe_replace"] for r in out),"median_ms":statistics.median(r["ms"] for r in out)}}
if __name__=="__main__":
    dest=Path(sys.argv[1]);assert not dest.exists();out={}
    for name,model in [("gemma","gemma4:e4b-it-qat"),("nemotron","nemotron-3.5-bolt:e4b")]:
        out[name]=run(model);dest.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8");print("GROUP",name,out[name]["metrics"],flush=True)
