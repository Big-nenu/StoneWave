"""R006: temporary topic attention. Independent scripted conversations, no writes.
Compare isolated semantic, carry, semantic bias, local decision models with
visible recent turns and dynamically discovered root descriptions.
"""
import json,random,statistics,sys,time,requests
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"R005-topic-graph"))
from bench_graph_revised import Embedder,embed,discover,WORD
from corpus import TEST
from llm import Decider

# Expected topic is used for scoring only. None means no supported active topic.
SESSIONS=[
[("cobalto","Cobalto, sigamos revisando la memoria.","named"),
 ("cobalto","Quiero conservar la fuente al corregir una cita.","same"),
 ("cobalto","Y si la elimino despues?","same"),
 ("arce","Ahora necesito que el agente pida permiso antes de modificar archivos.","switch"),
 ("arce","Que muestre primero la ruta.","same"),
 (None,"No tengo hambre pero voy a preparar la cena.","outside"),
 (None,"Que podemos cocinar con arroz?","outside")],
[("arce","Sigamos con Arce.","named"),
 ("arce","Necesito ver el codigo de salida cuando un comando falla.","same"),
 ("arce","Y si la prueba vuelve a fallar?","same"),
 ("opalo","Quiero que el chat del telefono sincronice su historial con el escritorio.","switch"),
 ("opalo","Tambien que se vea bien el texto en negrita.","same"),
 (None,"No se a que proyecto aplicar SQLite, lo pienso despues.","ambiguous"),
 ("opalo","Regresemos a Opalo.","named")],
[("opalo","Vamos a trabajar en Opalo.","named"),
 ("opalo","Que tal si hacemos las respuestas sin conexion?","same"),
 ("opalo","Cuanta tardanza tiene ese modelo?","same"),
 ("junco","Quiero ajustar el angulo del servo y leer el sensor de temperatura del robot.","switch"),
 ("junco","Podemos hacerlo mediante HTTP?","same"),
 (None,"MCP puede servir para varias cosas, aun no decido en cual proyecto.","ambiguous"),
 ("junco","En Junco probemos la camara.","named")],
[("junco","Hoy toca Junco.","named"),
 ("junco","Necesito revisar el voltaje del regulador.","same"),
 ("junco","El dispositivo tarda en recibir comandos.","same"),
 ("cobalto","Quiero analizar contradicciones de recuerdos y formar hipotesis con fuentes.","switch"),
 ("cobalto","Y como invalidamos una conclusion?","same"),
 (None,"Mejor vamos a hablar de una pelicula que vi ayer.","outside"),
 (None,"El final me parecio raro.","outside")],
[(None,"Ya esta listo el archivo.","unknown"),
 (None,"El modelo local funciona bien.","unknown"),
 ("arce","Abre Arce y revisa los permisos.","named"),
 ("arce","Y cambia el color de la terminal.","same"),
 ("opalo","No, ahora me refiero al selector de temas del chat movil.","switch"),
 ("opalo","Asi queda mejor.","same")],
[("cobalto","En Cobalto revisemos el indice.","named"),
 ("cobalto","Que tal los vectores de 768 dimensiones?","same"),
 (None,"Arce y Junco comparten MCP; quiero compararlos, no elegir uno.","ambiguous"),
 ("junco","Ahora concentra la prueba en Junco.","named"),
 ("junco","Que devuelva la lectura del sensor.","same"),
 ("arce","Necesito que la terminal diagnostique el error de compilacion.","switch"),
 ("arce","Prueba de nuevo.","same")]
]
INSTRUCTIONS="""Choose the current user topic for temporary attention, not permanent memory classification.
Use the current message, recent conversation, and candidate descriptions. A clear change of activity can override prior focus even without a name.
Carry prior focus only when the message is a continuation or reference to it. If no candidate is supported, the user switches to unrelated activity, or multiple topics are mentioned with no single focus, choose none. Do not invent facts. Select exactly one criterion."""
def run():
    rows=list(TEST);random.Random(417).shuffle(rows)
    model=Embedder();v=embed(model,[r["text"] for r in rows]);groups,p=discover([r["text"] for r in rows])
    descriptions={}
    for w,ids in groups.items():
        # Full compact source examples, no evaluation labels in descriptors.
        descriptions[w]="; ".join(rows[i]["text"] for i in ids)
    assert set(groups)=={"arce","cobalto","junco","opalo"},groups
    texts=[q for sess in SESSIONS for _,q,_ in sess];qv=embed(model,texts,True)
    rows_out=[];i=0
    for s,sess in enumerate(SESSIONS):
        focus={k:None for k in ("isolated","carry","biased")}
        for t,(expected,q,kind) in enumerate(sess):
            q1=qv[i];i+=1;names={w.casefold() for w in WORD.findall(q)}&set(groups)
            raw=sorted([(float(np.mean(v[ids]@q1)),w) for w,ids in groups.items()],reverse=True)
            arms={}
            for name in focus:
                prior=focus[name]
                if len(names)==1:chosen=next(iter(names))
                elif len(names)>1:chosen=None
                elif name=="carry" and prior:chosen=prior
                else:
                    rr=sorted([(x+(.06 if name=="biased" and w==prior else 0),w) for x,w in raw],reverse=True)
                    chosen=rr[0][1] if rr[0][0]>=.725 and rr[0][0]-rr[1][0]>=.02 else None
                if chosen:focus[name]=chosen
                arms[name]={"pred":chosen,"correct":chosen==expected}
            rows_out.append({"session":s,"turn":t,"text":q,"kind":kind,"expected":expected,"arms":arms})
    criteria={w:"Current topic is "+w+"." for w in sorted(groups)}|{"none":"No single supported topic; unrelated or ambiguous."}
    for name in ("nemotron-3.5-bolt:e4b","gemma4:e4b-it-qat"):
        decider=Decider(name)
        for s,sess in enumerate(SESSIONS):
            prior=None;recent=[]
            for r in [x for x in rows_out if x["session"]==s]:
                state={"topics":descriptions,"prior_focus":prior,"recent_user_messages":recent[-3:],"current_user_message":r["text"]}
                start=time.perf_counter()
                out=""
                try:
                    schema={"type":"object","properties":{"focus":{"type":"string","enum":list(criteria)}},"required":["focus"],"additionalProperties":False}
                    response=requests.post("http://localhost:11434/api/generate",json={"model":name,"prompt":INSTRUCTIONS+"\n"+json.dumps(state,ensure_ascii=False)+"\nAllowed topics: "+json.dumps(criteria),"format":schema,"stream":False,"think":False,"options":{"temperature":0,"num_ctx":4096,"num_predict":40}},timeout=60)
                    response.raise_for_status();choice=json.loads(response.json()["response"])["focus"]
                    if choice in criteria:out=choice
                except Exception as exc:print("ERR",name,str(exc),flush=True)
                elapsed=(time.perf_counter()-start)*1000
                chosen=out if out in groups else None
                r["arms"][name]={"pred":chosen,"correct":chosen==r["expected"] and bool(out),"error":not bool(out),"ms":elapsed,"choice":out}
                prior=chosen;recent.append(r["text"])
            print(name,"session",s,"done",flush=True)
    methods=list(rows_out[0]["arms"]);metrics={}
    for k in methods:
        metrics[k]={kind:{"correct":sum(r["arms"][k]["correct"] for r in rows_out if r["kind"]==kind),"total":sum(r["kind"]==kind for r in rows_out)} for kind in ("named","same","switch","outside","ambiguous","unknown")}
        metrics[k]["total_correct"]=sum(r["arms"][k]["correct"] for r in rows_out)
        metrics[k]["wrong_active"]=sum(r["arms"][k]["pred"] is not None and not r["arms"][k]["correct"] for r in rows_out)
        metrics[k]["errors"]=sum(bool(r["arms"][k].get("error")) for r in rows_out)
        if "ms" in rows_out[0]["arms"][k]:metrics[k]["median_ms"]=statistics.median(r["arms"][k]["ms"] for r in rows_out)
    print("FINAL",json.dumps(metrics),flush=True)
    return {"roots":list(groups),"count":len(rows_out),"metrics":metrics,"rows":rows_out,"note":"Synthetic, no writes. Decider gets full descriptions and up to 3 prior user messages. Baselines use document-query cosine threshold inherited from R004 document-document calibration (not recalibrated)."}
if __name__=="__main__":
    dest=Path(sys.argv[1]);assert not dest.exists();out=run()
    dest.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
