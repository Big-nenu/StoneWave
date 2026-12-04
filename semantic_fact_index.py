"""Process-local, scoped snapshot index. Canonical SQLite remains the source of truth.
Persistent read connection observes other connections' commits via PRAGMA data_version.
No writes/triggers/migrations; FTS and normalized vectors live in RAM.
"""
import json,sqlite3,time,threading
from collections import OrderedDict,defaultdict
from contextlib import closing
import numpy as np
from embedding_codec import array as embedding_array
from episode_search import unit

class FactSnapshot:
    def __init__(self,rows,version,scheme,literal_parser):
        self.version=version;self.scheme=scheme;self.rows={};self.matrices={};self.invalid=[];self.literals=defaultdict(list)
        t=time.perf_counter();groups=defaultdict(list)
        for r in rows:
            ref=r["location"]+":"+str(r["row_id"])
            self.rows[ref]={k:v for k,v in r.items() if k!="embedding"}
            for term in literal_parser(r["content"]):self.literals[term].append(ref)
            try:
                v=unit(embedding_array(r["embedding"]));groups[v.size].append((ref,v))
            except (ValueError,TypeError,OverflowError) as exc:self.invalid.append(f"Invalid vector {ref}: {exc}")
        for dim,items in groups.items():
            self.matrices[dim]=([ref for ref,v in items],np.asarray([v for ref,v in items],dtype=np.float32))
        self.vector_ms=(time.perf_counter()-t)*1000
        t=time.perf_counter()
        self.fts=sqlite3.connect(":memory:",check_same_thread=False)
        try:
            self.fts.execute("CREATE VIRTUAL TABLE scoped_fts USING fts5(ref UNINDEXED, body, tokenize='unicode61 remove_diacritics 2')")
            self.fts.executemany("INSERT INTO scoped_fts VALUES(?,?)",[(ref,r["content"]) for ref,r in self.rows.items()])
        except Exception:self.fts.close();raise
        self.fts_ms=(time.perf_counter()-t)*1000
    def close(self):self.fts.close()
    def lookup(self,q,terms,literal_terms,lexical_limit):
        t=time.perf_counter();scores={};history_scores={};errors=[]
        if q is not None:
            errors.extend(self.invalid)
            for dim,(refs,matrix) in self.matrices.items():
                if dim!=q.size:
                    errors.extend(f"Invalid vector {ref}: Dimension mismatch" for ref in refs);continue
                for ref,s in zip(refs,matrix@q):
                    target=history_scores if self.rows[ref]["state"]=="retired" else scores
                    target[ref]=float(s)
        vector_search_ms=(time.perf_counter()-t)*1000;t=time.perf_counter()
        lex=[];histlex=[]
        if terms and lexical_limit:
            for ref,rank in self.fts.execute("SELECT ref,bm25(scoped_fts) FROM scoped_fts WHERE scoped_fts MATCH ? ORDER BY bm25(scoped_fts),ref",(" OR ".join('"'+w+'"' for w in terms),)):
                target=histlex if self.rows[ref]["state"]=="retired" else lex
                if len(target)<lexical_limit:target.append(ref)
                if len(lex)>=lexical_limit and len(histlex)>=lexical_limit:break
        exact_set={ref for term in literal_terms for ref in self.literals.get(term,())}
        exact=[ref for ref in self.rows if ref in exact_set] if exact_set else []
        return self.rows,scores,history_scores,lex,histlex,exact,errors,{"vector_search_ms":round(vector_search_ms,3),"lexical_search_ms":round((time.perf_counter()-t)*1000,3)}
class FactIndex:
    def __init__(self,db,literal_parser,max_entries=2):
        self.conn=sqlite3.connect(db,check_same_thread=False)
        self.conn.row_factory=sqlite3.Row;self.conn.execute("PRAGMA query_only=ON")
        self.literal_parser=literal_parser;self.max_entries=max_entries
        self.lock=threading.RLock();self.entries=OrderedDict();self.closed=False
    def _version(self):return self.conn.execute("PRAGMA data_version").fetchone()[0]
    def _clear(self):
        for entry in self.entries.values():entry.close()
        self.entries.clear()
    def close(self):
        with self.lock:
            if not self.closed:self._clear();self.conn.close();self.closed=True
    def lookup(self,namespace,history,scheme,q,terms,literal_terms,lexical_limit,*,cached=True):
        with self.lock:
            if self.closed:raise RuntimeError("Fact index closed")
            version=self._version();key=(namespace,history);entry=self.entries.get(key)
            if any(e.version!=version or e.scheme!=scheme for e in self.entries.values()):
                self._clear();entry=None
            hit=cached and entry is not None
            load_ms=0.;vector_ms=0.;fts_ms=0.
            if not hit:
                # Snapshot version before reading, reject publication if a commit races rebuild.
                for attempt in range(3):
                    t=time.perf_counter();version=self._version()
                    self.conn.execute("BEGIN")
                    try:
                        stored=self.conn.execute("SELECT value FROM meta WHERE key='embed_scheme'").fetchone()
                        if not stored or stored[0]!=scheme:raise ValueError("Embedding scheme mismatch")
                        rows=[dict(r) for r in self.conn.execute("SELECT * FROM unified_catalog_v1 WHERE namespace=? AND (state IN ('active','archived') OR (? AND state='retired')) ORDER BY location,row_id LIMIT 50001",(namespace,int(history)))]
                        if len(rows)>50000:raise ValueError("Prototype fact scan limit exceeded")
                    finally:self.conn.rollback()
                    load_ms+=(time.perf_counter()-t)*1000
                    built=FactSnapshot(rows,version,scheme,self.literal_parser)
                    vector_ms+=built.vector_ms;fts_ms+=built.fts_ms
                    if version==self._version():
                        entry=built;break
                    built.close();self._clear()
                else:raise RuntimeError("Facts changed repeatedly during index rebuild")
                if cached:
                    self.entries[key]=entry
                    while len(self.entries)>self.max_entries:self.entries.popitem(last=False)[1].close()
            else:self.entries.move_to_end(key)
            try:
                result=entry.lookup(q,terms,literal_terms,lexical_limit)
                # Detect concurrent commits during scoring. Do not return old retired/deleted facts.
                if version!=self._version():
                    self._clear();raise RuntimeError("Facts changed during retrieval; retry")
                result[-1].update(cache_hit=bool(hit),catalog_load_ms=round(load_ms,3),vector_prepare_ms=round(vector_ms,3),fts_build_ms=round(fts_ms,3),fact_count=len(entry.rows))
                return result
            finally:
                if not cached:entry.close()
