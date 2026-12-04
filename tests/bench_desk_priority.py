"""Synthetic sequential workload: predict next-use presence, same eligible memories,
same confirmed-use events, three policies. Real embeddings only for independence check.
"""
import gc,json,random,statistics,sys,tempfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from unified_memory import UnifiedMemory
from desk_memory import DAY
from llm import Embedder
ROWS=[
"Prefiero respuestas breves con pasos numerados.",
"Mi proyecto de memoria se llama Faro.",
"Faro usa Python 3.14.",
"Faro usa SQLite.",
"El editor de Faro es VS Code.",
"Faro tiene pruebas unitarias con unittest.",
"El manual de Faro esta en https://example.net/faro.",
"El servidor de Faro ejecuta Debian.",
"El cliente movil Vela utiliza Flutter.",
"Vela sincroniza mediante HTTPS.",
"El tema de Vela tiene alto contraste.",
"Vela guarda conversaciones localmente.",
"El cliente de Vela compila para ARM64.",
"El icono de Vela es azul.",
"El proyecto Olmo tiene un sensor TMP117.",
"Olmo usa un ESP32.",
"Olmo publica mediciones cada 30 segundos.",
"Olmo utiliza MQTT.",
"El robot Olmo se alimenta con 5 V.",
"Olmo tiene un servo de 9 gramos.",
"El inventario de Pino es INV-7319.",
"Pino exporta archivos CSV.",
"Pino tiene un presupuesto de 2000 pesos.",
"Pino se entrega en octubre.",
]
def run():
    with tempfile.TemporaryDirectory(prefix="sw_desk_") as d:
        p=Path(d);u=UnifiedMemory(p/"f.db",p/"e.db",embedder=Embedder(),source_index=True,desk_priority=True)
        try:
            desk=u.desk_priority;m=u.continuity.explicit;ids=[]
            for j,text in enumerate(ROWS):
                chat=f"m{j}";u.record("p",chat,[{"message_id":"1","role":"user","content":text}])
                ids.append(m.save("p",chat,"1",text,chat)["item"]["id"])
            now=time.time()+10
            for i in ids[:2]:desk.pin("p",i,True,now=now)
            assert not u.index("p",limit=50)["error"]
            old=u.retrieve_semantic("p","numero de inventario Pino")
            rng=random.Random(20261204);rows=[]
            # Four usage phases. Old popular tasks occasionally recur.
            for day in range(60):
                group=(day//15)%4
                main=[range(2,8),range(8,14),range(14,20),range(20,24)][group]
                for turn in range(3):
                    t=now+day*DAY+turn*7200
                    target=ids[rng.choice(list(main) if rng.random()<.83 else list(range(2,24)))]
                    arms={}
                    for policy in ("energy","recent","frequency"):
                        start=time.perf_counter();r=desk.select("p",char_budget=1600,limit=8,now=t,policy=policy,include_legacy=False)
                        refs=[x["ref"] for x in r["items"]]
                        assert {f"explicit:{i}" for i in ids[:2]}<=set(refs)
                        assert r["item_chars"]<=1600
                        arms[policy]={"hit":f"explicit:{target}" in refs,"refs":refs,"ms":(time.perf_counter()-start)*1000}
                    rows.append({"day":day,"turn":turn,"target":target,"arms":arms})
                    desk.confirm_use("p",target,f"{day}:{turn}",now=t)
            new=u.retrieve_semantic("p","numero de inventario Pino")
            assert old["evidence"]==new["evidence"],"Desk priority changed retrieval"
            assert f"explicit:{ids[20]}" in new["explicit_semantic_refs"]
            metrics={k:{"hits":sum(r["arms"][k]["hit"] for r in rows),"median_ms":statistics.median(r["arms"][k]["ms"] for r in rows),"by_phase":[sum(r["arms"][k]["hit"] for r in rows if r["day"]//15==j) for j in range(4)]} for k in ("energy","recent","frequency")}
            return {"records":len(ROWS),"events":len(rows),"metrics":metrics,"rows":rows,"semantic_parity":True,"limits":{"char_budget":1600,"limit":8,"pinned":2}}
        finally:u.close();del u;gc.collect()
if __name__=="__main__":
    dest=Path(sys.argv[1]);assert not dest.exists();out=run()
    dest.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8");print("FINAL",json.dumps(out["metrics"]),"parity",out["semantic_parity"],flush=True)
