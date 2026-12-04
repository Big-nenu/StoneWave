"""Host-confirmed deletion of one original episode and its local derivatives.
Does NOT erase separately stored facts, copies, backups or other messages.
"""
import sqlite3
from copy import deepcopy
from contextlib import closing
from episode_store import _identifier

def preview(store,namespace,conversation_id,message_id):
    store._scope(namespace,conversation_id,required=True)
    _identifier(message_id,"message_id")
    with closing(store._connect()) as c:
        c.execute("BEGIN")
        return _snapshot(store,c,namespace,conversation_id,message_id)

def _snapshot(store,c,namespace,conversation_id,message_id):
    r=c.execute("SELECT * FROM episode_messages WHERE namespace=? AND conversation_id=? AND message_id=?",(namespace,conversation_id,message_id)).fetchone()
    if not r:return None
    tables={x[0] for x in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    counts={}
    for table,col in (("episode_links","episode_id"),("episode_vectors","episode_id"),("episode_indexed","episode_id"),("episode_explicit","source_id"),("episode_change_requests_v1","source_id")):
        if table in tables:counts[table]=c.execute(f"SELECT count(*) FROM {table} WHERE {col}=?",(r["id"],)).fetchone()[0]
    for table in ("explicit_vectors_v1","explicit_indexed_v1","episode_explicit_retired","desk_priority_v1","desk_usage_v1"):
        if table in tables:counts[table]=c.execute(f"SELECT count(*) FROM {table} v JOIN episode_explicit e ON e.id=v.entry_id WHERE e.source_id=? AND e.namespace=?",(r["id"],namespace)).fetchone()[0]
    for table in ("episode_memory_entries","episode_memory_cursor"):
        if table in tables:counts[table]=c.execute(f"SELECT count(*) FROM {table} WHERE namespace=?",(namespace,)).fetchone()[0]
    return {"source":{**store._reference(r),"content":r["content"]},"row_id":r["id"],"affected":counts,"scope":"one episode and its local derivatives; derived namespace summary invalidated","not_erased":["independent library facts","other source messages","backups","external copies"]}

def forget_source(store,namespace,conversation_id,message_id,confirm):
    plan=preview(store,namespace,conversation_id,message_id)
    if plan is None:return {"status":"missing"}
    if confirm(deepcopy(plan)) is not True:return {"status":"denied"}
    with closing(store._connect()) as c,c:
        c.execute("BEGIN IMMEDIATE")
        current=_snapshot(store,c,namespace,conversation_id,message_id)
        if current!=plan:raise ValueError("Source or dependency counts changed; prepare again")
        c.execute("DELETE FROM episode_messages WHERE id=? AND namespace=?",(plan["row_id"],namespace))
    return {"status":"deleted","affected":plan["affected"],"not_erased":plan["not_erased"]}


def audit_legacy_copies(memory,namespace,conversation_id,message_id):
    """Exact-copy audit only: no inference of provenance and no deletion."""
    store=memory.store;store._scope(namespace,conversation_id,required=True);_identifier(message_id,"message_id")
    with closing(store._connect()) as c:
        c.execute("BEGIN")
        source=c.execute("SELECT id,content FROM episode_messages WHERE namespace=? AND conversation_id=? AND message_id=?",(namespace,conversation_id,message_id)).fetchone()
        if not source:return {"status":"missing","matches":[]}
        quotes=c.execute("SELECT quote FROM episode_explicit WHERE namespace=? AND source_id=? ORDER BY id LIMIT 101",(namespace,source["id"])).fetchall()
        texts=list(dict.fromkeys([source["content"]]+[r["quote"] for r in quotes[:100]]))
    with closing(sqlite3.connect(memory.db)) as c:
        c.row_factory=sqlite3.Row
        marks=",".join("?" for _ in texts)
        rows=c.execute(f"SELECT location,row_id,state,original_id,source FROM unified_catalog_v1 WHERE namespace=? AND content COLLATE BINARY IN ({marks}) ORDER BY location,row_id LIMIT 101",(namespace,*texts)).fetchall()
    return {"status":"partial" if len(quotes)>100 or len(rows)>100 else "ok","matches":[{**dict(r),"ref":r["location"]+":"+str(r["row_id"])} for r in rows[:100]],"policy":"Exact text matches are possible independent copies, not proof of shared provenance. No writes. Paraphrases, other sources and backups are not audited."}
