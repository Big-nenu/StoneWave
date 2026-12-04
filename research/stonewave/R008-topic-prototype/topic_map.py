"""Opt-in research map stored in the temporary episode DB.
Topics and concepts are metadata; memberships reference canonical explicit entries.
No autonomous classification, no semantic filtering of global retrieval.
"""
import math,time,json
from contextlib import closing
import numpy as np
DAY=86400
def tick(now):
    t=time.time() if now is None else now
    if type(t) not in (float,int) or not math.isfinite(t) or t<0:raise ValueError("Invalid time")
    return float(t)
def name(value):
    if not isinstance(value,str) or not value.strip() or len(value)>100 or "\x00" in value:raise ValueError("Invalid name")
    return value.strip().casefold()
class TopicMap:
    def __init__(self,memory):
        self.m=memory;self.store=memory.store
        if memory.explicit_semantic is None:raise ValueError("Source index required")
        with closing(self.store._connect()) as c,c:
            c.execute("""CREATE TABLE IF NOT EXISTS research_topics_v1(
                id INTEGER PRIMARY KEY AUTOINCREMENT,namespace TEXT NOT NULL,label TEXT NOT NULL,
                kind TEXT NOT NULL CHECK(kind IN ('topic','concept')), UNIQUE(namespace,kind,label))""")
            c.execute("""CREATE TABLE IF NOT EXISTS research_topic_members_v1(
                node_id INTEGER NOT NULL REFERENCES research_topics_v1(id) ON DELETE CASCADE,
                entry_id INTEGER NOT NULL REFERENCES episode_explicit(id) ON DELETE CASCADE,
                PRIMARY KEY(node_id,entry_id))""")
            c.execute("""CREATE TABLE IF NOT EXISTS research_topic_stats_v1(
                node_id INTEGER PRIMARY KEY REFERENCES research_topics_v1(id) ON DELETE CASCADE,
                energy REAL NOT NULL,last_used REAL NOT NULL,uses INTEGER NOT NULL)""")
            c.execute("""CREATE TABLE IF NOT EXISTS research_topic_events_v1(
                node_id INTEGER NOT NULL REFERENCES research_topics_v1(id) ON DELETE CASCADE,
                event_id TEXT NOT NULL,PRIMARY KEY(node_id,event_id))""")
    def _node(self,c,ns,i,kind=None):
        if type(i) is not int or i<=0:raise ValueError("Invalid node ID")
        r=c.execute("SELECT * FROM research_topics_v1 WHERE namespace=? AND id=?",(ns,i)).fetchone()
        if not r or (kind and r["kind"]!=kind):raise ValueError("Unknown scoped node")
        return r
    def create(self,ns,label,kind="topic"):
        self.store._scope(ns);label=name(label)
        if kind not in ("topic","concept"):raise ValueError("Invalid node kind")
        with closing(self.store._connect()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            c.execute("INSERT OR IGNORE INTO research_topics_v1(namespace,label,kind) VALUES(?,?,?)",(ns,label,kind))
            return c.execute("SELECT id FROM research_topics_v1 WHERE namespace=? AND kind=? AND label=?",(ns,kind,label)).fetchone()[0]
    def attach(self,ns,node_id,entry_id):
        """Trusted host-approved association, not inferred truth. No text copy."""
        self.store._scope(ns)
        if type(entry_id) is not int or entry_id<=0:raise ValueError("Invalid entry")
        with closing(self.store._connect()) as c,c:
            c.execute("BEGIN IMMEDIATE");self._node(c,ns,node_id)
            r=self.m.continuity.explicit._row(c,ns,entry_id)
            if not r or r["retired"] or r["role"]!="user":raise ValueError("Active user excerpt required")
            c.execute("INSERT OR IGNORE INTO research_topic_members_v1 VALUES(?,?)",(node_id,entry_id))
    def _live(self,c,ns):
        return c.execute("""SELECT n.id,n.label,n.kind,e.id AS entry_id
            FROM research_topic_members_v1 x JOIN research_topics_v1 n ON n.id=x.node_id
            JOIN episode_explicit e ON e.id=x.entry_id JOIN episode_messages m ON m.id=e.source_id
            WHERE n.namespace=? AND e.namespace=n.namespace AND m.namespace=n.namespace AND m.role='user'
            AND NOT EXISTS(SELECT 1 FROM episode_explicit_retired r WHERE r.entry_id=e.id)
            ORDER BY n.id,e.id""",(ns,)).fetchall()
    def graph(self,ns):
        self.store._scope(ns)
        with closing(self.store._connect()) as c:
            c.execute("BEGIN");rows=self._live(c,ns)
        nodes={};by_entry={}
        for r in rows:
            n=nodes.setdefault(r["id"],{"id":r["id"],"label":r["label"],"kind":r["kind"],"refs":[]})
            n["refs"].append("explicit:"+str(r["entry_id"]));by_entry.setdefault(r["entry_id"],[]).append(r["id"])
        links={}
        for i,ids in by_entry.items():
            for a in ids:
                for b in ids:
                    if nodes[a]["kind"]=="topic" and nodes[b]["kind"]=="concept":links.setdefault((a,b),[]).append("explicit:"+str(i))
        return {"nodes":list(nodes.values()),"links":[{"topic":a,"concept":b,"evidence":refs} for (a,b),refs in sorted(links.items())]}
    def confirm_use(self,ns,node_id,event,now=None):
        self.store._scope(ns);t=tick(now);event=name(event)
        with closing(self.store._connect()) as c,c:
            c.execute("BEGIN IMMEDIATE");self._node(c,ns,node_id,"topic")
            if not any(r["id"]==node_id for r in self._live(c,ns)):raise ValueError("No live evidence for topic")
            if c.execute("SELECT 1 FROM research_topic_events_v1 WHERE node_id=? AND event_id=?",(node_id,event)).fetchone():return "existing"
            old=c.execute("SELECT * FROM research_topic_stats_v1 WHERE node_id=?",(node_id,)).fetchone()
            if old and t<old["last_used"]:raise ValueError("Out-of-order use")
            e=.5 if old is None else old["energy"]*2**(-(t-old["last_used"])/(14*DAY))
            c.execute("INSERT INTO research_topic_events_v1 VALUES(?,?)",(node_id,event))
            c.execute("INSERT INTO research_topic_stats_v1 VALUES(?,?,?,?) ON CONFLICT(node_id) DO UPDATE SET energy=excluded.energy,last_used=excluded.last_used,uses=excluded.uses",(node_id,min(1.,e+.1),t,(old["uses"] if old else 0)+1))
        return "used"
    def desk(self,ns,focus=(),*,now=None,capacity=4):
        self.store._scope(ns);t=tick(now)
        if type(capacity) is not int or not 1<=capacity<=12:raise ValueError("Invalid capacity")
        if not isinstance(focus,(list,tuple)) or len(set(focus))!=len(focus) or len(focus)>capacity:raise ValueError("Invalid focus")
        with closing(self.store._connect()) as c:
            c.execute("BEGIN")
            live={r["id"]:r["label"] for r in self._live(c,ns) if r["kind"]=="topic"}
            for i in focus:self._node(c,ns,i,"topic")
            if any(i not in live for i in focus):raise ValueError("Focus lacks live evidence")
            ranked=[]
            for r in c.execute("SELECT s.* FROM research_topic_stats_v1 s JOIN research_topics_v1 n ON n.id=s.node_id WHERE n.namespace=?",(ns,)):
                if r["node_id"] not in live:continue
                e=r["energy"]*2**(-max(0,t-r["last_used"])/(14*DAY))
                if e>=.15:ranked.append((e,r["node_id"]))
        usual=[i for e,i in sorted(ranked,key=lambda x:(-x[0],x[1]))[:capacity]]
        effective=(list(focus)+[i for i in usual if i not in focus])[:capacity]
        return {"usual":usual,"focus":list(focus),"effective":effective,"labels":{i:live[i] for i in effective},"read_only":True}
    def candidates(self,ns,query,focus,*,limit=3):
        """Supplementary explicit candidates only; no global retrieval replacement."""
        self.store._scope(ns)
        if not isinstance(query,str) or not query.strip() or len(query)>1000:raise ValueError("Invalid query")
        if type(limit) is not int or not 1<=limit<=6 or not isinstance(focus,(list,tuple)) or len(focus)>4:raise ValueError("Invalid focus budget")
        if not focus:return {"refs":[],"embedding_calls":0,"status":"no_focus"}
        with closing(self.store._connect()) as c:
            c.execute("BEGIN")
            for i in focus:self._node(c,ns,i,"topic")
            members={r["entry_id"] for r in self._live(c,ns) if r["id"] in focus}
        if not members:return {"refs":[],"embedding_calls":0,"status":"no_live_members"}
        if len(members)>5000:return {"refs":[],"embedding_calls":0,"status":"budget_exceeded"}
        try:
            from episode_search import unit
            raw=self.m.engine.embedder.queries([query])
            q=unit(raw[0]);best={}
            with closing(self.store._connect()) as c:
                c.execute("BEGIN")
                # Recheck memberships inside the vector snapshot.
                members&={r["entry_id"] for r in self._live(c,ns) if r["id"] in focus}
                marks=",".join("?" for _ in focus)
                rows=c.execute(f"""SELECT DISTINCT v.entry_id,v.dimensions,v.vector,v.start FROM explicit_vectors_v1 v
                    JOIN explicit_indexed_v1 i ON i.entry_id=v.entry_id AND i.scheme=v.scheme
                    JOIN research_topic_members_v1 x ON x.entry_id=v.entry_id
                    JOIN research_topics_v1 n ON n.id=x.node_id
                    JOIN episode_explicit e ON e.id=v.entry_id JOIN episode_messages m ON m.id=e.source_id
                    WHERE n.namespace=? AND e.namespace=n.namespace AND m.namespace=n.namespace AND m.role='user'
                    AND n.id IN ({marks}) AND v.scheme=? AND NOT EXISTS(SELECT 1 FROM episode_explicit_retired r WHERE r.entry_id=e.id)
                    LIMIT 20001""",(ns,*focus,self.m.explicit_semantic.scheme))
                for j,r in enumerate(rows,1):
                    if j>20000:raise ValueError("Chunk budget")
                    if r["entry_id"] not in members:continue
                    if r["dimensions"]!=q.size or len(r["vector"])!=q.size*4:raise ValueError("Dimension mismatch")
                    s=float(np.frombuffer(r["vector"],dtype="<f4")@q)
                    if not math.isfinite(s):raise ValueError("Invalid vector")
                    best[r["entry_id"]]=max(s,best.get(r["entry_id"],-2.))
            refs=[]
            for i,s in sorted(best.items(),key=lambda x:(-x[1],x[0]))[:limit]:
                live=self.m.continuity.explicit.read(ns,i)
                if live and live["active"]:refs.append({"ref":"explicit:"+str(i),"cosine":s})
            return {"refs":refs,"embedding_calls":1,"status":"ok" if members<=set(best) else "partial"}
        except Exception as exc:return {"refs":[],"embedding_calls":1,"status":"partial","error":str(exc)}
    def retrieve(self,ns,query,focus,*,limit=3):
        """Global packet unchanged; extra refs are advisory and separately labeled."""
        global_packet=self.m.retrieve_semantic(ns,query)
        return {"global":global_packet,"topic":self.candidates(ns,query,focus,limit=limit),
                "policy":"Topic hints do not establish truth, permission, or completeness. Global retrieval remains available."}
