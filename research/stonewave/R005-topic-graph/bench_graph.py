"""R005: compare global search, project identity routing, and branch/graph expansion.
Only synthetic data. No SW motor writes. Labels used only for scoring and calibration.
"""
import collections,itertools,json,math,random,re,statistics,sys,time
from pathlib import Path
import numpy as np
from corpus import CAL,TEST,QUERIES
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"StoneWave-unified"))
from llm import Embedder
WORD=re.compile(r"[^\W\d_][\w-]*",re.UNICODE)
def normalized(v):
    x=np.asarray(v,dtype=np.float32)
    if not np.isfinite(x).all() or x.ndim!=2:raise ValueError("Bad embeddings")
    n=np.linalg.norm(x,axis=1,keepdims=True)
    if (n==0).any():raise ValueError("Zero embeddings")
    return x/n
def embed(model,texts,query=False):
    vals=[]
    for i in range(0,len(texts),16):
        batch=(model.queries if query else model.docs)(texts[i:i+16])
        if len(batch)!=len(texts[i:i+16]) or any(x is None for x in batch):raise RuntimeError("Embedding failure")
        vals.extend(batch)
    return normalized(vals)
def discover(texts):
    tokens=[WORD.findall(t) for t in texts]
    vocab={w.casefold() for row in tokens for w in row[1:] if w[0].isupper() and len(w)>2}
    presence=[{w.casefold() for w in row}&vocab for row in tokens]
    counts=collections.Counter(x for row in presence for x in row)
    uncovered=set(range(len(texts)));roots=[]
    for w,n in sorted(counts.items(),key=lambda x:(-x[1],x[0])):
        members={i for i,row in enumerate(presence) if w in row}
        new=members&uncovered
        if n>=3 and len(new)>=3 and len(new)/n>=.6:
            roots.append(w);uncovered-=members
    groups={w:[] for w in roots}
    for i,p in enumerate(presence):
        m=p&set(roots)
        if len(m)==1:groups[next(iter(m))].append(i)
    return {w:g for w,g in groups.items() if g},presence
def strip_root(text,root):
    return re.sub(r"\b"+re.escape(root)+r"\b","",text,flags=re.I).strip(" :,.")
def cluster(v,threshold):
    a=v@v.T;np.fill_diagonal(a,-2)
    groups=[[i] for i in range(len(v))]
    while len(groups)>1:
        i,j=np.unravel_index(np.argmax(a),a.shape)
        if a[i,j]<threshold:break
        if i>j:i,j=j,i
        ni,nj=len(groups[i]),len(groups[j]);merged=(a[i]*ni+a[j]*nj)/(ni+nj)
        groups[i]+=groups[j];groups.pop(j);a[i,:]=merged;a[:,i]=merged
        a=np.delete(np.delete(a,j,axis=0),j,axis=1);np.fill_diagonal(a,-2)
    return groups
def branches(groups,v,t):
    return {w:[[g[i] for i in z] for z in cluster(v[g],t)] for w,g in groups.items()}
def pair_f1(groups,rows):
    assigned={i:(w,k) for w,z in groups.items() for k,g in enumerate(z) for i in g}
    tp=fp=fn=0
    for i,j in itertools.combinations(range(len(rows)),2):
        same=(rows[i]["root"],rows[i]["branch"])==(rows[j]["root"],rows[j]["branch"])
        pred=i in assigned and j in assigned and assigned[i]==assigned[j]
        tp+=same and pred;fp+=not same and pred;fn+=same and not pred
    return {"precision":tp/(tp+fp) if tp+fp else 0,"recall":tp/(tp+fn) if tp+fn else 0,"f1":2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else 0,"branches":sum(map(len,groups.values()))}
def masks(rows,groups):
    identity={i:w for w,g in groups.items() for i in g}
    return [strip_root(r["text"],identity[i]) if i in identity else r["text"] for i,r in enumerate(rows)]
def prepare(model,rows):
    rows=list(rows);random.Random(753).shuffle(rows)
    texts=[r["text"] for r in rows];g,p=discover(texts)
    v=embed(model,texts);mv=embed(model,masks(rows,g))
    return rows,g,p,v,mv
def links(groups,branches,presence):
    roots=set(groups);nodes=collections.defaultdict(set)
    for root,bs in branches.items():
        for k,ids in enumerate(bs):
            for i in ids:
                for word in presence[i]-roots:nodes[word].add((root,k))
    return {w:sorted(x) for w,x in nodes.items() if len({root for root,k in x})>=2}
def metrics(items,arm,kind):
    rr=[x for x in items if x["kind"]==kind];known=[x for x in rr if x["expected"]]
    return {"n":len(rr),"hit1":sum(x["arms"][arm]["refs"][0] in x["expected"] for x in known),"complete3":sum(set(x["expected"])<=set(x["arms"][arm]["refs"]) for x in known),"all_found":sum(len(set(x["expected"])&set(x["arms"][arm]["refs"])) for x in known),"expected":sum(len(x["expected"]) for x in known),"median_ms":statistics.median(x["arms"][arm]["ms"] for x in rr)}
def run():
    model=Embedder();start=time.perf_counter();cal,cg,cp,cv,cm=prepare(model,CAL)
    config={}
    for name,v in [("full",cv),("masked",cm)]:
        candidates=[]
        for t in np.arange(.45,.91,.025):
            s=pair_f1(branches(cg,v,float(t)),cal)
            candidates.append((s["f1"],s["precision"],float(t),s))
        _,_,t,s=max(candidates,key=lambda x:x[:3]);config[name]={"threshold":t,"cal":s}
    rows,g,p,v,mv=prepare(model,TEST)
    for name,a in [("full",v),("masked",mv)]:
        b=branches(g,a,config[name]["threshold"])
        config[name]["test"]=pair_f1(b,rows)
        config[name]["composition"]={w:[dict(collections.Counter(rows[i]["branch"] for i in ids)) for ids in bs] for w,bs in b.items()}
    b=branches(g,mv,config["masked"]["threshold"]);concepts=links(g,b,p)
    print("BRANCHES",json.dumps(config),flush=True);print("SHARED",concepts,flush=True)
    qs=[q for q,e in QUERIES];qv=embed(model,qs,True)
    masked_q=[re.sub(r"\b(?:"+"|".join(map(re.escape,g))+r")\b","",q,flags=re.I) for q in qs]
    mqv=embed(model,masked_q,True)
    embed_ms=(time.perf_counter()-start)*1000
    items=[];root_of={i:w for w,ids in g.items() for i in ids}
    for (q,expected),q1,q2 in zip(QUERIES,qv,mqv):
        raw=v@q1;local=mv@q2
        words={x.casefold() for x in WORD.findall(q)}
        roots=words&set(g)
        connected={n for w in words for n in concepts.get(w,[])}
        kind="unknown" if not expected else "cross" if len(expected)>1 else "single"
        arms={}
        for mode in ("global","identity","branch_hard","graph_soft"):
            t0=time.perf_counter();score=raw.copy();eligible=list(range(len(rows)))
            if mode in ("identity","branch_hard") and roots:
                eligible=[i for i in eligible if root_of.get(i) in roots]
            if mode=="branch_hard" and roots:
                eligible=[]
                for w in roots:
                    best=max(b[w],key=lambda ids:float(np.mean(local[ids])))
                    eligible.extend(best)
            if mode=="graph_soft":
                # Explicit identities bias but never exclude. Shared terms expand
                # only one hop; branch score is a small bonus, not a relevance gate.
                for w in roots:
                    for i in g[w]:score[i]+=.05
                nodes=set(connected)
                for w in roots:
                    k=max(range(len(b[w])),key=lambda k:float(np.mean(local[b[w][k]])))
                    nodes.add((w,k))
                for w,k in nodes:
                    for i in b[w][k]:score[i]+=.025
            ranked=sorted(eligible,key=lambda i:(-float(score[i]),i))[:3]
            arms[mode]={"refs":[rows[i]["id"] for i in ranked],"ms":(time.perf_counter()-t0)*1000}
        items.append({"query":q,"expected":expected,"kind":kind,"roots":sorted(roots),"linked_branches":[list(n) for n in sorted(connected)],"arms":arms})
    result={mode:{kind:metrics(items,mode,kind) for kind in ("single","cross","unknown")} for mode in ("global","identity","branch_hard","graph_soft")}
    print("RETRIEVAL",json.dumps(result),flush=True)
    return {"counts":{"cal":len(cal),"test":len(rows),"queries":len(items)},"model":model.scheme,"embedding_ms":embed_ms,"roots":{w:len(ids) for w,ids in g.items()},"branch_config":config,"concept_links":{w:[list(n) for n in x] for w,x in concepts.items()},"metrics":result,"queries":items}
if __name__=="__main__":
    dest=Path(sys.argv[1]);assert not dest.exists()
    dest.write_text(json.dumps(run(),ensure_ascii=False,indent=2),encoding="utf-8")
