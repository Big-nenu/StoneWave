"""Experimental unified read facade: legacy facts remain canonical; episodes remain original evidence.
No promotion, synthesis, energy mutation or automatic restoration during a unified read.
Use explicit isolated paths, never a default production database.
"""
import json, sqlite3, math
from contextlib import closing
from pathlib import Path
import numpy as np
from embedding_codec import array as embedding_array
import mem_engine as sw
from episode_store import EpisodeStore, MAX_QUERY, _limit
from episode_search import EpisodeSearch
from episode_context import ContinuityContext

VIEW="""CREATE VIEW IF NOT EXISTS unified_catalog_v1 AS
SELECT 'library' AS location,id AS row_id,namespace,content,embedding,energy,
'active' AS state,id AS original_id,created_at,source,NULL AS replaced_by FROM facts
UNION ALL SELECT 'basement',id,namespace,content,embedding,energy,
CASE WHEN reason='contradiccion' THEN 'contradicted' ELSE 'archived' END,
original_fact_id,created_at,source,NULL FROM archived_facts
UNION ALL SELECT 'trash',id,namespace,content,embedding,energy,
CASE WHEN reason='reemplazado' THEN 'retired' ELSE 'forgotten' END,
NULL,NULL,NULL,replaced_by FROM trash"""

class UnifiedMemory:
    def __init__(self,facts_db,episodes_db,*,embedder=None,generator=None,decider=None,incremental_index=False,binary_embeddings=False,source_index=False,desk_priority=False):
        if not facts_db or not episodes_db or str(facts_db)==":memory:" or str(episodes_db)==":memory:":
            raise ValueError("Explicit database paths required")
        f,e=Path(facts_db).resolve(),Path(episodes_db).resolve()
        if f==e:raise ValueError("Facts and episodes require separate paths")
        # Refuse databases of other types before opening the legacy engine.
        if f.exists():
            with closing(sqlite3.connect(f)) as c:
                names={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if names and not {"facts","meta"}<=names:raise ValueError("Not a StoneWave facts database")
        self.store=EpisodeStore(e)
        self.engine=sw.StoneWaveEngine(db_path=str(f),embedder=embedder,generator=generator,decider=decider,binary_embeddings=binary_embeddings)
        self.db=str(f)
        with closing(sqlite3.connect(f)) as c:
            c.execute(VIEW);c.commit()
        self.semantic=EpisodeSearch(self.store,embedder=self.engine.embedder)
        self.continuity=ContinuityContext(self.store,semantic=self.semantic)
        if type(source_index) is not bool:raise ValueError("Invalid source index option")
        self.explicit_semantic=None
        if source_index:
            from explicit_semantic import ExplicitSemantic
            self.explicit_semantic=ExplicitSemantic(self.store,self.engine.embedder)
        if type(desk_priority) is not bool:raise ValueError("Invalid desk priority option")
        self.desk_priority=None
        if desk_priority:
            from desk_memory import DeskMemory
            self.desk_priority=DeskMemory(self)
        from semantic_fact_index import FactIndex
        from unified_librarian import literals
        if type(incremental_index) is not bool:raise ValueError("Invalid incremental index option")
        if incremental_index:
            from incremental_fact_index import IncrementalFactIndex
            self.fact_index=IncrementalFactIndex(self.db,literals)
        else:self.fact_index=FactIndex(self.db,literals)
    def close(self):
        self.fact_index.close();self.engine.close()
    def record(self,namespace,conversation_id,messages):
        return self.store.record(namespace,conversation_id,messages)
    def index(self,namespace,limit=20):
        result=self.semantic.index(namespace,limit=limit)
        if self.explicit_semantic is not None:
            result["explicit"]=self.explicit_semantic.index(namespace,limit=limit)
            if result["explicit"]["error"] and not result["error"]:result["error"]=result["explicit"]["error"]
        return result
    def desk(self,namespace,*,token_budget=600,limit=5):
        self.store._scope(namespace);_limit(limit,10)
        if type(token_budget) is not int or not 100<=token_budget<=4000:raise ValueError("Invalid token budget")
        return {"namespace":namespace,"library_context":self.engine.get_context(namespace,token_budget=token_budget),
                "recent_messages":self.store.recent(namespace,limit=limit),
                "policy":"Recent messages are sources, not confirmed facts. Separate snapshot and budget."}
    def _catalog(self,namespace):
        with closing(sqlite3.connect(self.db)) as c:
            c.row_factory=sqlite3.Row;c.execute("BEGIN")
            scheme=c.execute("SELECT value FROM meta WHERE key='embed_scheme'").fetchone()
            if not scheme or scheme[0]!=self.engine.embedder.scheme:raise ValueError("Embedding scheme mismatch")
            return [dict(r) for r in c.execute("SELECT * FROM unified_catalog_v1 WHERE namespace=? ORDER BY location,row_id",(namespace,))]
    def retrieve_semantic(self,namespace,query,*,history=False,limit=12,lexical_limit=6,expand_links=True,semantic=True,cached=True):
        from semantic_retrieval import search
        return search(self,namespace,query,history=history,limit=limit,lexical_limit=lexical_limit,expand_links=expand_links,semantic=semantic,cached=cached)
    def recall(self,namespace,query,*,history=False,limit=5,use_semantic=True,selector=None,require_conversation=False):
        from unified_librarian import search
        return search(self,namespace,query,history=history,limit=limit,use_semantic=use_semantic,selector=selector,require_conversation=require_conversation)
    def locations(self,namespace):
        self.store._scope(namespace)
        counts={}
        for r in self._catalog(namespace):
            k=r["location"]+":"+r["state"];counts[k]=counts.get(k,0)+1
        with closing(self.store._connect()) as c:
            counts["conversation:source"]=c.execute("SELECT count(*) FROM episode_messages WHERE namespace=?",(namespace,)).fetchone()[0]
        return counts
    @staticmethod
    def _packet(row,score):
        return {k:row[k] for k in ("location","row_id","content","state","energy","original_id","created_at","source","replaced_by")}|{"similarity":score,"scores_are_confidence":False}
    def query(self,namespace,query,*,history=False,limit=5,use_semantic=True,wide=False):
        self.store._scope(namespace);_limit(limit,10)
        if not isinstance(query,str) or not query.strip() or len(query)>MAX_QUERY:raise ValueError("Invalid query")
        if type(history) is not bool or type(use_semantic) is not bool:raise ValueError("Invalid query options")
        rows=self._catalog(namespace);groups={"library":[],"basement":[],"trash":[]}
        errors=[];stones=[];valid=[];vectors=[];routing_signals={};wide_groups={k:[] for k in groups}
        try:
            stones=self.engine._make_stones(query);qv=self.engine.get_embeddings(stones)
            if not qv or any(v is None for v in qv):raise ValueError("Incomplete query embeddings")
            q=np.asarray(qv,dtype=np.float32)
            if q.ndim!=2 or not np.isfinite(q).all() or np.any(np.linalg.norm(q,axis=1)==0):raise ValueError("Invalid query vectors")
            for r in rows:
                if r["state"] in ("forgotten","contradicted") or (r["location"]=="trash" and not history):continue
                try:
                    v=embedding_array(r["embedding"])
                    if v.shape!=(q.shape[1],) or not np.isfinite(v).all() or np.linalg.norm(v)==0:raise ValueError("Invalid stored vector")
                    valid.append(r);vectors.append(v)
                except (ValueError,TypeError,OverflowError):errors.append("Invalid vector "+r["location"]+":"+str(r["row_id"]))
            if vectors:
                x=np.asarray(vectors,dtype=np.float32)
                active=x[[i for i,r in enumerate(valid) if r["location"]=="library"]]
                mu=active.mean(axis=0)*len(active)/(len(active)+sw.CENTER_PRIOR) if len(active) else np.zeros(q.shape[1],dtype=np.float32)
                scores=sw.StoneWaveEngine._unit(q,mu)@sw.StoneWaveEngine._unit(x,mu).T
                for location in groups:
                    loc=[i for i,r in enumerate(valid) if r["location"]==location]
                    waves=[]
                    for w in scores:
                        order=sorted(loc,key=lambda i:(-w[i],valid[i]["row_id"]))[:sw.WAVE_SIZE]
                        waves.append([(valid[i]["row_id"],float(w[i])) for i in order if w[i]>=sw.WAVE_MIN_SIM])
                    byid={valid[i]["row_id"]:valid[i] for i in loc}
                    if wide and loc:
                        # Shared uncentered cosine for routing only; centered wave ranking stays unchanged.
                        raw=sw.StoneWaveEngine._unit(q[:1],None)@sw.StoneWaveEngine._unit(x,None).T
                        routing_signals[location]=float(max(raw[0,i] for i in loc))
                        direct=sorted(loc,key=lambda i:(-scores[0,i],valid[i]["row_id"]))[:6 if location=="library" else 2]
                        wide_groups[location]=[self._packet(valid[i],float(scores[0,i])) for i in direct]

                    if location!="trash":
                        table="facts" if location=="library" else "archived_facts"
                        ranked=self.engine._rank(waves,namespace,table,use_links=(location=="library"))
                        for score,id,_,text in ranked:
                            # Suppress stale/cross-scope results if the original ranker reads a different snapshot.
                            if id in byid and byid[id]["content"]==text:groups[location].append(self._packet(byid[id],score))
                    else:
                        score={}
                        for j,w in enumerate(waves):
                            for id,s in w:score[id]=score.get(id,0)+s*(1 if j==0 else sw.ANGLE_WEIGHT)
                        groups[location]=[self._packet(byid[i],float(score[i])) for i in sorted(score,key=score.get,reverse=True)[:limit]]
                    groups[location]=groups[location][:limit]
        except (ValueError,TypeError,RuntimeError) as exc:errors.append(str(exc))
        if wide:
            import re, unicodedata
            def tokens(text):
                return set(re.findall(r"[^\W_]+", "".join(c for c in unicodedata.normalize("NFKD",text.casefold()) if not unicodedata.combining(c))))
            stop=set("que cual cuales como cuando donde el la los las de del un una se en y o a por para al es esta tiene era usa utiliza con su sus te me nos lo".split())
            words=tokens(query)-stop
            for loc in groups:
                candidates=[r for r in rows if r["location"]==loc and r["state"] not in ("forgotten","contradicted") and (loc!="trash" or history)]
                lexical=sorted(candidates,key=lambda r:(-len(words & tokens(r["content"])),r["row_id"]))
                union=wide_groups[loc]+groups[loc]+[self._packet(r,None) for r in lexical[:4 if loc=="library" else 1] if words & tokens(r["content"])]
                wide_groups[loc]=list({r["row_id"]:r for r in reversed(union)}.values())[::-1]
        # Exact lexical references are preserved independently of semantic ranking.
        import re
        pattern=r"https?://[^\s<>]+|\b[A-Z]{2,}-\d+\b|\b[\w-]+(?:\.[\w-]+){2,}\b"
        identifiers={s.casefold() for s in re.findall(pattern,query)}
        exact=[self._packet(r,None) for r in rows if r["state"] not in ("forgotten","contradicted") and (r["location"]!="trash" or history) and identifiers.intersection(s.casefold() for s in re.findall(pattern,r["content"]))]
        # Use actual continuity store/index; never replicate message bodies into facts DB.
        try:
            evidence=self.continuity.get(namespace,query=query,limit=limit,use_semantic=use_semantic)
        except ValueError as exc:
            errors.append(str(exc));evidence=None
        return {"namespace":namespace,"stones":stones,"locations":groups,"literal_facts":exact[:limit],
                "wide_locations":wide_groups if wide else None,"routing_signals":routing_signals,"conversation_evidence":evidence,"history_requested":history,"errors":errors,
                "status":"partial" if errors or (evidence and evidence.get("episode_matches",{}).get("status")=="partial") else "candidates",
                "consistency":"independent read snapshots; not a transaction across both databases",
                "policy":"Candidates, not a verified answer. Retired facts are historical only. Explicit and derived entries are separate evidence, never automatically injected."}
