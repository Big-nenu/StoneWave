"""Opt-in single-query retrieval. Candidates, never verified answers.
No LLM, no waves, no write/energy changes. Separate historical evidence.
Fact BM25 and normalized vectors are reused in a scoped process-local index.
"""
import json, math, re, sqlite3, time, unicodedata
from contextlib import closing
import numpy as np
from episode_store import MAX_QUERY
from episode_search import unit
from unified_librarian import literals
from evidence_sources import annotations

STOP=set("que cual cuales como cuando donde el la los las de del un una se en y o a por para al es esta tiene era usa utiliza con su sus te me nos lo".split())
def words(text):
    s="".join(c for c in unicodedata.normalize("NFKD",text.casefold()) if not unicodedata.combining(c))
    return list(dict.fromkeys(t for t in re.findall(r"[^\W_]+",s) if t not in STOP and len(t)>1))
def factref(r):return r["location"]+":"+str(r["row_id"])
def msgref(r):return "message:"+json.dumps([r["conversation_id"],r["message_id"]],ensure_ascii=True,separators=(",",":"))
def excerpt_start(text,query,limit=800):
    if len(text)<=limit:return 0
    for term in sorted(literals(query)):
        i=text.casefold().find(term)
        if i>=0:return max(0,i-150)
    return 0

def excerpt(text,query,limit=800):
    start=excerpt_start(text,query,limit)
    return text[start:start+limit]

def search(memory,namespace,query,*,history=False,limit=12,lexical_limit=6,expand_links=True,semantic=True,cached=True):
    memory.store._scope(namespace)
    if not isinstance(query,str) or not query.strip() or len(query)>MAX_QUERY:raise ValueError("Invalid query")
    if type(limit) is not int or not 1<=limit<=20 or type(lexical_limit) is not int or not 0<=lexical_limit<=10:raise ValueError("Invalid limit")
    if any(type(x) is not bool for x in (history,expand_links,semantic,cached)):raise ValueError("Invalid option")
    started=time.perf_counter();errors=[];q=None;calls=0
    candidates={};literal_terms=literals(query);terms=words(query)
    embedding_started=time.perf_counter()
    if semantic:
        try:
            calls+=1;vec=memory.engine.embedder.queries([query])
            if not isinstance(vec,list) or len(vec)!=1:raise ValueError("Incomplete query embedding")
            q=unit(vec[0])
        except Exception as exc:errors.append("Embedding: "+str(exc))
    embedding_ms=(time.perf_counter()-embedding_started)*1000
    fact_rows,scores,history_scores,lex,histlex,exact,index_errors,profile=memory.fact_index.lookup(namespace,history,memory.engine.embedder.scheme,q,terms,literal_terms,lexical_limit,cached=cached)
    errors.extend(index_errors);episode_started=time.perf_counter()
    pending=memory.semantic.pending(namespace)
    if pending and semantic:errors.append(f"{pending} unindexed conversation messages")
    ep=None
    if q is not None:
        ep=memory.semantic.search(namespace,query,limit=20,query_vector=q)
        if ep.get("semantic_error"):errors.append("Episode semantic: "+ep["semantic_error"])
        if ep.get("lexical_error"):errors.append("Episode lexical: "+ep["lexical_error"])
    else:
        try:ep={"semantic":[],"lexical":memory.store.search(namespace,query,limit=20)}
        except ValueError as exc:errors.append("Episode lexical: "+str(exc));ep={"semantic":[],"lexical":[]}
    # Original messages are separate source type, not current facts.
    for hit in ep["semantic"]+ep["lexical"]:
        ref=msgref(hit)
        if ref in candidates:continue
        item=memory.store.read(namespace,hit["conversation_id"],hit["message_id"])
        if item is None:errors.append("Message disappeared during retrieval");continue
        text=item["content"];start=hit.get("match_start",0)
        literal=bool(literal_terms & literals(text))
        preview_start=excerpt_start(text,query) if literal or "match_start" not in hit else start
        preview=text[preview_start:preview_start+800]
        candidates[ref]={k:v for k,v in item.items() if k not in ("content","links")}
        candidates[ref].update(ref=ref,location="conversation",state="source",source_kind="message",excerpt=preview,characters=len(text))
        candidates[ref].update(annotations(memory.store,namespace,hit["conversation_id"],hit["message_id"],preview,preview_start))
        if literal:exact.append(ref)
    for hit in ep["semantic"]:
        ref=msgref(hit)
        if ref in candidates:scores[ref]=float(hit["semantic_score"])
    ep_lex=[msgref(hit) for hit in ep["lexical"] if msgref(hit) in candidates][:lexical_limit]
    profile["episode_ms"]=round((time.perf_counter()-episode_started)*1000,3)
    # Explicit user excerpts remain independently labeled. Derived claims not silently promoted.
    explicit=[]
    if terms and lexical_limit:
        matches=memory.continuity._matches(namespace,terms[:32],min(lexical_limit,10))
        for hit in matches["explicit"]["items"]:
            live=memory.continuity.explicit.read(namespace,hit["id"])
            if not live or not live["active"]:continue
            ref="explicit:"+str(live["id"]);text=live["text"]
            candidates[ref]={"ref":ref,"namespace":namespace,"location":"conversation","state":"source","source_kind":"explicit","entry_id":live["id"],"explicit_state":"active","role":"user","source":live["source"],"excerpt":excerpt(text,query),"characters":len(text)}
            explicit.append(ref)
            if literal_terms & literals(text):exact.append(ref)
    explicit_semantic_refs=[];explicit_historical_refs=[];explicit_pending=0
    if memory.explicit_semantic is not None and q is not None:
        try:
            hits=memory.explicit_semantic.search(namespace,q,history=history,limit=min(limit,6))
            explicit_pending=hits["pending"]
            if explicit_pending:errors.append(f"{explicit_pending} unindexed explicit memories")
            for arm,refs in (("active",explicit_semantic_refs),("historical",explicit_historical_refs)):
                for hit in hits[arm]:
                    live=memory.continuity.explicit.read(namespace,hit["id"])
                    if not live or live["active"]!=(arm=="active"):
                        errors.append("Explicit memory changed during retrieval");continue
                    ref="explicit:"+str(live["id"]);text=live["text"]
                    candidates[ref]={"ref":ref,"namespace":namespace,"location":"conversation","state":"source" if live["active"] else "retired","source_kind":"explicit","entry_id":live["id"],"explicit_state":"active" if live["active"] else "retired","role":"user","source":live["source"],"excerpt":excerpt(text,query),"characters":len(text)}
                    candidates[ref]["explicit_cosine"]=hit["cosine"]
                    refs.append(ref)
                    if literal_terms & literals(text) and ref not in exact:exact.append(ref)
        except Exception as exc:errors.append("Explicit semantic: "+str(exc))
    explicit=list(dict.fromkeys(explicit_semantic_refs+explicit))
    primary=sorted(scores,key=lambda i:(-scores[i],i))[:limit]
    historical=sorted(history_scores,key=lambda i:(-history_scores[i],i))[:limit]
    # Expansion from active links, separately labeled and bounded; not a ranking boost.
    related=[]
    if expand_links:
        seeds=[int(r.split(":")[1]) for r in primary[:3] if r.startswith("library:")]
        if seeds:
            marks=",".join("?" for _ in seeds)
            with closing(sqlite3.connect(memory.db)) as c:
                links=c.execute(f"SELECT l.fact_a,l.fact_b,l.sim FROM links l JOIN facts a ON a.id=l.fact_a JOIN facts b ON b.id=l.fact_b WHERE a.namespace=? AND b.namespace=? AND l.kind!='contradice' AND (l.fact_a IN ({marks}) OR l.fact_b IN ({marks})) ORDER BY l.sim DESC,l.fact_a,l.fact_b",(namespace,namespace,*seeds,*seeds)).fetchall()
            for a,b,s in links:
                for parent,child in ((a,b),(b,a)):
                    ref=f"library:{child}"
                    if parent in seeds and ref in fact_rows and ref not in primary and ref not in [x["ref"] for x in related]:
                        related.append({"ref":ref,"from_ref":f"library:{parent}","link_score":s})
                        if len(related)>=4:break
                if len(related)>=4:break
    allrefs=list(dict.fromkeys(primary+historical+lex+histlex+ep_lex+explicit+explicit_historical_refs+exact[:10]+[x["ref"] for x in related]))
    evidence=[]
    for ref in allrefs:
        if ref in fact_rows:
            r=fact_rows[ref];text=r["content"]
            item={k:r[k] for k in ("location","row_id","state","energy","original_id","created_at","source","replaced_by")}
            item.update(ref=ref,namespace=namespace,excerpt=excerpt(text,query),characters=len(text),source_kind="fact")
        else:item=candidates[ref].copy()
        item["cosine"]=item.pop("explicit_cosine",scores.get(ref,history_scores.get(ref)))
        item["literal_match"]=ref in exact
        evidence.append(item)
    profile["embedding_ms"]=round(embedding_ms,3)
    return {"profile":profile,"namespace":namespace,"status":"partial" if errors or len(exact)>10 else "candidates","semantic_refs":primary,"historical_refs":historical,"lexical_fact_refs":lex,"historical_lexical_refs":histlex,"lexical_message_refs":ep_lex,"explicit_refs":explicit,"explicit_semantic_refs":explicit_semantic_refs,"explicit_historical_refs":explicit_historical_refs,"explicit_pending":explicit_pending,"literal_refs":exact[:10],"literal_truncated":len(exact)>10,"related":related,"evidence":evidence,"embedding_calls":calls,"pending_messages":pending,"errors":errors,"elapsed_ms":round((time.perf_counter()-started)*1000,3),"sufficient":None,"policy":"Unverified candidates, not an answer. Historical records are never current facts; original messages are sources, not confirmed facts. Independent snapshots; no memory writes."}
