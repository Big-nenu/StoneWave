"""Source-backed semantic index for explicit user excerpts.
No duplicate fact text, no inferred promotions. FK cascades when the source is deleted.
Current and retired excerpts remain separately ranked. Disposable vectors.
"""
import time
from contextlib import closing
import numpy as np
from episode_search import unit,chunks,EMBED_BATCH,MAX_SEARCH_CHUNKS
from episode_store import _limit

class ExplicitSemantic:
    def __init__(self,store,embedder):
        self.store=store;self.embedder=embedder;self.scheme="explicit-v1|"+embedder.scheme
        with closing(store._connect()) as c,c:
            c.execute("""CREATE TABLE IF NOT EXISTS explicit_vectors_v1 (
                entry_id INTEGER NOT NULL REFERENCES episode_explicit(id) ON DELETE CASCADE,
                scheme TEXT NOT NULL,start INTEGER NOT NULL,dimensions INTEGER NOT NULL,vector BLOB NOT NULL,
                PRIMARY KEY(entry_id,scheme,start))""")
            c.execute("""CREATE TABLE IF NOT EXISTS explicit_indexed_v1 (
                entry_id INTEGER NOT NULL REFERENCES episode_explicit(id) ON DELETE CASCADE,
                scheme TEXT NOT NULL,PRIMARY KEY(entry_id,scheme))""")
            # Direct edits are not a supported operation, but invalidate any affected derived vectors.
            c.execute("""CREATE TRIGGER IF NOT EXISTS explicit_vector_update_v1 AFTER UPDATE OF quote,source_id,namespace ON episode_explicit
                BEGIN DELETE FROM explicit_vectors_v1 WHERE entry_id=old.id;
                DELETE FROM explicit_indexed_v1 WHERE entry_id=old.id; END""")
    def pending(self,namespace):
        self.store._scope(namespace)
        with closing(self.store._connect()) as c:
            return c.execute("""SELECT count(*) FROM episode_explicit e WHERE e.namespace=?
                AND NOT EXISTS(SELECT 1 FROM explicit_indexed_v1 i WHERE i.entry_id=e.id AND i.scheme=?)""",(namespace,self.scheme)).fetchone()[0]
    def index(self,namespace,limit=20):
        self.store._scope(namespace);_limit(limit,50)
        if self.scheme!="explicit-v1|"+self.embedder.scheme:raise ValueError("Embedding scheme changed; reopen")
        with closing(self.store._connect()) as c:
            rows=c.execute("""SELECT e.id,e.quote,e.source_id FROM episode_explicit e JOIN episode_messages m ON m.id=e.source_id
                WHERE e.namespace=? AND m.namespace=e.namespace AND m.role='user'
                AND NOT EXISTS(SELECT 1 FROM explicit_indexed_v1 i WHERE i.entry_id=e.id AND i.scheme=?)
                ORDER BY e.id LIMIT ?""",(namespace,self.scheme,limit)).fetchall()
        indexed=0;error=None
        for r in rows:
            try:
                parts=list(chunks(r["quote"]));vectors=[]
                for offset in range(0,len(parts),EMBED_BATCH):
                    batch=parts[offset:offset+EMBED_BATCH];v=self.embedder.docs([p[2] for p in batch])
                    if not isinstance(v,list) or len(v)!=len(batch):raise ValueError("Incomplete embeddings")
                    vectors.extend(unit(x) for x in v)
                if len({v.size for v in vectors})!=1:raise ValueError("Inconsistent dimensions")
                with closing(self.store._connect()) as c,c:
                    c.execute("BEGIN IMMEDIATE")
                    live=c.execute("SELECT quote,source_id FROM episode_explicit WHERE namespace=? AND id=?",(namespace,r["id"])).fetchone()
                    if not live or tuple(live)!=(r["quote"],r["source_id"]):continue
                    c.execute("DELETE FROM explicit_vectors_v1 WHERE entry_id=? AND scheme=?",(r["id"],self.scheme))
                    c.executemany("INSERT INTO explicit_vectors_v1 VALUES(?,?,?,?,?)",[(r["id"],self.scheme,p[0],v.size,v.tobytes()) for p,v in zip(parts,vectors)])
                    c.execute("INSERT OR IGNORE INTO explicit_indexed_v1 VALUES(?,?)",(r["id"],self.scheme));indexed+=1
            except Exception as exc:error=f"{type(exc).__name__}: {exc}";break
        return {"indexed":indexed,"remaining":self.pending(namespace),"error":error}
    def search(self,namespace,q,*,history=False,limit=6):
        self.store._scope(namespace);_limit(limit,20)
        if type(history) is not bool:raise ValueError("Invalid history")
        if self.scheme!="explicit-v1|"+self.embedder.scheme:raise ValueError("Embedding scheme changed; reopen")
        q=unit(q);best={};historical={}
        with closing(self.store._connect()) as c:
            c.execute("BEGIN")
            rows=c.execute("""SELECT e.id,v.dimensions,v.vector,
                EXISTS(SELECT 1 FROM episode_explicit_retired r WHERE r.entry_id=e.id) AS retired
                FROM episode_explicit e JOIN episode_messages m ON m.id=e.source_id
                JOIN explicit_vectors_v1 v ON v.entry_id=e.id JOIN explicit_indexed_v1 i ON i.entry_id=e.id AND i.scheme=v.scheme
                WHERE e.namespace=? AND m.namespace=e.namespace AND m.role='user' AND v.scheme=?
                AND (? OR NOT EXISTS(SELECT 1 FROM episode_explicit_retired r WHERE r.entry_id=e.id))
                ORDER BY e.id,v.start LIMIT ?""",(namespace,self.scheme,int(history),MAX_SEARCH_CHUNKS+1))
            for n,r in enumerate(rows,1):
                if n>MAX_SEARCH_CHUNKS:raise ValueError("Explicit index exceeds chunk limit")
                if r["dimensions"]!=q.size or len(r["vector"])!=q.size*4:raise ValueError("Embedding dimensions changed")
                s=float(np.frombuffer(r["vector"],dtype="<f4")@q)
                if not np.isfinite(s):raise ValueError("Invalid vector")
                dest=historical if r["retired"] else best
                dest[r["id"]]=max(s,dest.get(r["id"],-2.))
        def ranked(d):return [{"id":i,"cosine":s} for i,s in sorted(d.items(),key=lambda z:(-z[1],z[0]))[:limit]]
        return {"active":ranked(best),"historical":ranked(historical),"pending":self.pending(namespace)}
