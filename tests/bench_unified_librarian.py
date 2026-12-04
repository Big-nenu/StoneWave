"""Local model benchmark using previous frozen synthetic corpora; no production data."""
import sys,json,time,sqlite3,tempfile,gc,statistics,re
from pathlib import Path
from contextlib import closing
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.append(str(ROOT.parent/"Research"/"stonewave"/"R005-waves"))
from unified_memory import UnifiedMemory
from llm import Embedder
import corpus as previous
import librarian_corpus as independent
HIST=r"\b(antes|anterior\w*|originalmente|antigu\w*|era|usaba|utilizaba|tenia|estaba)\b"
def run(corpus):
    with tempfile.TemporaryDirectory(prefix="sw_recall_real_") as d:
        f=Path(d)/"facts.db";e=Path(d)/"episodes.db";embed=Embedder(model="embeddinggemma-2:270m")
        u=UnifiedMemory(f,e,embedder=embed)
        try:
            facts=[r for r in corpus.ROWS if r[1]!="E"];vec=embed.docs([r[2] for r in facts]);assert all(v is not None for v in vec)
            ids={};refmap={}
            with closing(sqlite3.connect(f)) as c:
                for j,((i,loc,t,energy),v) in enumerate(zip(facts,vec),1):
                    ids[i]=j;v=json.dumps(v)
                    if loc=="A":
                        c.execute("INSERT INTO facts(id,namespace,content,energy,embedding,last_used,pinned,created_at,source) VALUES(?,?,?,?,?,?,?,?,?)",(j,"test",t,energy,v,1,0,1,i));refmap[f"library:{j}"]=i
                    elif loc=="B":
                        c.execute("INSERT INTO archived_facts(id,namespace,content,energy,embedding,reason,original_fact_id,created_at,source) VALUES(?,?,?,?,?,?,?,?,?)",(j,"test",t,energy,v,"desuso",j,1,i));refmap[f"basement:{j}"]=i
                    else:
                        c.execute("INSERT INTO trash(id,namespace,content,energy,embedding,reason,deleted_at) VALUES(?,?,?,?,?,?,?)",(j,"test",t,energy,v,"reemplazado",1));refmap[f"trash:{j}"]=i
                for a,b in corpus.LINKS:c.execute("INSERT INTO links VALUES(?,?,?,?)",(ids[a],ids[b],.7,"relacionado"))
                c.commit()
            for i,loc,t,_ in corpus.ROWS:
                if loc=="E":u.record("test","chat-"+i,[{"message_id":"1","role":"user","content":t}]);refmap['message:'+json.dumps(["chat-"+i,"1"],separators=(",",":"))]=i
            assert not u.index("test")["error"]
            u.record("other","private",[{"message_id":"1","role":"user","content":"PRIVATE_MARKER_913"}]);u.index("other")
            before=u._catalog("test");rows=[]
            for key,q,expected,forbidden in corpus.QUESTIONS:
                h=bool(re.search(HIST,q.lower()));r=u.recall("test",q,history=h)
                selected=[refmap.get(x,x) for x in r["selected"]];packet=[refmap.get(x["ref"],x["ref"]) for x in r["evidence"]]
                row=dict(id=key,q=q,expected=expected,forbidden=forbidden,selected=selected,packet=packet,status=r["status"],sufficient=r["sufficient"],error=r["error"],retrieval_errors=r["retrieval_errors"],visited=r["visited"],calls=len(r["trace"]),seconds=r["total_seconds"],scope_ok="PRIVATE_MARKER" not in json.dumps(r),history=h)
                rows.append(row);print(json.dumps(row,ensure_ascii=True),flush=True)
            yes=[r for r in rows if r["expected"]];no=[r for r in rows if not r["expected"]]
            m={"answerable":len(yes),"selected_hit":sum(bool(set(r["expected"])&set(r["selected"])) for r in yes),"selected_complete":sum(set(r["expected"])<=set(r["selected"]) for r in yes),"packet_hit":sum(bool(set(r["expected"])&set(r["packet"])) for r in yes),"packet_complete":sum(set(r["expected"])<=set(r["packet"]) for r in yes),"unknown":len(no),"abstain":sum(r["status"]=="insufficient" and not r["packet"] for r in no),"forbidden":sum(bool(set(r["forbidden"])&set(r["packet"])) for r in rows),"errors":sum(r["status"]=="partial" for r in rows),"scope_ok":all(r["scope_ok"] for r in rows),"no_mutation":before==u._catalog("test"),"calls":sum(r["calls"] for r in rows),"median_seconds":statistics.median(r["seconds"] for r in rows)}
            return {"rows":rows,"metrics":m}
        finally:u.close();del u;gc.collect()
if __name__=="__main__":
    dest=Path(sys.argv[1]);assert not dest.exists();out={}
    for name,c in [("independent",independent),("previous",previous)]:
        out[name]=run(c);dest.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
        print("GROUP",name,json.dumps(out[name]["metrics"]),flush=True)
