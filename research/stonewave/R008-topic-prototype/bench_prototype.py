"""Paired comparison with real UnifiedMemory, canonical citations and embeddings.
Host-provided memberships/focus (oracle except deliberate wrong focus); synthetic.
"""
import gc,json,statistics,sys,tempfile,time
from pathlib import Path
SW=Path(__file__).resolve().parents[3]/"StoneWave-unified";sys.path.insert(0,str(SW))
from unified_memory import UnifiedMemory
from llm import Embedder
from topic_map import TopicMap,DAY
from source_forget import forget_source
ROWS={
"lince":[
"Lince conserva recuerdos en SQLite.",
"Lince utiliza Python para indexar textos.",
"Lince limita la consulta a 1000 caracteres.",
"Lince usa EmbeddingGemma para obtener vectores.",
"Lince conserva las versiones retiradas como historial.",
"Lince hace un respaldo cada domingo.",
"Lince registra la fuente original de cada cita.",
"Lince detecta relaciones durante el dreaming.",
"Lince expone las consultas mediante MCP.",
"Lince utiliza un tema azul en la interfaz de pruebas."],
"marea":[
"Marea conserva permisos en SQLite.",
"Marea utiliza Python para validar argumentos.",
"Marea limita la salida de un comando a 6000 caracteres.",
"Marea utiliza Gemma para generar planes.",
"Marea registra el historial de acciones autorizadas.",
"Marea hace un respaldo cada viernes.",
"Marea solicita permiso antes de editar archivos.",
"Marea recupera errores mediante una accion correctiva.",
"Marea conecta herramientas mediante MCP.",
"Marea utiliza un tema gris en la terminal."],
"coral":[
"Coral conserva conversaciones en SQLite.",
"Coral utiliza Flutter para la aplicacion movil.",
"Coral limita cada respuesta a 2000 caracteres.",
"Coral utiliza Gemma para responder sin internet.",
"Coral sincroniza el historial con la computadora.",
"Coral hace un respaldo cada lunes.",
"Coral permite copiar el enlace de un mensaje.",
"Coral muestra letras en negrita usando Markdown.",
"Coral consulta herramientas externas mediante MCP.",
"Coral utiliza un tema verde en el chat."],
"brezo":[
"Brezo conserva mediciones en SQLite.",
"Brezo utiliza Python para interpretar sensores.",
"Brezo limita las lecturas a una cada 30 segundos.",
"Brezo utiliza Gemma para describir imagenes.",
"Brezo registra el historial de temperatura.",
"Brezo hace un respaldo cada martes.",
"Brezo requiere un regulador de cinco voltios.",
"Brezo mueve un servo con el ESP32.",
"Brezo expone sensores mediante MCP.",
"Brezo utiliza un indicador LED rojo."]
}
# Grounded target IDs, not passed to retrieval.
Q=[
("named","Que base utiliza Lince para recuerdos?",["lince"],["lince.1"]),
("named","Cuanto texto puede devolver un comando Marea?",["marea"],["marea.3"]),
("named","Con que modelo responde Coral sin red?",["coral"],["coral.4"]),
("named","Cuanto voltaje requiere Brezo?",["brezo"],["brezo.7"]),
("implicit","Que dia hace el respaldo?",["lince"],["lince.6"]),
("implicit","Que dia hace el respaldo?",["marea"],["marea.6"]),
("implicit","Que dia hace el respaldo?",["coral"],["coral.6"]),
("implicit","Que dia hace el respaldo?",["brezo"],["brezo.6"]),
("implicit","Cual es el limite de caracteres?",["lince"],["lince.3"]),
("implicit","Cual es el limite de caracteres?",["marea"],["marea.3"]),
("implicit","Cual es el limite de caracteres?",["coral"],["coral.3"]),
("implicit","Que guarda en SQLite?",["brezo"],["brezo.1"]),
("implicit","Como usa Python?",["marea"],["marea.2"]),
("implicit","Que color de tema tiene?",["coral"],["coral.10"]),
("cross","Que dia hacen el respaldo Marea y Coral?",["marea","coral"],["marea.6","coral.6"]),
("cross","Que guarda Lince y Brezo en SQLite?",["lince","brezo"],["lince.1","brezo.1"]),
("cross","Compara el limite de caracteres de Marea y Coral",["marea","coral"],["marea.3","coral.3"]),
("wrong","Que dia hace el respaldo Brezo?",["lince"],["brezo.6"]),
("wrong","Que placa controla el servo Brezo?",["marea"],["brezo.8"]),
("wrong","Que modelo usa Coral sin red?",["brezo"],["coral.4"]),
("unknown","Cuantos usuarios tiene Lince?",["lince"],[]),
("unknown","Que precio tiene el sensor?",["brezo"],[])
]
def uniq(items):return list(dict.fromkeys(items))
def run():
    with tempfile.TemporaryDirectory(prefix="sw_topic_prototype_") as d:
        p=Path(d);u=UnifiedMemory(p/"f.db",p/"e.db",embedder=Embedder(),source_index=True,binary_embeddings=True,incremental_index=True)
        try:
            t=TopicMap(u);m=u.continuity.explicit;ids={};nodes={};concepts={};start=time.perf_counter()
            for root,lines in ROWS.items():
                nodes[root]=t.create("test",root)
                for j,text in enumerate(lines,1):
                    key=f"{root}.{j}";u.record("test",key,[{"message_id":"1","role":"user","content":text,"occurred_at":100}])
                    i=m.save("test",key,"1",text,key)["item"]["id"];ids[key]=i;t.attach("test",nodes[root],i)
                    for word in ("SQLite","Python","Gemma","MCP"):
                        if word in text:
                            if word not in concepts:concepts[word]=t.create("test",word,"concept")
                            t.attach("test",concepts[word],i)
            r=u.index("test",limit=50);assert not r["error"] and r["remaining"]==0 and r["explicit"]["remaining"]==0,r
            setup_ms=(time.perf_counter()-start)*1000
            metrics={};rows=[]
            for kind,q,focus,expected in Q:
                target={f"explicit:{ids[k]}" for k in expected};f=[nodes[k] for k in focus]
                start=time.perf_counter();packet=t.retrieve("test",q,f);total=(time.perf_counter()-start)*1000
                base=packet["global"]["explicit_semantic_refs"];extra=[r["ref"] for r in packet["topic"]["refs"]]
                assert packet["global"]["status"]=="candidates" and packet["topic"]["status"]=="ok"
                start=time.perf_counter();aug=u.retrieve_semantic("test","Temas actuales: "+", ".join(focus)+". "+q);aug_ms=(time.perf_counter()-start)*1000
                # Compare equal six-citation budget plus union separately. Raw
                # message/fact arms untouched, not counted as citation ranks.
                arms={"global":base,"augmented":aug["explicit_semantic_refs"],"balanced":uniq(base[:3]+extra+base)[:6],"expanded":uniq(base+extra)}
                x={"kind":kind,"query":q,"focus":focus,"target":sorted(target),"arms":{},"global_ms":packet["global"]["elapsed_ms"],"expanded_ms":total,"augmented_ms":aug_ms}
                for arm,refs in arms.items():x["arms"][arm]={"refs":refs,"complete":bool(target) and target<=set(refs),"top1":bool(target) and refs[0] in target,"count":len(refs)}
                rows.append(x)
            for arm in rows[0]["arms"]:
                metrics[arm]={k:{"complete":sum(r["arms"][arm]["complete"] for r in rows if r["kind"]==k),"n":sum(r["kind"]==k for r in rows if r["kind"]!="unknown")} for k in ("named","implicit","cross","wrong")}
                metrics[arm]["total"]=sum(r["arms"][arm]["complete"] for r in rows)
                metrics[arm]["known"]=sum(bool(r["target"]) for r in rows)
                metrics[arm]["mean_candidates"]=statistics.mean(r["arms"][arm]["count"] for r in rows)
            # Real DB lifecycle, no automatic reinforcement from retrieval.
            base_time=time.time()+10
            for day in range(15):t.confirm_use("test",nodes["lince"],f"l{day}",base_time+day*DAY)
            for day in range(15,105):
                for root in ("marea","coral","brezo"):t.confirm_use("test",nodes[root],f"{root}{day}",base_time+day*DAY)
            at=base_time+105*DAY;before=t.graph("test");usual=t.desk("test",now=at,capacity=3);active=t.desk("test",[nodes["lince"]],now=at,capacity=3)
            assert nodes["lince"] not in usual["usual"] and active["effective"][0]==nodes["lince"]
            u.close();u=UnifiedMemory(p/"f.db",p/"e.db",embedder=Embedder(),source_index=True,binary_embeddings=True,incremental_index=True);t=TopicMap(u);m=u.continuity.explicit
            assert t.graph("test")==before
            assert f"explicit:{ids['lince.6']}" in [r["ref"] for r in t.candidates("test","Que dia hace el respaldo?",[nodes["lince"]])["refs"]]
            old=ids["lince.1"];u.record("test","changed",[{"message_id":"1","role":"user","content":"Lince conserva recuerdos en PostgreSQL.","occurred_at":200}])
            new=m.save("test","changed","1","Lince conserva recuerdos en PostgreSQL.","changed",replaces_id=old)["item"]["id"];t.attach("test",nodes["lince"],new);u.index("test")
            assert f"explicit:{old}" not in {ref for node in t.graph("test")["nodes"] for ref in node["refs"]}
            assert f"explicit:{new}" in [r["ref"] for r in t.candidates("test","base de datos Lince",[nodes["lince"]])["refs"]]
            forget_source(u.store,"test","changed","1",lambda x:True)
            assert not {f"explicit:{new}",f"explicit:{old}"}&{ref for node in t.graph("test")["nodes"] for ref in node["refs"]}
            print("METRICS",json.dumps(metrics),flush=True)
            times={k:statistics.median(r[k] for r in rows) for k in ("global_ms","expanded_ms","augmented_ms")}
            print("TIMES",times,"LIFECYCLE OK",flush=True)
            return {"records":40,"queries":rows,"metrics":metrics,"median_ms":times,"setup_ms":setup_ms,"lifecycle":{"usual":usual,"active":active,"reopened":True,"retirement":True,"source_delete":True},"limits":"Synthetic oracle memberships and focus except deliberate errors; explicit candidates only, not answer accuracy."}
        finally:u.close();del u;gc.collect()
if __name__=="__main__":
    dest=Path(sys.argv[1]);assert not dest.exists();dest.write_text(json.dumps(run(),ensure_ascii=False,indent=2),encoding="utf-8")
