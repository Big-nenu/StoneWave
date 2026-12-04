"""Opt-in experimental change journal + in-memory index. Canonical facts unchanged.
Journal stores only table location and row id; transactionally follows SQL writes.
No trigger is installed unless explicitly enabled on the experimental database.
"""
import json,sqlite3,time
from collections import defaultdict
from contextlib import closing
import numpy as np
from embedding_codec import array as embedding_array
from episode_search import unit
from semantic_fact_index import FactIndex,FactSnapshot

JOURNAL="sw_index_changes_v1"
KEEP=10000
TABLES={"facts":"library","archived_facts":"basement","trash":"trash"}
def trigger_sql():
    out={}
    for table,location in TABLES.items():
        for event in ("INSERT","UPDATE","DELETE"):
            name=f"sw_ix_v1_{table}_{event.lower()}"
            keys=["OLD.id","NEW.id"] if event=="UPDATE" else ["NEW.id" if event=="INSERT" else "OLD.id"]
            # Log both keys, even if namespace changed. No text or embedding in journal.
            body="".join(f"INSERT INTO {JOURNAL}(location,row_id) VALUES('{location}',{key});" for key in keys)
            body+=f"DELETE FROM {JOURNAL} WHERE seq <= (SELECT MAX(seq)-{KEEP} FROM {JOURNAL});"
            out[name]=f"CREATE TRIGGER {name} AFTER {event} ON {table} BEGIN {body} END"
    return out
def install(db):
    with closing(sqlite3.connect(db)) as c,c:
        c.execute("BEGIN IMMEDIATE")
        c.execute(f"CREATE TABLE IF NOT EXISTS {JOURNAL}(seq INTEGER PRIMARY KEY AUTOINCREMENT,location TEXT NOT NULL,row_id INTEGER NOT NULL)")
        for name,sql in trigger_sql().items():
            existing=c.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name=?",(name,)).fetchone()
            if existing and existing[0]!=sql:raise ValueError("Unexpected existing index trigger: "+name)
            if not existing:c.execute(sql)
def order(ref):
    loc,i=ref.split(":");return loc,int(i)
def ref_of(r):return r["location"]+":"+str(r["row_id"])

class IncrementalSnapshot(FactSnapshot):
    def __init__(self,rows,version,scheme,parser,seq):
        super().__init__(rows,version,scheme,parser)
        self.seq=seq;self.parser=parser
        self.vectors={ref:matrix[i] for refs,matrix in self.matrices.values() for i,ref in enumerate(refs)}
        self.bad={s.split(": ",1)[0].removeprefix("Invalid vector "):s for s in self.invalid}
        self.terms={ref:set(parser(r["content"])) for ref,r in self.rows.items()}
    def patch(self,changed,rows,version,seq):
        started=time.perf_counter()
        replacements={ref_of(r):r for r in rows};newrows=dict(self.rows)
        # Returned row mappings from an earlier lookup must remain immutable.
        vectors=dict(self.vectors);bad=dict(self.bad)
        terms=dict(self.terms);literal_map={k:set(v) for k,v in self.literals.items()}
        fts_updates=[];processed=0
        for ref in changed:
            old=newrows.pop(ref,None);new=replacements.get(ref)
            vectors.pop(ref,None);bad.pop(ref,None)
            for term in terms.pop(ref,set()):
                literal_map[term].discard(ref)
                if not literal_map[term]:del literal_map[term]
            if new is not None:
                processed+=1
                newrows[ref]={k:v for k,v in new.items() if k!="embedding"}
                terms[ref]=set(self.parser(new["content"]))
                for term in terms[ref]:literal_map.setdefault(term,set()).add(ref)
                try:vectors[ref]=unit(embedding_array(new["embedding"]))
                except (ValueError,TypeError,OverflowError) as exc:bad[ref]=f"Invalid vector {ref}: {exc}"
            if (old is not None or new is not None) and (old is None or new is None or old["content"]!=new["content"]):
                fts_updates.append((ref,new["content"] if new else None))
        if len(newrows)>50000:raise ValueError("Prototype fact scan limit exceeded")
        newrows=dict(sorted(newrows.items(),key=lambda z:order(z[0])))
        grouped=defaultdict(list)
        for ref in newrows:
            if ref in vectors:grouped[vectors[ref].size].append(ref)
        matrices={dim:(refs,np.asarray([vectors[ref] for ref in refs],dtype=np.float32)) for dim,refs in grouped.items()}
        vector_ms=(time.perf_counter()-started)*1000
        t=time.perf_counter()
        with self.fts:
            for ref,body in fts_updates:
                self.fts.execute("DELETE FROM scoped_fts WHERE ref=?",(ref,))
                if body is not None:self.fts.execute("INSERT INTO scoped_fts VALUES(?,?)",(ref,body))
        self.rows=newrows;self.matrices=matrices
        self.vectors={ref:matrix[i] for refs,matrix in matrices.values() for i,ref in enumerate(refs)}
        self.bad=bad;self.invalid=[bad[ref] for ref in newrows if ref in bad];self.terms=terms
        self.literals=literal_map;self.version=version;self.seq=seq
        return processed,vector_ms,(time.perf_counter()-t)*1000

class IncrementalFactIndex(FactIndex):
    def __init__(self,db,parser,max_entries=2):
        install(db);super().__init__(db,parser,max_entries)
        self.schema=self.conn.execute("PRAGMA schema_version").fetchone()[0]
    def _guard(self):
        schema=self.conn.execute("PRAGMA schema_version").fetchone()[0]
        if schema!=self.schema:
            self._clear()
            actual=dict(self.conn.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger'"))
            if any(actual.get(k)!=v for k,v in trigger_sql().items()):
                raise RuntimeError("Incremental journal triggers missing or changed; reopen or disable incremental index")
            self.schema=schema
    def lookup(self,namespace,history,scheme,q,terms,literal_terms,lexical_limit,*,cached=True):
        with self.lock:
            if self.closed:raise RuntimeError("Fact index closed")
            t=time.perf_counter();version=self._version();self._guard();key=(namespace,history);entry=self.entries.get(key) if cached else None
            changed=None;rows=[];seq=0;mode="warm"
            self.conn.execute("BEGIN")
            try:
                stored=self.conn.execute("SELECT value FROM meta WHERE key='embed_scheme'").fetchone()
                if not stored or stored[0]!=scheme:raise ValueError("Embedding scheme mismatch")
                low,high=self.conn.execute(f"SELECT MIN(seq),MAX(seq) FROM {JOURNAL}").fetchone();seq=high or 0
                if entry is None or entry.scheme!=scheme:mode="rebuild"
                elif entry.version!=version:
                    # If there is no reliable contiguous journal, conservatively rebuild.
                    if not low or seq<=entry.seq or low>entry.seq+1:mode="rebuild"
                    else:
                        logs=self.conn.execute(f"SELECT seq,location,row_id FROM {JOURNAL} WHERE seq>? ORDER BY seq",(entry.seq,)).fetchall()
                        if len(logs)!=seq-entry.seq or any(r["seq"]!=entry.seq+i for i,r in enumerate(logs,1)):mode="rebuild"
                        else:
                            changed={f"{r['location']}:{r['row_id']}" for r in logs}
                            if len(changed)>1000:mode="rebuild"
                            else:mode="incremental"
                predicate="namespace=? AND (state IN ('active','archived') OR (? AND state='retired'))"
                if mode=="rebuild":
                    rows=[dict(r) for r in self.conn.execute("SELECT * FROM unified_catalog_v1 WHERE "+predicate+" ORDER BY location,row_id LIMIT 50001",(namespace,int(history)))]
                    if len(rows)>50000:raise ValueError("Prototype fact scan limit exceeded")
                elif mode=="incremental":
                    for loc in TABLES.values():
                        ids=[int(ref.split(":")[1]) for ref in changed if ref.startswith(loc+":")]
                        # Query canonical tables directly via view; only changed IDs read.
                        if ids:
                            marks=",".join("?" for _ in ids)
                            rows.extend(dict(r) for r in self.conn.execute("SELECT * FROM unified_catalog_v1 WHERE "+predicate+f" AND location=? AND row_id IN ({marks})",(namespace,int(history),loc,*ids)))
            finally:self.conn.rollback()
            load_ms=(time.perf_counter()-t)*1000;vector_ms=fts_ms=0.;processed=0
            old=entry
            try:
                if mode=="rebuild":
                    entry=IncrementalSnapshot(rows,version,scheme,self.literal_parser,seq)
                    vector_ms=entry.vector_ms;fts_ms=entry.fts_ms;processed=len(rows)
                    if cached and old:old.close();self.entries.pop(key,None)
                elif mode=="incremental":
                    processed,vector_ms,fts_ms=entry.patch(changed,rows,version,seq)
                if version!=self._version():raise RuntimeError("Facts changed during index refresh; retry")
                if cached:
                    self.entries[key]=entry;self.entries.move_to_end(key)
                    while len(self.entries)>self.max_entries:self.entries.popitem(last=False)[1].close()
                result=entry.lookup(q,terms,literal_terms,lexical_limit)
                if version!=self._version():raise RuntimeError("Facts changed during retrieval; retry")
                result[-1].update(cache_hit=mode=="warm",refresh_mode=mode,changed_refs=len(changed or ()),processed_rows=processed,catalog_load_ms=round(load_ms,3),vector_prepare_ms=round(vector_ms,3),fts_build_ms=round(fts_ms,3),fact_count=len(entry.rows))
                return result
            except Exception:
                if entry is not None and entry not in self.entries.values():entry.close();entry=None
                self._clear();raise
            finally:
                if not cached and entry is not None:entry.close()
