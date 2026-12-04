"""Diagnostic: compare broad, progressive and catalog-directed retrieval.
All methods share a single in-memory vector catalog and the same candidate pools.
No writes, no production databases, no expected labels used by the selector.
"""
import json,re,sqlite3,statistics,sys,time,unicodedata
from collections import defaultdict
from pathlib import Path
import requests,numpy as np
import corpus as original
import librarian_corpus as independent
from benchmark import Embedder,MODEL,norm,tokens,sw
from evidence import PROMPT,SCHEMA

LABEL={"A":"active","B":"basement","E":"conversation","T":"retired"}
HIST=r"\b(antes|anterior\w*|originalmente|antigu\w*|era|usaba|utilizaba|tenia|estaba)\b"
SOURCE=r"\b(conversacion|chat|charla|sesion|compartimos|compartio|anotamos)\b"
def folded(s):return "".join(c for c in unicodedata.normalize("NFKD",s.lower()) if not unicodedata.combining(c))

def prepare(corpus):
    embed=Embedder(model=MODEL)
    ids=[r[0] for r in corpus.ROWS];data={r[0]:r for r in corpus.ROWS}
    idx={i:j for j,i in enumerate(ids)}
    docs=embed.docs([r[2] for r in corpus.ROWS]);queries=embed.queries([q for _,q,_,_ in corpus.QUESTIONS])
    if not all(v is not None for v in docs+queries):raise RuntimeError("Incomplete embeddings")
    x=np.asarray(docs,dtype=np.float32)
    a=x[[idx[i] for i in ids if data[i][1]=="A"]]
    mu=a.mean(axis=0)*len(a)/(len(a)+sw.CENTER_PRIOR);mat=norm(x-mu)
    adj=defaultdict(set)
    for a,b in corpus.LINKS:adj[a].add(b);adj[b].add(a)
    cases=[]
    with sqlite3.connect(":memory:") as c:
        c.execute("CREATE VIRTUAL TABLE corpus USING fts5(id UNINDEXED, body, tokenize='unicode61 remove_diacritics 2')")
        c.executemany("INSERT INTO corpus VALUES (?,?)",[(i,data[i][2]) for i in ids])
        for (key,q,expected,forbidden),v in zip(corpus.QUESTIONS,queries):
            t=time.perf_counter();scores=mat@norm(np.asarray(v,dtype=np.float32)-mu)
            words=list(dict.fromkeys(tokens(q)));lex=c.execute("SELECT id FROM corpus WHERE corpus MATCH ? ORDER BY bm25(corpus)",(" OR ".join('"'+w+'"' for w in words),)).fetchall() if words else []
            lex=[i for i, in lex]
            past=bool(re.search(HIST,folded(q)));source=bool(re.search(SOURCE,folded(q)))
            eligible=["A","B","E"]+(["T"] if past else [])
            pools={};signal={}
            for level in eligible:
                allowed=[i for i in ids if data[i][1]==level]
                ranked=sorted(allowed,key=lambda i:(-scores[idx[i]],i))
                k=6 if level=="A" else 2
                chosen=ranked[:k]+[i for i in lex if i in allowed][:4 if level=="A" else 1]
                if level=="A":
                    for i in ranked[:3]:chosen+=sorted(adj[i]&set(allowed))
                pools[level]=list(dict.fromkeys(chosen))
                best=float(scores[idx[ranked[0]]]) if ranked else -1
                exact=any(re.search(r"\b[A-Z]{2,}-\d+\b",data[i][2]) and any(s.casefold() in q.casefold() for s in re.findall(r"\b[A-Z]{2,}-\d+\b",data[i][2])) for i in allowed)
                signal[level]=best+(0.55 if exact else 0)+(0.08 if level=="A" else 0)+(0.12 if level=="T" and past else 0)+(0.18 if level=="E" and source else 0)
            cases.append(dict(key=key,q=q,expected=expected,forbidden=forbidden,past=past,source=source,pools=pools,signal=signal,catalog_ms=round((time.perf_counter()-t)*1000,3)))
    return data,cases

def select(q,pool,data):
    t=time.perf_counter();payload=[{"id":i,"state":LABEL[data[i][1]],"text":data[i][2]} for i in pool]
    try:
        r=requests.post("http://localhost:11434/api/chat",json={"model":"nemotron-3.5-bolt:e4b","messages":[{"role":"system","content":PROMPT},{"role":"user","content":json.dumps({"question":q,"candidates":payload},ensure_ascii=False)}],"stream":False,"think":False,"format":SCHEMA,"options":{"temperature":0,"num_ctx":4096,"num_predict":128}},timeout=45)
        r.raise_for_status();out=json.loads(r.json()["message"]["content"]);ids=out["ids"];s=out["sufficient"]
        if type(s) is not bool or not isinstance(ids,list) or len(ids)>3 or len(set(ids))!=len(ids) or not all(i in pool for i in ids) or (s and not ids):raise ValueError("Invalid evidence")
        return dict(ids=ids if s else [],sufficient=s,error=None,seconds=round(time.perf_counter()-t,3))
    except Exception as e:
        return dict(ids=[],sufficient=False,error=str(e),seconds=round(time.perf_counter()-t,3))

def retrieve(case,data,method):
    pools=case["pools"];eligible=list(pools)
    if method=="broad":stages=[eligible]
    elif method=="progressive":stages=[[k] for k in eligible]
    else:
        order=sorted(eligible,key=lambda k:-case["signal"][k])
        # One catalog lookup; choose close or high-ranked locations together.
        # A current-state anchor is retained when a retired or conversation candidate leads.
        first=[order[0]]
        if len(order)>1 and case["signal"][order[0]]-case["signal"][order[1]]<.10:first.append(order[1])
        if "T" in first and "A" not in first:first.append("A")
        stages=[first]+[[k] for k in order if k not in first]
    visited=[];pool=[];trace=[]
    for stage in stages:
        visited+=stage;pool=list(dict.fromkeys(pool+[i for k in stage for i in pools[k]]))
        result=select(case["q"],pool,data)
        trace.append(dict(levels=visited.copy(),candidate_count=len(pool),**result))
        if result["error"]:break
        # Explicit history/source requests must not be answered early without consulting that source.
        required=("T" not in pools or "T" in visited) and (not case["source"] or "E" in visited)
        if result["sufficient"] and required:break
    return dict(ids=result["ids"],error=result["error"],sufficient=result["sufficient"],levels=visited,trace=trace,calls=len(trace),candidates=len(pool),transmitted=sum(r["candidate_count"] for r in trace),seconds=round(sum(r["seconds"] for r in trace),3))

def metrics(rows,method):
    yes=[r for r in rows if r["expected"]];no=[r for r in rows if not r["expected"]]
    def got(r):return set(r["methods"][method]["ids"])
    runs=[r["methods"][method] for r in rows]
    return dict(answerable=len(yes),hit=sum(bool(got(r)&set(r["expected"])) for r in yes),complete=sum(set(r["expected"])<=got(r) for r in yes),exact=sum(set(r["expected"])==got(r) for r in yes),forbidden=sum(bool(got(r)&set(r["forbidden"])) for r in rows),retired_current=sum(not r["past"] and any(i.startswith("t") for i in got(r)) for r in rows),abstain=sum(not got(r) and r["methods"][method]["error"] is None for r in no),unknown=len(no),errors=sum(bool(x["error"]) for x in runs),mean_calls=round(statistics.mean(x["calls"] for x in runs),2),mean_final_candidates=round(statistics.mean(x["candidates"] for x in runs),2),mean_transmitted_candidates=round(statistics.mean(x["transmitted"] for x in runs),2),mean_locations=round(statistics.mean(len(x["levels"]) for x in runs),2),median_seconds=round(statistics.median(x["seconds"] for x in runs),3))

def run(dest):
    start=time.perf_counter();report={"groups":{},"metrics":{},"limitations":["Synthetic corpora, hand-curated links, small samples, no persisted index or real storage routing measured.","Same global score computation and cached embeddings for every method; savings measure candidate exposure and LLM calls, not vector FLOPs.","Heuristic history/source routing; model sufficiency may be wrong."]}
    for name,corpus in [("independent",independent),("previous",original)]:
        data,cases=prepare(corpus);rows=[]
        for case in cases:
            row={**case,"methods":{}}
            for method in ["broad","progressive","indexed"]:
                row["methods"][method]=retrieve(case,data,method)
            rows.append(row)
            print(name,case["key"],json.dumps({m:{"ids":r["ids"],"calls":r["calls"],"levels":r["levels"],"error":r["error"]} for m,r in row["methods"].items()},ensure_ascii=True),flush=True)
            report["groups"][name]=rows
            report["metrics"][name]={m:metrics(rows,m) for m in row["methods"]}
            dest.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print("GROUP",name,json.dumps(report["metrics"][name]),flush=True)
    report["total_seconds"]=round(time.perf_counter()-start,2)
    dest.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print("DONE",report["total_seconds"],flush=True)
if __name__=="__main__":
    dest=Path(sys.argv[1])
    if dest.exists():raise FileExistsError(dest)
    run(dest)
