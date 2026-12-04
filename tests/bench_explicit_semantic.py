"""Paired real embedding test: lexical excerpts versus direct semantic excerpts.
Synthetic mixed-source messages. No automatic claims or library duplicates."""
import gc,json,statistics,sys,tempfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from unified_memory import UnifiedMemory
from llm import Embedder
from source_forget import forget_source
ROWS=[
("a","La fecha de entrega de Mistral es el 18 de octubre.","Cuando debemos finalizar Mistral?"),
("b","El deposito de agua de Cerezo contiene 250 litros.","Que capacidad tiene el tanque hidraulico de Cerezo?"),
("c","El cliente de Vela esta implementado en Rust.","En que lenguaje escribimos la aplicacion cliente de Vela?"),
("d","Prefiero documentos con letras grandes y alto contraste.","Que caracteristicas de accesibilidad visual prefiero?"),
("e","Los registros internos de Roble no pueden salir de la red corporativa.","Podemos publicar informacion confidencial de Roble en internet?"),
("f","La tarifa mensual de soporte de Brezo es de 750 pesos.","Cuanto pagamos cada mes por mantenimiento tecnico de Brezo?"),
("g","La autentificacion de la API de Sauce utiliza certificados de cliente.","Como se comprueba la identidad de quien consume el servicio Sauce?"),
("h","Mi bebida preferida es el te verde.","Cual es mi bebida favorita?"),
("i","El sensor de presion de Nube es BMP390.","Que componente mide la presion atmosferica en Nube?"),
("j","El repositorio del firmware de Pino esta en https://example.net/pino/fw?rev=7.","Dame la URL del codigo embebido de Pino."),
("k","El equipo de desarrollo de Duna dispone de 64 GB de RAM.","Cuanta memoria del sistema tiene Duna?"),
("l","El respaldo semanal de Lirio se ejecuta cada domingo.","Que dia se hace la copia de seguridad de Lirio?")
]
def run():
    with tempfile.TemporaryDirectory(prefix="sw_explicit_index_") as d:
        p=Path(d);u=UnifiedMemory(p/"f.db",p/"e.db",embedder=Embedder(),source_index=True)
        try:
            m=u.continuity.explicit;ids={}
            for key,quote,q in ROWS:
                text="Hablamos de manuales y tareas de mantenimiento. "+quote+" Tambien revisamos el inventario y el calendario."
                u.record("test",key,[{"message_id":"1","role":"user","content":text,"occurred_at":100}])
                ids[key]=m.save("test",key,"1",quote,key)["item"]["id"]
            for n in range(20):
                key=f"distractor{n}";quote=f"La ficha de logistica industrial {n} tiene cajas, estantes y una etiqueta de inventario."
                u.record("test",key,[{"message_id":"1","role":"user","content":quote}])
                m.save("test",key,"1",quote,key)
            # Indexing work is explicit, not on retrieval.
            start=time.perf_counter();result=u.index("test",limit=50);index_ms=(time.perf_counter()-start)*1000
            assert not result["error"] and result["remaining"]==0 and result["explicit"]["remaining"]==0,result
            index=u.explicit_semantic;results=[]
            for key,quote,q in ROWS:
                target=f"explicit:{ids[key]}";arms={}
                for name,enabled in [("lexical",False),("direct_index",True)]:
                    u.explicit_semantic=index if enabled else None
                    r=u.retrieve_semantic("test",q);assert not r["errors"] and r["embedding_calls"]==1,r["errors"]
                    refs=r["explicit_refs"];rank=refs.index(target)+1 if target in refs else None
                    arms[name]={"rank":rank,"refs":refs,"ms":r["elapsed_ms"],"direct_rank":r["explicit_semantic_refs"].index(target)+1 if target in r["explicit_semantic_refs"] else None}
                results.append({"id":key,"query":q,"target":target,"arms":arms})
                print(key,arms,flush=True)
            u.explicit_semantic=index
            # Correct one excerpt and verify old/new separation.
            u.record("test","updated",[{"message_id":"1","role":"user","content":"La fecha de entrega de Mistral ahora es el 23 de octubre.","occurred_at":200}])
            new=m.save("test","updated","1","La fecha de entrega de Mistral ahora es el 23 de octubre.","update",replaces_id=ids["a"])["item"]["id"]
            assert not u.index("test")["error"]
            current=u.retrieve_semantic("test","fecha entrega Mistral")
            history=u.retrieve_semantic("test","fecha entrega Mistral",history=True)
            assert f"explicit:{new}" in current["explicit_semantic_refs"] and f"explicit:{ids['a']}" not in current["explicit_refs"]
            assert f"explicit:{ids['a']}" in history["explicit_historical_refs"]
            gone=forget_source(u.store,"test","j","1",lambda x:True);assert gone["status"]=="deleted"
            r=u.retrieve_semantic("test","URL codigo firmware Pino",history=True)
            assert "example.net/pino" not in str(r["evidence"]) and f"explicit:{ids['j']}" not in r["explicit_refs"]
            assert u._catalog("test")==[]
            metrics={name:{"hits":sum(x["arms"][name]["rank"] is not None for x in results),"top1":sum(x["arms"][name]["rank"]==1 for x in results),"median_ms":statistics.median(x["arms"][name]["ms"] for x in results)} for name in ("lexical","direct_index")}
            metrics["direct_index"]["direct_only_hits"]=sum(x["arms"]["direct_index"]["direct_rank"] is not None for x in results)
            return {"records":32,"queries":len(ROWS),"index_ms":index_ms,"index":result,"rows":results,"metrics":metrics,"lifecycle":"ok"}
        finally:u.close();del u;gc.collect()
if __name__=="__main__":
    dest=Path(sys.argv[1]);assert not dest.exists()
    out=run();dest.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
    print("FINAL",json.dumps(out["metrics"]), "index_ms",out["index_ms"],"lifecycle",out["lifecycle"],flush=True)
