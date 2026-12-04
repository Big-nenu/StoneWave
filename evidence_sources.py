"""Scoped, on-demand original evidence reads and explicit-memory lineage.
No inference, no promotion, no writes. Retired excerpts do not invalidate whole messages.
"""
import json,sqlite3
from contextlib import closing

def annotations(store,namespace,conversation_id,message_id,preview,offset=0):
    """Mark even partially visible explicit quotes; never return hidden text."""
    with closing(store._connect()) as c:
        rows=c.execute("""SELECT e.id,e.quote,e.replaces_id,m.content,
             EXISTS(SELECT 1 FROM episode_explicit_retired r WHERE r.entry_id=e.id) AS retired
             FROM episode_explicit e JOIN episode_messages m ON m.id=e.source_id
             WHERE e.namespace=? AND m.namespace=e.namespace AND m.conversation_id=? AND m.message_id=?
             ORDER BY e.id LIMIT 101""",(namespace,conversation_id,message_id)).fetchall()
    items=[];truncated=len(rows)>100;end=offset+len(preview)
    for r in rows[:100]:
        if r["content"][offset:end]!=preview:
            truncated=True;continue
        quote=r["quote"];pos=r["content"].find(quote)
        while pos>=0:
            lo=max(pos,offset);hi=min(pos+len(quote),end)
            if lo<hi:
                partial=(lo!=pos or hi!=pos+len(quote))
                items.append({"ref":f"explicit:{r['id']}","state":"retired" if r["retired"] else "active",
                    "quote":r["content"][lo:hi],"replaces_id":r["replaces_id"],"partial_quote":partial,"offset":lo-offset})
                if len(items)>=100:return {"explicit_annotations":items,"annotations_truncated":True}
            pos=r["content"].find(quote,pos+max(1,len(quote)))
    return {"explicit_annotations":items,"annotations_truncated":truncated}

def read(memory,namespace,ref,*,history=False,offset=0,limit=8000):
    memory.store._scope(namespace)
    if type(history) is not bool or type(offset) is not int or offset<0 or type(limit) is not int or not 1<=limit<=8000:raise ValueError("Invalid read options")
    if not isinstance(ref,str) or len(ref)>1024 or ":" not in ref:raise ValueError("Invalid evidence ref")
    loc,key=ref.split(":",1)
    missing={"status":"missing","ref":ref}
    if loc=="message":
        ids=json.loads(key)
        if not isinstance(ids,list) or len(ids)!=2 or any(not isinstance(v,str) for v in ids):raise ValueError("Invalid message ref")
        item=memory.store.read(namespace,*ids)
        if not item:return missing
        text=item.pop("content")
        meta={**item,"state":"source","source_kind":"message"}
        meta.update(annotations(memory.store,namespace,*ids,text[offset:offset+limit],offset))
    else:
        if loc not in ("library","basement","trash","explicit") or not key.isascii() or not key.isdecimal() or not 0<int(key)<=2**63-1:raise ValueError("Invalid evidence ref")
        if loc=="explicit":
            item=memory.continuity.explicit.read(namespace,int(key))
            if not item or (not item["active"] and not history):return missing
            text=item.pop("text");meta={**item,"state":"source" if item["active"] else "retired","source_kind":"explicit","explicit_state":"active" if item["active"] else "retired"}
        else:
            with closing(sqlite3.connect(memory.db)) as c:
                c.row_factory=sqlite3.Row
                r=c.execute("""SELECT location,row_id,namespace,content,state,energy,original_id,created_at,source,replaced_by
                    FROM unified_catalog_v1 WHERE namespace=? AND location=? AND row_id=?""",(namespace,loc,int(key))).fetchone()
            if not r or r["state"] not in ({"active","archived","retired"} if history else {"active","archived"}):return missing
            meta=dict(r);text=meta.pop("content");meta["source_kind"]="fact"
    end=min(len(text),offset+limit)
    return {"status":"ok","ref":ref,"item":{**meta,"content":text[offset:end],"characters":len(text),"offset":offset,"next_offset":end if end<len(text) else None},
            "policy":"Original evidence; source state is not proof of truth. Retired excerpts in raw messages are historical; unrelated text in the same message may remain valid."}
