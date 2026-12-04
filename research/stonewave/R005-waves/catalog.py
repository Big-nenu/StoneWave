"""Experimental persistent SQL catalog over SW's actual tables. Only install on temporary test DBs.
A view is the source of location truth, not a second mutable copy of memories.
"""
import json,sqlite3,re
from contextlib import closing
import numpy as np
from benchmark import norm,sw

DDL="""
CREATE TABLE IF NOT EXISTS experimental_episode_refs(
 id INTEGER PRIMARY KEY, namespace TEXT NOT NULL, content TEXT NOT NULL,
 embedding TEXT NOT NULL, source TEXT NOT NULL);
CREATE VIEW IF NOT EXISTS experimental_catalog AS
 SELECT 'A' AS location,id AS row_id,namespace,content,embedding,energy,
        'active' AS state,id AS original_id,created_at,source,NULL AS replaced_by
 FROM facts
 UNION ALL
 SELECT 'B',id,namespace,content,embedding,energy,
        CASE WHEN reason='contradiccion' THEN 'contradicted' ELSE 'archived' END,
        original_fact_id,created_at,source,NULL FROM archived_facts
 UNION ALL
 SELECT 'T',id,namespace,content,embedding,energy,
        CASE WHEN reason='reemplazado' THEN 'retired' ELSE 'forgotten' END,
        NULL,NULL,NULL,replaced_by FROM trash
 UNION ALL
 SELECT 'E',id,namespace,content,embedding,0.0,'conversation',NULL,NULL,source,NULL
 FROM experimental_episode_refs;
"""
def install(db):
    with closing(sqlite3.connect(db)) as c:
        c.executescript(DDL);c.commit()

def read(db,namespace):
    with closing(sqlite3.connect(db)) as c:
        c.row_factory=sqlite3.Row
        return [dict(r) for r in c.execute("SELECT * FROM experimental_catalog WHERE namespace=? ORDER BY location,row_id",(namespace,))]

def key(r):return (r["location"],r["row_id"])

class Catalog:
    def __init__(self,db,namespace,scheme):
        self.db=db;self.namespace=namespace;self.scheme=scheme
        self.reload()
    def reload(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.row_factory=sqlite3.Row;c.execute("BEGIN")
            stored=c.execute("SELECT value FROM meta WHERE key='embed_scheme'").fetchone()
            if not stored or stored[0]!=self.scheme:raise ValueError("Embedding scheme mismatch")
            self.rows=[dict(r) for r in c.execute("SELECT * FROM experimental_catalog WHERE namespace=? ORDER BY location,row_id",(self.namespace,))]
        self.by_key={key(r):r for r in self.rows}
        vectors=[];self.valid=[]
        for r in self.rows:
            try:
                v=np.asarray(json.loads(r["embedding"]),dtype=np.float32)
                if v.shape!=(768,) or not np.isfinite(v).all() or np.linalg.norm(v)==0:continue
            except (TypeError,ValueError):continue
            self.valid.append(r);vectors.append(v)
        x=np.asarray(vectors,dtype=np.float32).reshape(-1,768)
        active=x[[i for i,r in enumerate(self.valid) if r["location"]=="A"]]
        self.mu=active.mean(axis=0)*len(active)/(len(active)+sw.CENTER_PRIOR) if len(active) else np.zeros(768,dtype=np.float32)
        self.mat=norm(x-self.mu)
    def score(self,vecs):
        q=np.asarray(vecs,dtype=np.float32)
        if q.ndim!=2 or q.shape[1]!=768 or not np.isfinite(q).all():raise ValueError("Invalid query embeddings")
        return norm(q-self.mu)@self.mat.T
    def waves(self,scores,location,history=False):
        allowed=[i for i,r in enumerate(self.valid) if r["location"]==location and r["state"] not in ("forgotten","contradicted") and (location!="T" or history)]
        return [[(self.valid[i]["row_id"],float(w[i])) for i in sorted(allowed,key=lambda i:(-w[i],self.valid[i]["row_id"]))[:sw.WAVE_SIZE] if w[i]>=sw.WAVE_MIN_SIM] for w in scores]
    def literal(self,q,history=False):
        # Only surface a separate literal-match channel; never assert an answer from the match.
        identifiers=re.findall(r"https?://[^\s<>]+|\b[A-Z]{2,}-\d+\b|\b[\w-]+(?:\.[\w-]+){2,}\b",q)
        out=[]
        for r in self.rows:
            if r["state"] in ("forgotten","contradicted") or (r["location"]=="T" and not history):continue
            known=re.findall(r"https?://[^\s<>]+|\b[A-Z]{2,}-\d+\b|\b[\w-]+(?:\.[\w-]+){2,}\b",r["content"])
            if set(s.casefold() for s in identifiers)&set(s.casefold() for s in known):out.append(key(r))
        return out
