"""R004 extension: temporary focus routing, NOT permanent classification.
All messages synthetic and new; topic prototypes from fresh set of previous test.
Compare isolated, last explicit focus, and bounded bias on prior focus.
"""
import json,sys
from pathlib import Path
from bench_topics import Embedder,embed,WORD,shuffled
from bench_anchors import FRESH,build,labels_for,rank
SESSIONS=[
[("Bruma","Sigamos con Bruma.","explicit"),("Bruma","Quiero que explique por que falla el inicio de sesion.","same"),("Bruma","Podemos agregar ejemplos de esto?","same"),("Quilla","Ahora necesito un agente que revise el diff antes del commit.","switch"),("Quilla","En Quilla quiero probar los permisos.","explicit"),("Quilla","Que muestre la ruta antes de editarla.","same")],
[("Quilla","Trabajemos un rato en Quilla.","explicit"),("Quilla","Necesito ver si termino la compilacion.","same"),("Quilla","Y si sale un error?","same"),("Risco","Quiero calibrar el servo del robot y sus sensores.","switch"),("Risco","Regresemos a Risco.","explicit"),("Risco","Vamos a revisar cuanto gira la cabeza.","same")],
[("Salvia","Abre Salvia.","explicit"),("Salvia","Quiero sacar el costo por metro cuadrado de mano de obra.","same"),("Salvia","Que lo exporte tambien.","same"),("Trigo","Necesito generar sudokus con solucion unica para los alumnos.","switch"),("Trigo","En Trigo usemos dificultad media.","explicit"),("Trigo","Que sean cuatro por pagina.","same")],
[("Trigo","Hoy quiero avanzar en Trigo.","explicit"),("Trigo","Quiero verificar que cada ejercicio tenga solucion unica.","same"),("Trigo","Mañana lo imprimo.","same"),("Delta","Necesito importar mi coleccion de videojuegos y caratulas.","switch"),("Delta","Abre Delta por favor.","explicit"),("Delta","Ordenalos por plataforma.","same")],
[("Risco","Sigamos con Risco.","explicit"),("Risco","El sensor no detecta bien el obstaculo.","same"),("Risco","Hay que revisar la alimentacion.","same"),("Salvia","Tengo que calcular precios unitarios de construccion.","switch"),("Salvia","Ahora si, Salvia.","explicit"),("Salvia","Exporta los conceptos de excavacion.","same")],
[("Delta","Vamos a trabajar en Delta.","explicit"),("Delta","Quiero mostrar los descuentos de los juegos.","same"),("Delta","Agrega un filtro.","same"),("Bruma","Necesito que el asistente explique como restaurar un respaldo SQL.","switch"),("Bruma","Regresemos a Bruma.","explicit"),("Bruma","Que explique la causa del error de autenticacion.","same")],
[(None,"Ya esta listo el archivo.","unknown"),(None,"Quiero cambiar el color.","unknown"),(None,"Tenemos un error en el modelo local.","unknown")],
[(None,"Necesito hacer una compra en el supermercado.","unknown"),(None,"Que tiempo hace hoy?","unknown"),(None,"Voy a preparar la cena.","unknown")]
]
def run():
    model=Embedder();rows=shuffled(FRESH,731);v=embed(model,rows)
    groups=build([r["text"] for r in rows],v);mapping=labels_for(groups,rows)
    texts=[{"text":q} for session in SESSIONS for _,q,_ in session];qv=embed(model,texts)
    methods=("isolated","carry","biased");events=[];i=0
    # Use previously selected conservative threshold and margin, fixed focus bias.
    t=.725;gap=.02;boost=.06
    for session in SESSIONS:
        focus={k:None for k in methods}
        for expected,q,kind in session:
            qvec=qv[i];i+=1;names={w.casefold() for w in WORD.findall(q)}&set(groups)
            raw=rank(groups,v,qvec);arms={}
            for k in methods:
                prior=focus[k]
                if len(names)==1:chosen=next(iter(names))
                elif len(names)>1:chosen=None
                elif k=="carry" and prior:chosen=prior
                else:
                    rr=sorted([(s+(boost if k=="biased" and w==prior else 0),w) for s,w in raw],reverse=True)
                    score,w=rr[0];margin=score-rr[1][0]
                    chosen=w if score>=t and margin>=gap else None
                # Never reinforce from an unassigned turn; this is focus only.
                if chosen:focus[k]=chosen
                arms[k]={"pred":mapping.get(chosen),"prior":mapping.get(prior),"correct":mapping.get(chosen)==expected}
            events.append({"expected":expected,"text":q,"kind":kind,"arms":arms})
    result={}
    for k in methods:
        result[k]={kind:{"correct":sum(e["arms"][k]["correct"] for e in events if e["kind"]==kind),"total":sum(e["kind"]==kind for e in events)} for kind in ("explicit","same","switch","unknown")}
        result[k]["wrong_active"]=sum(e["arms"][k]["pred"] is not None and not e["arms"][k]["correct"] for e in events)
        result[k]["pending_known"]=sum(e["expected"] is not None and e["arms"][k]["pred"] is None for e in events)
    return {"metrics":result,"events":events,"threshold":t,"gap":gap,"boost":boost,"scope":"synthetic focus, no permanent writes"}
if __name__=="__main__":
    dest=Path(sys.argv[1]);assert not dest.exists();out=run()
    print(json.dumps(out["metrics"],ensure_ascii=False),flush=True)
    dest.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
