"""Experimental source-bound derived proposals. Never writes canonical facts.
All dependencies are direct active explicit user excerpts in one namespace.
Deletion/retirement of ANY required evidence invalidates the whole proposal.
"""
import hashlib,json,time
from contextlib import closing
from copy import deepcopy

KINDS={"association","observation","hypothesis","uncertain"}
BUNDLE_LABELS={"association":"Relacion propuesta: concepto compartido.","observation":"Relacion propuesta: informacion complementaria o cambio.","hypothesis":"Relacion propuesta: posible explicacion no confirmada.","uncertain":"Relacion propuesta: conflicto por revisar."}
def digest(text):return hashlib.sha256(text.encode("utf-8")).hexdigest()
class DreamStore:
    def __init__(self,memory):
        self.memory=memory;self.store=memory.store
        with closing(self.store._connect()) as c,c:
            c.execute("""CREATE TABLE IF NOT EXISTS research_dream_v1(
                id INTEGER PRIMARY KEY AUTOINCREMENT,namespace TEXT NOT NULL,kind TEXT NOT NULL,
                text TEXT NOT NULL,signature TEXT NOT NULL,created REAL NOT NULL,
                UNIQUE(namespace,signature))""")
            c.execute("""CREATE TABLE IF NOT EXISTS research_dream_sources_v1(
                dream_id INTEGER NOT NULL REFERENCES research_dream_v1(id) ON DELETE CASCADE,
                entry_id INTEGER NOT NULL REFERENCES episode_explicit(id) ON DELETE CASCADE,
                PRIMARY KEY(dream_id,entry_id))""")
            # BEFORE removal of dependency: delete entire derived text, not just link.
            c.execute("""CREATE TRIGGER IF NOT EXISTS research_dream_delete_v1 BEFORE DELETE ON episode_explicit
                BEGIN DELETE FROM research_dream_v1 WHERE id IN
                (SELECT dream_id FROM research_dream_sources_v1 WHERE entry_id=OLD.id); END""")
            c.execute("""CREATE TRIGGER IF NOT EXISTS research_dream_retire_v1 AFTER INSERT ON episode_explicit_retired
                BEGIN DELETE FROM research_dream_v1 WHERE id IN
                (SELECT dream_id FROM research_dream_sources_v1 WHERE entry_id=NEW.entry_id); END""")
            c.execute("""CREATE TRIGGER IF NOT EXISTS research_dream_edit_v1 AFTER UPDATE OF quote,source_id,namespace ON episode_explicit
                BEGIN DELETE FROM research_dream_v1 WHERE id IN
                (SELECT dream_id FROM research_dream_sources_v1 WHERE entry_id=OLD.id); END""")
            c.execute("""CREATE TRIGGER IF NOT EXISTS research_dream_message_edit_v1 AFTER UPDATE OF content,role,namespace,occurred_at ON episode_messages
                BEGIN DELETE FROM research_dream_v1 WHERE id IN
                (SELECT d.dream_id FROM research_dream_sources_v1 d JOIN episode_explicit e ON e.id=d.entry_id WHERE e.source_id=OLD.id); END""")
    def _snapshot(self,c,ns,ids):
        items=[]
        for i in ids:
            r=self.memory.continuity.explicit._row(c,ns,i)
            if not r or r["retired"] or r["role"]!="user":raise ValueError("Active scoped user source required")
            source=c.execute("SELECT content,occurred_at FROM episode_messages WHERE id=?",(r["source_id"],)).fetchone()
            if not source or r["quote"] not in source["content"]:raise ValueError("Source no longer contains excerpt")
            items.append({"id":i,"text":r["quote"],"source_id":r["source_id"],"digest":digest(r["quote"]),"source_digest":digest(source["content"]),"occurred_at":source["occurred_at"]})
        return items
    def prepare(self,ns,kind,text,ids):
        self.store._scope(ns)
        if kind not in KINDS or not isinstance(text,str) or not text.strip() or len(text)>600 or "\x00" in text:raise ValueError("Invalid proposal")
        if not isinstance(ids,list) or not 2<=len(ids)<=6 or any(type(i) is not int or i<=0 for i in ids) or len(set(ids))!=len(ids):raise ValueError("Need 2–6 distinct sources")
        with closing(self.store._connect()) as c:
            c.execute("BEGIN");sources=self._snapshot(c,ns,sorted(ids))
        return {"namespace":ns,"kind":kind,"text":text.strip(),"sources":sources,"verified":False}
    def prepare_bundle(self,ns,kind,ids):
        """A relation label and refs only; no generated factual text."""
        if kind not in BUNDLE_LABELS:raise ValueError("No relation to store")
        return self.prepare(ns,kind,BUNDLE_LABELS[kind],ids)
    def save(self,proposal,confirm):
        p=deepcopy(proposal);ns=p["namespace"];ids=[s["id"] for s in p["sources"]]
        fresh=self.prepare(ns,p["kind"],p["text"],ids)
        if fresh!=p:raise ValueError("Stale or modified proposal")
        if confirm(deepcopy(fresh)) is not True:return {"status":"denied"}
        sig=digest(json.dumps(p,sort_keys=True,ensure_ascii=False))
        with closing(self.store._connect()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            if self._snapshot(c,ns,ids)!=p["sources"]:raise ValueError("Changed sources")
            old=c.execute("SELECT id FROM research_dream_v1 WHERE namespace=? AND signature=?",(ns,sig)).fetchone()
            if old:return {"status":"existing","id":old[0]}
            i=c.execute("INSERT INTO research_dream_v1(namespace,kind,text,signature,created) VALUES(?,?,?,?,?)",(ns,p["kind"],p["text"],sig,time.time())).lastrowid
            c.executemany("INSERT INTO research_dream_sources_v1 VALUES(?,?)",[(i,j) for j in ids])
        return {"status":"stored","id":i}
    def list(self,ns,limit=30):
        self.store._scope(ns)
        if type(limit) is not int or not 1<=limit<=100:raise ValueError("Invalid limit")
        out=[]
        with closing(self.store._connect()) as c:
            c.execute("BEGIN")
            for r in c.execute("SELECT * FROM research_dream_v1 WHERE namespace=? ORDER BY id LIMIT ?",(ns,limit)):
                ids=[x[0] for x in c.execute("SELECT entry_id FROM research_dream_sources_v1 WHERE dream_id=? ORDER BY entry_id",(r["id"],))]
                if len(ids)<2:continue
                try:sources=self._snapshot(c,ns,ids)
                except ValueError:continue
                out.append({"id":r["id"],"kind":r["kind"],"text":r["text"],"refs":["explicit:"+str(i) for i in ids],"verified":False,"state":"derived_proposal"})
        return out
