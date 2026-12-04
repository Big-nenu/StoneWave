"""Second hypothesis: entity anchors separate identity from semantic branches.
Unsupervised anchor candidates are repeated capitalized tokens. No project list.
Abstain when uncertain. Calibration masks names; holdout and novel batches read only.
"""
import collections,json,re,sys,time
from pathlib import Path
import numpy as np
from bench_topics import Embedder,embed,WORD,score,shuffled
from corpus import CAL,TEST,NOVEL,MULTI,AMBIG,records
FRESH=records({
"Bruma":[
"Bruma es un asistente de soporte que contesta preguntas sobre bases de datos.",
"El historial de Bruma se guarda en SQLite.",
"Bruma utiliza Python para conectar herramientas MCP.",
"Bruma consulta un manual antes de responder dudas.",
"El modelo local de Bruma puede generar consultas SQL.",
"El cliente de Bruma usa Flutter.",
"El asistente de soporte debe explicar errores de autenticacion.",
"Hoy la aplicacion resolvio dudas de restauracion de respaldos."],
"Quilla":[
"Quilla es un asistente para programar y editar repositorios.",
"El historial de Quilla se guarda en SQLite.",
"Quilla utiliza Python para conectar herramientas MCP.",
"Quilla debe pedir permiso para ejecutar comandos.",
"El modelo local de Quilla puede generar consultas SQL.",
"El cliente de Quilla usa Flutter.",
"El agente de codigo debe revisar los cambios antes del commit.",
"Hoy la aplicacion ejecuto una prueba de compilacion."],
"Salvia":[
"Salvia registra presupuestos para construccion.",
"El catalogo de Salvia se guarda en SQLite.",
"Salvia importa conceptos desde hojas de calculo.",
"El cliente de Salvia utiliza Flutter.",
"Salvia exporta el precio unitario a PDF.",
"Salvia usa Python para validar costos de materiales.",
"El presupuesto debe calcular el importe de mano de obra.",
"Ya se importaron las partidas de excavacion."],
"Trigo":[
"Trigo genera hojas de ejercicios para estudiantes.",
"El material de Trigo se exporta como PDF.",
"Trigo guarda el progreso de los alumnos en SQLite.",
"El cliente de Trigo se hizo con Flutter.",
"Trigo utiliza Python para generar sudokus.",
"Trigo crea ejercicios con diferentes dificultades.",
"El generador debe asegurar una solucion unica por sudoku.",
"Los alumnos necesitan mas ejercicios de nivel medio."],
"Risco":[
"Risco es un robot que inspecciona habitaciones.",
"El firmware de Risco controla un ESP32.",
"Risco envia imagenes de su camara al modelo local.",
"Risco usa Python para interpretar lecturas.",
"El servo de Risco mueve la cabeza.",
"Risco recibe comandos mediante HTTP.",
"El robot detecta obstaculos con un sensor.",
"Debemos calibrar la camara del robot."],
"Delta":[
"Delta es una biblioteca de videojuegos.",
"El catalogo de Delta utiliza SQLite.",
"Delta muestra precios de Steam.",
"El cliente de Delta usa Flutter.",
"Delta importa listas de juegos en CSV.",
"Delta sincroniza favoritos con el escritorio.",
"El catalogo de juegos necesita filtros por genero.",
"Quiero mostrar cuanto tiempo he jugado cada titulo."]
})
FRESH_MULTI=[{"labels":["Bruma","Quilla"],"text":"Bruma y Quilla utilizan Python y MCP."},{"labels":["Salvia","Trigo"],"text":"Trigo y Salvia necesitan exportar a PDF."},{"labels":["Quilla","Risco"],"text":"Quilla manda comandos HTTP a Risco."}]
FRESH_UNKNOWN=["El modelo local responde.","Ya termine la prueba.","Quiero cambiar SQLite por otra cosa.","La aplicacion se abre.","La interfaz usa Flutter.","Hay un error en Python."]
CAL_UNKNOWN=["El programa se cerro.","Ya probe el modelo local.","Tenemos una base de datos.","La aplicacion necesita cambios.","Ya revise los archivos.","El dispositivo funciona."]
def discover(texts):
    tokens=[WORD.findall(t) for t in texts]
    vocab={w.casefold() for row in tokens for w in row[1:] if w[0].isupper() and len(w)>2}
    presence=[{w.casefold() for w in row}&vocab for row in tokens]
    counts=collections.Counter(x for row in presence for x in row)
    uncovered=set(range(len(texts)));anchors=[]
    for w,n in sorted(counts.items(),key=lambda x:(-x[1],x[0])):
        members={i for i,row in enumerate(presence) if w in row}
        new=members&uncovered
        if n>=3 and len(new)>=3 and len(new)/n>=.6:
            anchors.append(w);uncovered-=members
    return anchors,presence
def build(texts,v):
    anchors,presence=discover(texts);a=set(anchors)
    groups={w:[] for w in anchors}
    for i,p in enumerate(presence):
        m=p&a
        if len(m)==1:groups[next(iter(m))].append(i)
    groups={w:g for w,g in groups.items() if len(g)>=2}
    return groups
def rank(groups,v,q):
    return sorted([(float(np.mean(v[g]@q)),w) for w,g in groups.items()],reverse=True)
def route(text,q,groups,v,t,gap):
    names={w.casefold() for w in WORD.findall(text)}
    hit=sorted(names&set(groups))
    if hit:return hit,"anchor"
    ranks=rank(groups,v,q)
    if not ranks:return [],"pending"
    best,w=ranks[0];second=ranks[1][0] if len(ranks)>1 else -1
    return ([w],"semantic") if best>=t and best-second>=gap else ([],"pending")
def labels_for(groups,rows):
    return {w:collections.Counter(rows[i]["label"] for i in g).most_common(1)[0][0] for w,g in groups.items()}
def calibrate(model,cal,cv):
    # Mask one or more anchor mentions in separate query texts, not in corpus.
    groups=build([r["text"] for r in cal],cv);mapping=labels_for(groups,cal)
    masked=[]
    for r in cal:
        text=re.sub(r"\b"+re.escape(r["label"])+r"\b","el sistema",r["text"],flags=re.I)
        masked.append({"label":r["label"],"text":text})
    unknown=[{"label":None,"text":t} for t in CAL_UNKNOWN]
    v=embed(model,masked+unknown)
    samples=[]
    for i,r in enumerate(masked+unknown):
        # Remove the corresponding original from prototype to avoid self-match.
        g={w:[j for j in members if j!=i] for w,members in groups.items()}
        g={w:members for w,members in g.items() if members}
        ranks=rank(g,cv,v[i]);best,w=ranks[0];delta=best-ranks[1][0]
        samples.append((r["label"],mapping[w],best,delta))
    grid=[]
    for t in np.arange(.45,.91,.025):
        for gap in np.arange(.0,.16,.02):
            correct=wrong=0
            for expected,pred,s,d in samples:
                if s>=t and d>=gap:
                    if expected==pred:correct+=1
                    else:wrong+=1
            grid.append((correct-3*wrong,correct,-wrong,float(t),float(gap)))
    _,correct,negwrong,t,gap=max(grid)
    return t,gap,{"correct":correct,"wrong":-negwrong,"examples":len(samples),"anchors":list(groups)}
def evaluate(model,rows,multi,unknown,t,gap,novel=None):
    rows=shuffled(rows,731);v=embed(model,rows);texts=[r["text"] for r in rows]
    groups=build(texts,v);mapping=labels_for(groups,rows)
    out=[];assignments=collections.defaultdict(list);named=unnamed_correct=unnamed_total=0
    for i,r in enumerate(rows):
        # Exclude itself from prototype for fallback.
        g={w:[j for j in members if j!=i] for w,members in groups.items()}
        g={w:members for w,members in g.items() if members}
        routes,method=route(r["text"],v[i],g,v,t,gap)
        pred=[mapping[w] for w in routes]
        ok=pred==[r["label"]]
        if method=="anchor":named+=1
        else:unnamed_total+=1;unnamed_correct+=ok
        assignments[routes[0] if len(routes)==1 else "pending:"+str(i)].append(i)
        out.append({"text":r["text"],"expected":r["label"],"pred":pred,"method":method,"correct":ok})
    extra=multi+[{"text":x,"labels":[]} for x in unknown];vv=embed(model,extra)
    extra_out=[]
    for r,q in zip(extra,vv):
        routes,method=route(r["text"],q,groups,v,t,gap)
        extra_out.append({"text":r["text"],"expected":r["labels"],"pred":[mapping[w] for w in routes],"method":method})
    result={"anchors":list(groups),"anchor_members":{w:len(g) for w,g in groups.items()},"groups":score(list(assignments.values()),[r["label"] for r in rows]),"correct":sum(r["correct"] for r in out),"wrong_assigned":sum(bool(r["pred"]) and not r["correct"] for r in out),"pending":sum(not r["pred"] for r in out),"semantic_or_pending_correct":unnamed_correct,"semantic_or_pending_total":unnamed_total,"anchor_routed":named,"cross_both":sum(set(r["expected"])==set(r["pred"]) for r in extra_out[:len(multi)]),"unknown_activated":sum(bool(r["pred"]) for r in extra_out[len(multi):]),"rows":out,"extra":extra_out}
    if novel:
        nv=embed(model,novel);stages=[]
        for k in range(1,len(novel)+1):
            rr=rows+novel[:k];g=build([r["text"] for r in rr],np.vstack([v,nv[:k]]))
            stages.append({"seen":k,"anchors":list(g),"novel_members":max([sum(i>=len(rows) for i in ids) for ids in g.values()]+[0])})
        result["novel_stages"]=stages
    return result
if __name__=="__main__":
    dest=Path(sys.argv[1]);assert not dest.exists();model=Embedder();cal=shuffled(CAL,713);cv=embed(model,cal)
    t,g,calibration=calibrate(model,cal,cv)
    print("CAL",t,g,calibration,flush=True)
    results={"calibration":calibration,"threshold":t,"gap":g,"development":evaluate(model,TEST,MULTI,AMBIG,t,g,NOVEL),"fresh":evaluate(model,FRESH,FRESH_MULTI,FRESH_UNKNOWN,t,g)}
    for arm in ("development","fresh"):
        x=results[arm];print(arm,{k:v for k,v in x.items() if k not in ("rows","extra","groups","novel_stages")}, "group_F1",x["groups"]["f1"],flush=True)
        print("MISSED",[(r["expected"],r["pred"],r["text"]) for r in x["rows"] if not r["correct"]],flush=True)
    print("NOVEL",results["development"]["novel_stages"],flush=True)
    dest.write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding="utf-8")
