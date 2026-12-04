"""Host-approved explicit memory changes; no automatic inferred replacements.
Uses canonical episode_explicit and retirement table. Atomic single-source batch.
"""
import hashlib,json,time
from contextlib import closing
from episode_store import _identifier,_timestamp
from episode_explicit import ExplicitMemory,MAX_QUOTE

def prepare(memory,namespace,conversation_id,message_id,proposal):
    """Validate references and quotes, not semantic correctness."""
    store=memory.store;store._scope(namespace,conversation_id,required=True)
    message=store.read(namespace,conversation_id,message_id)
    if not message or message["role"]!="user":raise ValueError("User source required")
    if not isinstance(proposal,dict) or set(proposal)!={"action","target","quote","carry"}:raise ValueError("Invalid proposal")
    action,target,quote,carry=(proposal[k] for k in ("action","target","quote","carry"))
    if action not in ("add","replace","ignore","review"):raise ValueError("Invalid action")
    if not isinstance(quote,str) or not isinstance(carry,list) or len(carry)>8 or any(not isinstance(q,str) or not q.strip() or len(q)>MAX_QUOTE for q in carry) or len(set(carry))!=len(carry):raise ValueError("Invalid quotes")
    old=None
    if action in ("ignore","review"):
        if target is not None or quote or carry:raise ValueError("Nonwriting proposal contains changes")
    else:
        if not quote.strip() or len(quote)>MAX_QUOTE or quote not in message["content"]:raise ValueError("Exact user quote required")
        if action=="add":
            if target is not None or carry:raise ValueError("Invalid add")
        else:
            if type(target) is not int or target<=0:raise ValueError("Invalid target")
            old=memory.read(namespace,target)
            if not old or not old["active"]:raise ValueError("Target must be active in namespace")
            if any(q not in old["text"] or q==old["text"] for q in carry):raise ValueError("Carry must be exact proper excerpt of old entry")
            if carry:
                # A replacement must remove some original non-whitespace text.
                covered=set()
                for q in carry:
                    start=old["text"].find(q)
                    while start>=0:
                        covered.update(range(start,start+len(q)))
                        start=old["text"].find(q,start+1)
                if all(i in covered or ch.isspace() for i,ch in enumerate(old["text"])):raise ValueError("Carry retains entire old entry")
            if _timestamp(message["occurred_at"])<_timestamp(old["source"]["occurred_at"]):raise ValueError("Older source cannot replace newer entry")
    return {"namespace":namespace,"source":{"conversation_id":conversation_id,"message_id":message_id,"text":message["content"],"occurred_at":message["occurred_at"]},"action":action,"target":target,"quote":quote,"carry":list(carry),"old":old,"verified":False}

def apply(memory,plan,request_id,confirm):
    """Confirmation sees exact old/new/carry text. Revalidate under write transaction.
    Refuses stale targets, partial writes, and duplicate requests with changed content.
    """
    _identifier(request_id,"request_id",120)
    ns=plan["namespace"];src=plan["source"]
    proposal={k:plan[k] for k in ("action","target","quote","carry")}
    if plan["action"] in ("ignore","review"):return {"status":plan["action"],"ids":[]}
    digest=hashlib.sha256(json.dumps(plan,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    prefix="plan:"+request_id
    store=memory.store
    # An immutable request ledger references no raw text; source deletion invalidates it.
    with closing(store._connect()) as c,c:
        c.execute("""CREATE TABLE IF NOT EXISTS episode_change_requests_v1(
          namespace TEXT NOT NULL,request_id TEXT NOT NULL,digest TEXT NOT NULL,
          source_id INTEGER NOT NULL REFERENCES episode_messages(id) ON DELETE CASCADE,
          ids TEXT NOT NULL,PRIMARY KEY(namespace,request_id))""")
        previous=c.execute("SELECT digest,ids FROM episode_change_requests_v1 WHERE namespace=? AND request_id=?",(ns,prefix)).fetchone()
        if previous:
            if previous["digest"]!=digest:raise ValueError("Conflicting request")
            return {"status":"existing","ids":json.loads(previous["ids"])}
    fresh=prepare(memory,ns,src["conversation_id"],src["message_id"],proposal)
    if fresh!=plan:raise ValueError("Stale proposal")
    if confirm(fresh) is not True:return {"status":"denied","ids":[]}
    with closing(store._connect()) as c,c:
        c.execute("BEGIN IMMEDIATE")
        previous=c.execute("SELECT digest,ids FROM episode_change_requests_v1 WHERE namespace=? AND request_id=?",(ns,prefix)).fetchone()
        if previous:
            if previous["digest"]!=digest:raise ValueError("Conflicting request")
            return {"status":"existing","ids":json.loads(previous["ids"])}
        m=c.execute("SELECT * FROM episode_messages WHERE namespace=? AND conversation_id=? AND message_id=?",(ns,src["conversation_id"],src["message_id"])).fetchone()
        if not m or m["role"]!="user" or m["content"]!=src["text"] or store._reference(m)["occurred_at"]!=src["occurred_at"]:raise ValueError("Source changed")
        old=None
        if plan["target"] is not None:
            old=memory._row(c,ns,plan["target"])
            if not old or old["retired"] or memory._item(old)!=plan["old"] or m["occurred_at"]<old["occurred_at"]:raise ValueError("Stale target")
        ids=[]
        def insert(source_id,text,replaces=None):
            row=c.execute("""INSERT INTO episode_explicit(namespace,source_id,request_id,quote,replaces_id,recorded_at)
                VALUES(?,?,?,?,?,?)""",(ns,source_id,prefix+":"+str(len(ids)),text,replaces,time.time()))
            ids.append(row.lastrowid)
        # Carry forward unchanged literal excerpts, preserving their original source.
        for q in plan["carry"]:insert(old["source_id"],q)
        insert(m["id"],plan["quote"],plan["target"])
        if old:c.execute("INSERT INTO episode_explicit_retired VALUES(?,?)",(old["id"],ns))
        c.execute("INSERT INTO episode_change_requests_v1 VALUES(?,?,?,?,?)",(ns,prefix,digest,m["id"],json.dumps(ids)))
        return {"status":"stored","ids":ids}
