"""R004: topic discovery. Only texts are used for clustering; labels score results.
Calibrate thresholds on CAL; hold out TEST, then insert NOVEL sequentially.
No changes to StoneWave, no external service other than local Ollama.
"""
import collections,itertools,json,math,random,re,sys,time
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/"StoneWave-unified"))
from llm import Embedder
from corpus import CAL,TEST,NOVEL,MULTI,AMBIG

WORD=re.compile(r"[^\W\d_][\w-]*",re.UNICODE)
def anchors(texts):
    # No project vocabulary or manually supplied aliases. Candidate entity tokens
    # must occur capitalized outside the first word at least once in visible corpus.
    tokens=[WORD.findall(t) for t in texts]
    internal={w for row in tokens for w in row[1:] if w[0].isupper() and len(w)>2}
    rows=[{w.casefold() for w in row if w in internal} for row in tokens]
    df=collections.Counter(w for row in rows for w in row)
    vocab={w for w,n in df.items() if n>=2 and n<len(rows)*.8}
    weights={w:1+math.log((len(rows)+1)/(df[w]+1)) for w in vocab}
    rows=[r&vocab for r in rows]
    result=np.zeros((len(rows),len(rows)),np.float32)
    for i,a in enumerate(rows):
        for j in range(i,len(rows)):
            b=rows[j];union=a|b
            s=sum(weights[w] for w in a&b)/sum(weights[w] for w in union) if union else 0.
            result[i,j]=result[j,i]=s
    return result,rows
def matrix(texts,v,method,weight=0.5):
    semantic=np.clip(v@v.T,0,1)
    if method=="semantic":return semantic
    lex,_=anchors(texts)
    if method=="entities":return lex
    return weight*semantic+(1-weight)*lex

def cluster(sim,threshold):
    # Average-linkage, deterministic merge; never receives labels or topic count.
    groups=[[i] for i in range(len(sim))]
    a=sim.copy();np.fill_diagonal(a,-1)
    while len(groups)>1:
        i,j=np.unravel_index(np.argmax(a),a.shape)
        if a[i,j]<threshold:break
        if i>j:i,j=j,i
        ni,nj=len(groups[i]),len(groups[j])
        merged=(a[i]*ni+a[j]*nj)/(ni+nj)
        groups[i]+=groups[j];groups.pop(j)
        a[i,:]=merged;a[:,i]=merged
        a=np.delete(np.delete(a,j,axis=0),j,axis=1);np.fill_diagonal(a,-1)
    return groups

def score(groups,labels):
    assignments={i:k for k,g in enumerate(groups) for i in g}
    tp=fp=fn=0
    for i,j in itertools.combinations(range(len(labels)),2):
        same=labels[i]==labels[j];pred=assignments[i]==assignments[j]
        tp+=same and pred;fp+=not same and pred;fn+=same and not pred
    p=tp/(tp+fp) if tp+fp else 0.;r=tp/(tp+fn) if tp+fn else 0.
    return {"clusters":len(groups),"precision":p,"recall":r,"f1":2*p*r/(p+r) if p+r else 0.,
            "purity":sum(collections.Counter(labels[i] for i in g).most_common(1)[0][1] for g in groups)/len(labels),
            "composition":[dict(collections.Counter(labels[i] for i in g)) for g in groups]}
def shuffled(rows,seed):
    rows=list(rows);random.Random(seed).shuffle(rows);return rows
def embed(model,rows):
    values=[]
    for i in range(0,len(rows),16):
        batch=model.docs([r["text"] for r in rows[i:i+16]])
        if any(x is None for x in batch):raise RuntimeError("Embedding failed")
        values.extend(batch)
    v=np.asarray(values,np.float32);norm=np.linalg.norm(v,axis=1,keepdims=True)
    if not np.isfinite(v).all() or (norm==0).any():raise RuntimeError("Bad vectors")
    return v/norm
def run():
    cal=shuffled(CAL,713);test=shuffled(TEST,915);novel=shuffled(NOVEL,513)
    rows=cal+test+novel+MULTI+[{"text":t} for t in AMBIG]
    model=Embedder();start=time.perf_counter();v=embed(model,rows);embed_ms=(time.perf_counter()-start)*1000
    print("EMBEDDED",len(rows),"ms",round(embed_ms,1),flush=True)
    c=len(cal);n=len(test);m=len(novel);cv=v[:c];tv=v[c:c+n];ev=v[c:]
    ct=[r["text"] for r in cal];tl=[r["label"] for r in test];tt=[r["text"] for r in test]
    results={}
    for method,weights in [("semantic",[1.]),("entities",[0.]),("hybrid",[.25,.5,.75])]:
        grid=[]
        for weight in weights:
            sim=matrix(ct,cv,method,weight)
            for threshold in np.arange(.10,.96,.025):
                groups=cluster(sim,float(threshold));s=score(groups,[r["label"] for r in cal])
                grid.append((s["f1"],s["precision"],float(threshold),weight,s))
        # Conservative tie-breaking, no target number of clusters.
        _,_,threshold,weight,cal_score=max(grid,key=lambda x:x[:3])
        groups=cluster(matrix(tt,tv,method,weight),threshold);base=score(groups,tl)
        current=[list(g) for g in groups];stream=list(test);events=[]
        for k,r in enumerate(novel):
            stream.append(r);i=n+k
            sim=matrix([x["text"] for x in stream],ev[:i+1],method,weight)
            ranks=sorted([(float(np.mean(sim[i,g])),j) for j,g in enumerate(current)],reverse=True)
            best,j=ranks[0];created=best<threshold
            if created:current.append([i]);j=len(current)-1
            else:current[j].append(i)
            events.append({"text":r["text"],"created":bool(created),"score":best,"group":j})
        final=score(current,tl+[r["label"] for r in novel])
        novel_groups=[g for g in current if any(i>=n for i in g)]
        novel_metrics={"new_clusters":sum(e["created"] for e in events),"novel_in_pure_groups":sum(i>=n for g in novel_groups if all(j>=n for j in g) for i in g),"largest_pure_novel_group":max([len(g) for g in novel_groups if all(j>=n for j in g)] or [0])}
        # Cross-topic activation: use held-out dual-topic messages, read only.
        # A cluster is identified by its majority label for scoring only.
        labels=tl+[r["label"] for r in novel]
        majority=[collections.Counter(labels[i] for i in g).most_common(1)[0][0] for g in current]
        multi=[]
        for k,r in enumerate(MULTI+[{"text":t,"labels":[]} for t in AMBIG]):
            i=n+m+k;visible=[x["text"] for x in stream]+[r["text"]]
            vv=np.vstack((ev[:n+m],ev[i]))
            sim=matrix(visible,vv,method,weight)
            ranked=sorted([(float(np.mean(sim[-1,g])),j) for j,g in enumerate(current)],reverse=True)
            active=[{"label":majority[j],"score":s} for s,j in ranked if s>=threshold][:2]
            multi.append({"text":r["text"],"expected":r["labels"],"active":active})
        res={"threshold":threshold,"semantic_weight":weight,"calibration":cal_score,"test":base,"after_novel":final,"novel":novel_metrics,"stream":events,
             "cross_topic":{"both":sum(set(r["expected"])<={x["label"] for x in r["active"]} for r in multi[:len(MULTI)]),
                            "ambiguous_activated":sum(bool(r["active"]) for r in multi[len(MULTI):]),"rows":multi}}
        results[method]=res
        print(method,"threshold",round(threshold,3),"weight",weight,"cal F1",round(cal_score["f1"],3),"test",base,"novel",novel_metrics,"cross",res["cross_topic"]["both"],"ambig",res["cross_topic"]["ambiguous_activated"],flush=True)
    return {"model":model.scheme,"counts":{"cal":c,"test":n,"novel":m,"multi":len(MULTI),"ambiguous":len(AMBIG)},"embedding_ms":embed_ms,"results":results}
if __name__=="__main__":
    dest=Path(sys.argv[1]);assert not dest.exists()
    out=run();dest.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
