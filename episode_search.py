"""Optional semantic index over original episode messages.

Indexes are disposable, scoped to the embedding scheme, and never replace
original text. All inference happens outside database write transactions.
"""
import math
import sqlite3
from contextlib import closing

import numpy as np

from episode_store import _limit, MAX_QUERY
from llm import Embedder

CHUNK_SIZE = 1200
OVERLAP = 200
MAX_INDEX_MESSAGES = 50
MAX_SEARCH_CHUNKS = 20000
EMBED_BATCH = 16


def chunks(text):
    start = 0
    while start < len(text):
        end = min(start + CHUNK_SIZE, len(text))
        yield start, end, text[start:end]
        if end == len(text):
            break
        start = end - OVERLAP


def unit(vector):
    try:
        v = np.asarray(vector, dtype=np.float32)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError("Invalid embedding") from exc
    if v.ndim != 1 or not 1 <= v.size <= 8192 or not np.isfinite(v).all():
        raise ValueError("Invalid embedding")
    norm = float(np.linalg.norm(v.astype(np.float64)))
    if not math.isfinite(norm) or norm == 0:
        raise ValueError("Invalid embedding norm")
    return (v / norm).astype("<f4")


class EpisodeSearch:
    def __init__(self, store, embedder=None):
        self.store = store
        self.embedder = embedder if embedder is not None else Embedder()
        self.scheme = "episode-v1|" + self.embedder.scheme
        if not isinstance(self.scheme, str) or not self.scheme or len(self.scheme) > 1000:
            raise ValueError("Invalid embedding scheme")
        with closing(store._connect()) as conn, conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS episode_vectors (
                episode_id INTEGER NOT NULL REFERENCES episode_messages(id) ON DELETE CASCADE,
                scheme TEXT NOT NULL, start INTEGER NOT NULL, end INTEGER NOT NULL,
                dimensions INTEGER NOT NULL, vector BLOB NOT NULL,
                PRIMARY KEY(episode_id,scheme,start)
            )""")
            conn.execute("""CREATE TABLE IF NOT EXISTS episode_indexed (
                episode_id INTEGER NOT NULL REFERENCES episode_messages(id) ON DELETE CASCADE,
                scheme TEXT NOT NULL, PRIMARY KEY(episode_id,scheme)
            )""")

    def index(self, namespace, *, limit=MAX_INDEX_MESSAGES):
        """Explicit bounded work. Failed messages remain pending for retry."""
        self.store._scope(namespace)
        _limit(limit, MAX_INDEX_MESSAGES)
        with closing(self.store._connect()) as conn:
            pending = conn.execute("""SELECT m.id,m.content FROM episode_messages m
                WHERE m.namespace=? AND NOT EXISTS (SELECT 1 FROM episode_indexed i
                WHERE i.episode_id=m.id AND i.scheme=?) ORDER BY m.id LIMIT ?""",
                (namespace,self.scheme,limit)).fetchall()
        indexed = 0
        error = None
        for row in pending:
            parts = list(chunks(row["content"]))
            vectors = []
            try:
                for offset in range(0,len(parts),EMBED_BATCH):
                    batch = parts[offset:offset+EMBED_BATCH]
                    answer = self.embedder.docs([p[2] for p in batch])
                    if not isinstance(answer,list) or len(answer)!=len(batch):
                        raise ValueError("Incomplete embedding batch")
                    vectors.extend(unit(v) for v in answer)
                if len({v.size for v in vectors}) != 1:
                    raise ValueError("Inconsistent embedding dimensions")
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
                break
            with closing(self.store._connect()) as conn, conn:
                conn.execute("BEGIN IMMEDIATE")
                live = conn.execute("SELECT content FROM episode_messages WHERE id=? AND namespace=?",(row["id"],namespace)).fetchone()
                if live is None or live[0] != row["content"]:
                    continue
                if conn.execute("SELECT 1 FROM episode_indexed WHERE episode_id=? AND scheme=?",(row["id"],self.scheme)).fetchone():
                    continue
                conn.executemany("INSERT INTO episode_vectors VALUES (?,?,?,?,?,?)",
                    [(row["id"],self.scheme,a,b,int(v.size),v.tobytes()) for (a,b,_),v in zip(parts,vectors)])
                conn.execute("INSERT INTO episode_indexed VALUES (?,?)",(row["id"],self.scheme))
                indexed += 1
        return {"indexed":indexed,"remaining":self.pending(namespace),"error":error}

    def pending(self, namespace, conversation_id=None):
        self.store._scope(namespace, conversation_id)
        clause = " AND m.conversation_id=?" if conversation_id is not None else ""
        args = (namespace,self.scheme,conversation_id) if conversation_id is not None else (namespace,self.scheme)
        with closing(self.store._connect()) as conn:
            return conn.execute("""SELECT count(*) FROM episode_messages m WHERE m.namespace=?
                AND NOT EXISTS (SELECT 1 FROM episode_indexed i WHERE i.episode_id=m.id AND i.scheme=?)""" + clause,args).fetchone()[0]

    def search(self, namespace, query, *, conversation_id=None, limit=10, query_vector=None):
        """Return semantic-first candidates and a separate lexical ranking."""
        self.store._scope(namespace,conversation_id)
        _limit(limit)
        if not isinstance(query,str) or not query.strip() or len(query)>MAX_QUERY:
            raise ValueError("Invalid query")
        # The lexical path remains useful when Ollama is down.
        lexical_error = None
        try:
            lexical = self.store.search(namespace,query,conversation_id=conversation_id,limit=20)
        except ValueError as exc:
            lexical, lexical_error = [], str(exc)
        pending = self.pending(namespace,conversation_id)
        semantic = []
        error = None
        try:
            if query_vector is None:
                query_vectors = self.embedder.queries([query])
                if not isinstance(query_vectors,list) or len(query_vectors)!=1:
                    raise ValueError("Incomplete query embedding")
                query_vector=query_vectors[0]
            q = unit(query_vector)
            clause = " AND m.conversation_id=?" if conversation_id is not None else ""
            args = (namespace,self.scheme,conversation_id) if conversation_id is not None else (namespace,self.scheme)
            with closing(self.store._connect()) as conn:
                rows = conn.execute("""SELECT m.id,m.namespace,m.conversation_id,m.message_id,
                    m.ordinal,m.role,m.occurred_at,length(m.content) AS characters,
                    substr(m.content,v.start+1,400) AS excerpt,v.start,v.end,v.dimensions,v.vector
                    FROM episode_vectors v JOIN episode_messages m ON m.id=v.episode_id
                    JOIN episode_indexed i ON i.episode_id=v.episode_id AND i.scheme=v.scheme
                    WHERE m.namespace=? AND v.scheme=?""" + clause +
                    " ORDER BY m.id,v.start LIMIT ?",args+(MAX_SEARCH_CHUNKS+1,))
                best = {}
                for count,row in enumerate(rows,1):
                    if count>MAX_SEARCH_CHUNKS:
                        raise ValueError("Semantic search exceeds chunk limit; narrow to a conversation")
                    if row["dimensions"] != q.size or len(row["vector"])!=q.size*4:
                        raise ValueError("Embedding dimensions changed; rebuild with a new scheme")
                    score = float(np.frombuffer(row["vector"],dtype="<f4") @ q)
                    if not math.isfinite(score):
                        raise ValueError("Invalid stored vector")
                    if row["id"] not in best or score>best[row["id"]][0]:
                        hit = {**self.store._reference(row), "preview":row["excerpt"],
                               "characters":row["characters"], "full_message_available":True,
                               "semantic_score":score,"match_start":row["start"],"match_end":row["end"]}
                        best[row["id"]] = (score,row["occurred_at"],row["id"],hit)
            semantic = [item[3] for item in sorted(best.values(),key=lambda item:(-item[0],-item[1],-item[2]))[:20]]
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            semantic = []
        # The first real benchmark favored semantic retrieval over rank fusion.
        # Keep lexical candidates available for exact terms, identifiers and URLs.
        lexical_ranks = {(hit["conversation_id"],hit["message_id"]): rank
                         for rank,hit in enumerate(lexical,1)}
        results = []
        for rank,hit in enumerate(semantic,1):
            key = (hit["conversation_id"],hit["message_id"])
            item = {**hit,"semantic_rank":rank}
            if key in lexical_ranks:
                item["lexical_rank"] = lexical_ranks[key]
            results.append(item)
        seen = {(hit["conversation_id"],hit["message_id"]) for hit in results}
        for rank,hit in enumerate(lexical,1):
            if (hit["conversation_id"],hit["message_id"]) not in seen:
                results.append({**hit,"lexical_rank":rank})
        return {"results":results[:limit],"lexical":lexical[:limit],"semantic":semantic[:limit],
                "strategy":"semantic_first","scores_are_confidence":False,
                "pending_messages":pending,"semantic_error":error,"lexical_error":lexical_error,
                "status":"partial" if error or lexical_error or pending else "ok"}
