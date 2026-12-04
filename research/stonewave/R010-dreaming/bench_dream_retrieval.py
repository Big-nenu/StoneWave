"""Test discovery of source pairs and utility of advisory links in actual SW retrieval.
The link experiment uses frozen preselected-pair classifier results, NOT end-to-end discovery.
Oracle links are a ceiling for this fixed topology. No model proposal writes.
"""
import json,sys,tempfile,gc,statistics,time
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"StoneWave-unified"))
from unified_memory import UnifiedMemory
from llm import Embedder
from bench_relations import FRESH
from dream_store import DreamStore
Q=[
("f01","Que formato usa Loto y cuando exporta los registros?"),
("f02","Como usan HTTPS Trufa y Aliso?"),
("f03","Que sabemos del sistema operativo del servidor Loto?"),
("f04","Donde guarda Coral los mensajes y que cambio contempla?"),
("f05","Que pudo pasar con la bateria cuando se apago Arce?"),
("f06","Que editor prefiero y que editor uso para configurar el robot?"),
("f09","En que estado quedo la configuracion HTTPS de Senda?"),
("f10","Compara lo que Olmo y Nardo guardan en SQLite."),
("f11","En que formato esta el informe Delta y se puede sacar de la red?"),
("f12","Que posible relacion hay entre el DNS y la perdida de conexion de Vela?")
]
DISTRACTORS=[
"Loto utiliza una interfaz web para consultar movimientos.",
"El servidor de Loto se reinicia cada sabado.",
"Trufa y Aliso utilizan Python para generar reportes.",
"Coral necesita reducir el consumo de memoria del telefono.",
"El servidor de Arce registra las pruebas completadas.",
"El robot utiliza ESP32 para controlar el servo.",
"Senda tiene un manual de configuracion en PDF.",
"Senda conecta el cliente mediante HTTP.",
"El catalogo de Olmo tiene un filtro por genero.",
"Nardo solicita permiso antes de ejecutar un comando.",
"Delta prepara el informe cada mes.",
"Vela mide la latencia de las peticiones HTTPS."
]
def run():
    frozen=json.loads(Path("dream-relations-20261204.json").read_text(encoding="utf-8"))
    predictions={r["id"]:r["arms"] for r in frozen["rows"] if r["id"].startswith("f")}
    with tempfile.TemporaryDirectory(prefix="sw_dream_retrieval_") as d:
        p=Path(d);u=UnifiedMemory(p/"f.db",p/"e.db",embedder=Embedder(),source_index=True,binary_embeddings=True,incremental_index=True)
        try:
            store=DreamStore(u);refs={};texts=[];allrefs=[]
            for key,pair,kind,_ in FRESH:
                ids=[]
                for j,t in enumerate(pair):
                    chat=f"{key}.{j}";u.record("p",chat,[{"message_id":"1","role":"user","content":t}])
                    i=u.continuity.explicit.save("p",chat,"1",t,chat)["item"]["id"]
                    ids.append(i);texts.append(t);allrefs.append(f"explicit:{i}")
                refs[key]=ids
                if kind!="none":store.save(store.prepare_bundle("p",kind,ids),lambda x:True)
            for j,t in enumerate(DISTRACTORS):
                chat=f"noise{j}";u.record("p",chat,[{"message_id":"1","role":"user","content":t}])
                i=u.continuity.explicit.save("p",chat,"1",t,chat)["item"]["id"]
                texts.append(t);allrefs.append(f"explicit:{i}")
            ix=u.index("p",limit=50);assert not ix["error"] and ix["remaining"]==0 and ix["explicit"]["remaining"]==0,ix
            # Independent discovery arm: compare actual embedding neighbors, no labels at ranking.
            v=np.asarray(u.engine.embedder.docs(texts),dtype=np.float32)
            assert v.ndim==2 and np.isfinite(v).all()
            v/=np.linalg.norm(v,axis=1,keepdims=True)
            sim=v@v.T;np.fill_diagonal(sim,-2)
            discovery=[]
            for key,_,kind,_ in FRESH:
                if kind=="none":continue
                a,b=[allrefs.index(f"explicit:{i}") for i in refs[key]]
                ra=int(np.where(np.argsort(-sim[a])==b)[0][0])+1
                rb=int(np.where(np.argsort(-sim[b])==a)[0][0])+1
                discovery.append({"id":key,"ranks":[ra,rb],"best_rank":min(ra,rb),"similarity":float(sim[a,b])})
            # Candidate links from supplied pairs; prediction labels not facts.
            modes={"oracle":{},"d1:3b":{},"nemotron-3.5-bolt:e4b":{},"gemma4:e4b-it-qat":{}}
            for row in store.list("p",limit=100):
                a,b=row["refs"];modes["oracle"][a]=b;modes["oracle"][b]=a
            for key,ids in refs.items():
                a,b=[f"explicit:{i}" for i in ids]
                for mode in modes:
                    if mode=="oracle":continue
                    r=predictions[key][mode]
                    if not r["error"] and r["kind"]!="none":modes[mode][a]=b;modes[mode][b]=a
            rows=[]
            for key,q in Q:
                target={f"explicit:{i}" for i in refs[key]}
                packet=u.retrieve_semantic("p",q);assert packet["status"]=="candidates",packet["errors"]
                base=packet["explicit_semantic_refs"];arms={"global":base[:3]}
                for mode,mapping in modes.items():
                    # preserve first two global results; if first has a link,
                    # reserve third slot for counterpart. Equal candidate budget.
                    extra=mapping.get(base[0])
                    arms[mode]=list(dict.fromkeys(base[:2]+([extra] if extra else [])+base))[:3]
                result={"id":key,"query":q,"target":sorted(target),"arms":{mode:{"refs":rr,"complete":target<=set(rr)} for mode,rr in arms.items()}}
                rows.append(result);print(key,{m:a["complete"] for m,a in result["arms"].items()},flush=True)
            metrics={m:sum(r["arms"][m]["complete"] for r in rows) for m in rows[0]["arms"]}
            dm={f"top{k}":sum(r["best_rank"]<=k for r in discovery) for k in (1,3,6)}
            print("FINAL",metrics,"DISCOVERY",dm,flush=True)
            return {"records":len(texts),"questions":len(rows),"metrics":metrics,"discovery_metrics":dm,"discovery":discovery,"rows":rows,"note":"Oracle bundles saved with fixture approval; classifier links frozen from preselected pairs and evaluated in memory only. Candidate discovery evaluated separately. Not answer quality or end-to-end dreaming."}
        finally:u.close();del u;gc.collect()
if __name__=="__main__":
    p=Path(sys.argv[1]);assert not p.exists();p.write_text(json.dumps(run(),ensure_ascii=False,indent=2),encoding="utf-8")
