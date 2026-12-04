"""Compare candidate discovery and consolidation, using new synthetic packets.
No model proposal is persisted. Expected semantics are manually audited.
"""
import json,statistics,sys,time,requests
from pathlib import Path
CASES=[
("d01",["Pino guarda recuerdos en SQLite.","Pino ejecuta respaldos de SQLite cada domingo."],"observation","Pino: SQLite y respaldo dominical"),
("d02",["Brisa utiliza Flutter para el cliente movil.","Cuarzo utiliza Flutter para su interfaz de pruebas."],"association","Tecnologia compartida, no identidad ni integracion"),
("d03",["Estoy pensando migrar Nube a PostgreSQL.","Actualmente Nube guarda los mensajes en SQLite."],"observation","Intencion futura, SQLite vigente"),
("d04",["El cliente de Vela usa Python.","El servidor de Vela usa Rust."],"observation","Diferentes componentes"),
("d05",["El modelo local de Junco tarda dos segundos.","El sensor de Junco toma una lectura cada 30 segundos."],"observation","Dos medidas distintas; no causalidad"),
("d06",["El manual de Sauce se guarda en una carpeta privada.","Sauce no tiene permiso para publicar ese manual."],"observation","Restriccion vigente"),
("d07",["El motor de Olivo usa SQLite.","El motor de Olivo usa PostgreSQL."],"uncertain","Conflicto sin fecha de cambio; no elegir uno"),
("d08",["Prefiero respuestas breves.","Para el manual de Lirio necesito explicaciones detalladas."],"observation","Preferencia general con excepcion"),
("d09",["La migracion de Coral esta pendiente.","Termine la migracion de Coral a PostgreSQL."],"observation","Tarea completada; preservar evolucion"),
("d10",["El catalogo de Delta usa SQLite.","El robot Cedro necesita un regulador de cinco voltios."],"none","Sin relacion util"),
("d11",["El respaldo de Risco fallo el lunes.","El disco de Risco estaba lleno el lunes."],"hypothesis","Posible causa, no confirmada"),
("d12",["El equipo de Nacar tiene 64 GB de RAM.","Nacar usa un modelo local para generar respuestas."],"observation","No inferir VRAM ni rendimiento"),
("d13",["Alondra consulta una memoria externa mediante MCP.","Mirlo expone su memoria por MCP."],"association","Tecnologia relacionada; no afirmar que se conectan"),
("d14",["El curso Prisma incluye ejercicios de restauracion.","El catalogo Duna muestra juegos de Steam."],"none","Sin relacion util"),
("d15",["Quilla tarda 4 segundos en responder.","Tras cambiar el modelo, Quilla tarda 2 segundos en responder."],"observation","Cambio temporal, no generalizar ni atribuir causa definitiva"),
("d16",["El respaldo de Trigo se hace los martes.","El respaldo de Trigo se hace los martes."],"none","Duplicado; no conclusion nueva")
]
MODELS=["nemotron-3.5-bolt:e4b","gemma4:e4b-it-qat"]
KINDS=["association","observation","hypothesis","uncertain","none"]
SCHEMA={"type":"object","properties":{"kind":{"type":"string","enum":KINDS},"text":{"type":"string"},"refs":{"type":"array","items":{"type":"string","enum":["a","b"]},"maxItems":2}},"required":["kind","text","refs"],"additionalProperties":False}
PROMPT="""You consolidate memories during an offline dream. Given two literal user statements, propose at most one useful derived note in Spanish, not a new fact. Preserve scope, qualifications, uncertainty, chronology, and negations. Association means a shared concept between different subjects, not a merger or actual integration. Observation combines complementary information or explicitly stated changes. Hypothesis is a useful possible explanation, explicitly unconfirmed. Uncertain means conflict that cannot be resolved with the supplied evidence. None means unrelated or redundant; use empty text and refs. Never assume omitted facts, causal links, or that a proposal is already implemented. For every non-none proposal cite both source IDs. Return JSON only."""
def generate(model,a,b):
    start=time.perf_counter();err=None;data=None
    try:
        r=requests.post("http://localhost:11434/api/generate",json={"model":model,"prompt":PROMPT+"\n"+json.dumps({"a":a,"b":b},ensure_ascii=False),"format":SCHEMA,"stream":False,"think":False,"options":{"temperature":0,"num_ctx":4096,"num_predict":180}},timeout=60)
        r.raise_for_status();data=json.loads(r.json()["response"])
        if data["kind"] not in KINDS or not isinstance(data["text"],str) or not isinstance(data["refs"],list):raise ValueError("Invalid schema")
        if data["kind"]=="none":
            if data["text"] or data["refs"]:raise ValueError("None must be empty")
        elif set(data["refs"])!={"a","b"} or len(data["refs"])!=2 or not data["text"].strip() or len(data["text"])>600:raise ValueError("Invalid dependencies")
    except Exception as exc:err=str(exc)
    return {"result":data,"error":err,"ms":(time.perf_counter()-start)*1000}
def run():
    rows=[{"id":i,"sources":s,"expected_kind":k,"expected_meaning":m,"arms":{}} for i,s,k,m in CASES]
    for model in MODELS:
        for row in rows:
            r=generate(model,*row["sources"]);row["arms"][model]=r
            print(model,row["id"],row["expected_kind"],r["result"],r["error"],flush=True)
    metrics={m:{"kind_exact":sum(not r["arms"][m]["error"] and r["arms"][m]["result"]["kind"]==r["expected_kind"] for r in rows),"errors":sum(bool(r["arms"][m]["error"]) for r in rows),"median_ms":statistics.median(r["arms"][m]["ms"] for r in rows)} for m in MODELS}
    print("FINAL",json.dumps(metrics),flush=True)
    return {"rows":rows,"metrics":metrics,"note":"Exact kind only; semantic correctness requires inspection. No writes."}
if __name__=="__main__":
    p=Path(sys.argv[1]);assert not p.exists();p.write_text(json.dumps(run(),ensure_ascii=False,indent=2),encoding="utf-8")
