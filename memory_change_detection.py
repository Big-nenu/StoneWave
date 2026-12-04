"""Read-only change discovery. Relevance is not a replacement decision.
Reuses unified retrieval; enriches matched message sources with active excerpts.
No model-generated text, no writes, no promotion or retirement.
"""
from contextlib import closing
from episode_store import MAX_QUERY

def discover(memory,namespace,conversation_id,message_id,*,limit=12,semantic=True):
    memory.store._scope(namespace,conversation_id,required=True)
    if type(limit) is not int or not 1<=limit<=20:raise ValueError("Invalid limit")
    if type(semantic) is not bool:raise ValueError("Invalid semantic option")
    source=memory.store.read(namespace,conversation_id,message_id)
    if not source or source["role"]!="user":raise ValueError("User source required")
    if len(source["content"])>MAX_QUERY:
        return {"status":"review","candidates":[],"reason":"Message exceeds query budget","mutation":False}
    packet=memory.retrieve_semantic(namespace,source["content"],limit=limit,semantic=semantic)
    # Rank references only. Prioritize active explicit excerpts from top source messages.
    evidence={x["ref"]:x for x in packet["evidence"]}
    active=[];seen=set()
    with closing(memory.store._connect()) as c:
        c.execute("BEGIN")
        for ref in dict.fromkeys(packet["semantic_refs"]+packet["lexical_fact_refs"]+packet["explicit_refs"]+packet["lexical_message_refs"]):
            x=evidence[ref]
            if x["source_kind"]=="fact" and x["state"] in ("active","archived"):
                if ref not in seen:
                    active.append({"ref":ref,"text":x["excerpt"],"state":x["state"],"signal":"fact_retrieval","cosine":x["cosine"],"source":x.get("source")});seen.add(ref)
            elif x["source_kind"] in ("message","explicit"):
                src=x if x["source_kind"]=="message" else x["source"]
                if src["conversation_id"]==conversation_id and src["message_id"]==message_id:continue
                rows=c.execute("""SELECT e.id FROM episode_explicit e JOIN episode_messages m ON m.id=e.source_id
                     WHERE e.namespace=? AND m.namespace=e.namespace AND m.conversation_id=? AND m.message_id=?
                     AND NOT EXISTS(SELECT 1 FROM episode_explicit_retired r WHERE r.entry_id=e.id)
                     ORDER BY e.id LIMIT 21""",(namespace,src["conversation_id"],src["message_id"])).fetchall()
                for row in rows[:20]:
                    eid=row[0];key=f"explicit:{eid}"
                    if key in seen:continue
                    item=memory.continuity.explicit._item(memory.continuity.explicit._row(c,namespace,eid))
                    active.append({"ref":key,"text":item["text"],"state":"active","signal":"source_retrieval" if x["source_kind"]=="message" else "explicit_lexical","cosine":x["cosine"],"source":item["source"]});seen.add(key)
                if len(rows)>20:packet["errors"].append("Source has more than 20 active excerpts")
    # Discovery intentionally does not infer actions. Exact duplicate is a hint, not a write.
    for x in active:
        x["exact_repeat"]=x["text"]==source["content"]
        x["possible_change"]=True
    return {"namespace":namespace,"source":source,"status":"partial" if packet["status"]!="candidates" or packet["errors"] or len(active)>limit else "candidates",
            "candidates":active[:limit],"candidate_count":len(active),"embedding_calls":packet["embedding_calls"],"errors":packet["errors"],
            "mutation":False,"policy":"Related active records only. A related record is not a contradiction. No replacement has been authorized."}
