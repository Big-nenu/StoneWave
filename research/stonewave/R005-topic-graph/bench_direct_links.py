"""Independent small retrieval test of direct concept links versus hierarchical clusters.
No root/branch labels or answer keys are used in routing. Names must be discovered.
"""
import json,random,sys,time
from pathlib import Path
import numpy as np
from bench_graph_revised import Embedder,embed,discover,masks,branches,links,WORD
ROWS=[
("a01","Perla guarda los mensajes del chat en SQLite."),
("a02","Para Perla probamos Flutter en telefonos Android."),
("a03","Perla utiliza Gemma para responder sin conexion."),
("a04","El historial de Perla se sincroniza por HTTPS."),
("a05","Perla limita los mensajes recuperados a 2000 caracteres."),
("a06","Perla exporta conversaciones a un archivo JSON."),
("a07","El selector de Perla ofrece tres modelos."),
("a08","En Perla el texto en negrita se renderiza con Markdown."),
("a09","Perla llama a herramientas externas mediante MCP."),
("a10","Perla usa Python para iniciar el servidor de escritorio."),
("b01","Sauce guarda permisos de ejecucion en SQLite."),
("b02","El agente Sauce ejecuta comandos en PowerShell."),
("b03","Sauce pide confirmacion antes de borrar un archivo."),
("b04","Sauce conecta herramientas mediante MCP."),
("b05","Sauce registra codigo de salida y errores del proceso."),
("b06","Sauce usa Python para validar argumentos."),
("b07","Sauce recupera la compilacion tras un error de sintaxis."),
("b08","Sauce limita la salida de los comandos a 6000 caracteres."),
("b09","El agente Sauce utiliza un modelo Gemma para planear."),
("b10","Sauce importa configuracion desde un archivo JSON."),
("c01","El robot Tejo utiliza una placa ESP32."),
("c02","Tejo lee la temperatura con un sensor TMP117."),
("c03","El regulador de Tejo proporciona cinco voltios."),
("c04","Tejo recibe comandos HTTP para mover el servo."),
("c05","Tejo expone sensores mediante MCP."),
("c06","Tejo almacena las mediciones en SQLite."),
("c07","Tejo utiliza Python para analizar imagenes de la camara."),
("c08","Tejo usa Gemma para describir las imagenes."),
("c09","Tejo mide el nivel de bateria cada minuto."),
("c10","El servo de Tejo tiene un angulo maximo de 180 grados.")
]
Q=[
("En Perla, que base conserva el chat?",["a01"]),
("Que usa Perla para movil?",["a02"]),
("Perla: limite de caracteres de memoria recuperada",["a05"]),
("Sauce: que base conserva autorizaciones?",["b01"]),
("Limite de texto que devuelve el agente Sauce",["b08"]),
("Que necesita Sauce para borrar un archivo?",["b03"]),
("Cuantos voltios proporciona Tejo?",["c03"]),
("Que placa controla Tejo?",["c01"]),
("Que sensor mide temperatura en Tejo?",["c02"]),
("Que proyectos guardan permisos y mediciones en SQLite?",["b01","c06"]),
("Que sistemas conectan herramientas externas mediante MCP?",["a09","b04"]),
("Compara como Perla y Tejo usan Gemma",["a03","c08"]),
("Perla y Sauce: exportacion de conversaciones y configuracion JSON",["a06","b10"]),
("Que usa Python para validar argumentos y analizar imagenes?",["b06","c07"]),
("Que precio tiene el sensor de Tejo?",[]),
("Cuantos usuarios tiene Perla?",[])
]
def run():
    rows=[{"id":i,"text":t} for i,t in ROWS];random.Random(908).shuffle(rows)
    model=Embedder();texts=[r["text"] for r in rows];g,p=discover(texts);rootset=set(g)
    v=embed(model,texts);mv=embed(model,masks(rows,g));b=branches(g,mv,.725)
    root_of={i:w for w,ids in g.items() for i in ids};branch_links=links(g,b,p)
    # Direct concept -> canonical record refs. Shared only across discovered roots.
    index={}
    for i,words in enumerate(p):
        for word in words-rootset:index.setdefault(word,set()).add(i)
    index={w:ids for w,ids in index.items() if len({root_of.get(i) for i in ids}-{None})>=2}
    qs=[x[0] for x in Q];qv=embed(model,qs,True)
    # For branch selection use exactly the same full query vector, avoiding a second query embed.
    out=[]
    for (q,expected),q1 in zip(Q,qv):
        raw=v@q1;words={w.casefold() for w in WORD.findall(q)};roots=words&rootset
        direct=set().union(*(index.get(w,set()) for w in words))
        linked={x for w in words for x in branch_links.get(w,[])}
        for w in roots:linked.add((w,max(range(len(b[w])),key=lambda k:float(np.mean(v[b[w][k]]@q1)))))
        arms={}
        for mode in ("global","identity_soft","branches","direct_links"):
            a=raw.copy()
            if mode!="global":
                for w in roots:a[g[w]]+=.05
            if mode=="branches":
                for w,k in linked:a[b[w][k]]+=.025
            if mode=="direct_links":
                for i in direct:a[i]+=.025
            refs=[rows[i]["id"] for i in sorted(range(len(rows)),key=lambda i:(-float(a[i]),i))[:3]]
            arms[mode]={"refs":refs,"complete":bool(expected) and set(expected)<=set(refs)}
        out.append({"q":q,"expected":expected,"arms":arms})
    metrics={}
    for k in out[0]["arms"]:
        metrics[k]={n:sum(x["arms"][k]["complete"] for x in out if len(x["expected"])==n) for n in (1,2)}
        metrics[k]["total"]=sum(x["arms"][k]["complete"] for x in out)
    print("ROOTS",list(g),"SHARED",sorted(index),"METRICS",metrics,flush=True)
    return {"roots":{w:len(ids) for w,ids in g.items()},"shared":{w:[rows[i]["id"] for i in sorted(ids)] for w,ids in index.items()},"queries":out,"metrics":metrics,"note":"New synthetic corpus, fixed bonuses from prior experiment; branch selection uses full query vector in all modes."}
if __name__=="__main__":
    dest=Path(sys.argv[1]);assert not dest.exists()
    dest.write_text(json.dumps(run(),ensure_ascii=False,indent=2),encoding="utf-8")
