"""Host-approved atomic batch of changes to explicit memories.
Only the source message and active targets determine a transaction.
No model, automatic approval, or cross-database writes.
"""
import hashlib,json,time
from contextlib import closing
from copy import deepcopy
from episode_store import _identifier
from memory_change_plan import prepare

def prepare_batch(memory,namespace,conversation_id,message_id,proposals):
    if not isinstance(proposals,list) or not 1<=len(proposals)<=12:
        raise ValueError("Expected 1 to 12 proposals")
    plans=[prepare(memory,namespace,conversation_id,message_id,p) for p in proposals]
    source=plans[0]["source"]
    if any(p["source"]!=source for p in plans):raise ValueError("Source changed")
    targets=[p["target"] for p in plans if p["target"] is not None]
    if len(targets)!=len(set(targets)):raise ValueError("Repeated target")
    quotes=[p["quote"] for p in plans if p["action"] in ("add","replace")]
    if len(quotes)!=len(set(quotes)):raise ValueError("Repeated new excerpt")
    return {"namespace":namespace,"source":source,"plans":plans,"verified":False}

def apply_batch(memory,batch,request_id,confirm):
    """All changes commit together or none do. Unresolved review blocks the batch."""
    _identifier(request_id,"request_id",120)
    batch=deepcopy(batch)
    ns=batch["namespace"];src=batch["source"];plans=batch["plans"]
    if not isinstance(plans,list) or not 1<=len(plans)<=12:raise ValueError("Invalid batch")
    if any(p["action"]=="review" for p in plans):return {"status":"review","ids":[]}
    proposals=[{k:p[k] for k in ("action","target","quote","carry")} for p in plans]
    digest=hashlib.sha256(json.dumps(batch,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    prefix="batch:"+request_id
    store=memory.store
    def existing(c):
        prev=c.execute("SELECT digest,ids FROM episode_change_requests_v1 WHERE namespace=? AND request_id=?",(ns,prefix)).fetchone()
        if not prev:return None
        if prev["digest"]!=digest:raise ValueError("Conflicting request")
        ids=json.loads(prev["ids"])
        live=[memory._row(c,ns,i) for i in ids]
        return {"status":"existing" if all(r and not r["retired"] for r in live) else "previously_applied","ids":ids}
    with closing(store._connect()) as c,c:
        c.execute("""CREATE TABLE IF NOT EXISTS episode_change_requests_v1(
          namespace TEXT NOT NULL,request_id TEXT NOT NULL,digest TEXT NOT NULL,
          source_id INTEGER NOT NULL REFERENCES episode_messages(id) ON DELETE CASCADE,
          ids TEXT NOT NULL,PRIMARY KEY(namespace,request_id))""")
        prev=existing(c)
        if prev:return prev
    fresh=prepare_batch(memory,ns,src["conversation_id"],src["message_id"],proposals)
    if fresh!=batch:raise ValueError("Stale batch")
    if all(p["action"]=="ignore" for p in plans):return {"status":"ignored","ids":[]}
    # Confirmation callback cannot mutate the snapshot that will be committed.
    if confirm(deepcopy(fresh)) is not True:return {"status":"denied","ids":[]}
    with closing(store._connect()) as c,c:
        c.execute("BEGIN IMMEDIATE")
        prev=existing(c)
        if prev:return prev
        m=c.execute("SELECT * FROM episode_messages WHERE namespace=? AND conversation_id=? AND message_id=?",(ns,src["conversation_id"],src["message_id"])).fetchone()
        if not m or m["role"]!="user" or m["content"]!=src["text"] or store._reference(m)["occurred_at"]!=src["occurred_at"]:raise ValueError("Source changed")
        targets={}
        for p in plans:
            if p["target"] is not None:
                row=memory._row(c,ns,p["target"])
                if not row or row["retired"] or memory._item(row)!=p["old"] or m["occurred_at"]<row["occurred_at"]:raise ValueError("Stale target")
                targets[p["target"]]=row
        ids=[]
        def insert(source_id,text,replaces=None):
            cursor=c.execute("""INSERT INTO episode_explicit(namespace,source_id,request_id,quote,replaces_id,recorded_at)
                VALUES(?,?,?,?,?,?)""",(ns,source_id,prefix+":"+str(len(ids)),text,replaces,time.time()))
            ids.append(cursor.lastrowid)
        for p in plans:
            if p["action"]=="ignore":continue
            old=targets.get(p["target"])
            for q in p["carry"]:insert(old["source_id"],q)
            insert(m["id"],p["quote"],p["target"])
            if old:c.execute("INSERT INTO episode_explicit_retired VALUES(?,?)",(old["id"],ns))
        c.execute("INSERT INTO episode_change_requests_v1 VALUES(?,?,?,?,?)",(ns,prefix,digest,m["id"],json.dumps(ids)))
        return {"status":"stored","ids":ids}
