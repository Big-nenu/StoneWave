"""Bounded read interface for conversation continuity.

Explicit excerpts, derived claims and original messages stay separate.
The caller owns namespace authorization. Reading never advances synthesis,
writes memories, calls a generator or automatically indexes messages.
"""
import json
from contextlib import closing
from episode_store import _limit, _WORD, MAX_QUERY
from episode_explicit import ExplicitMemory
from episode_memory import EpisodeMemory

MAX_PAGE=10
PREVIEW_CHARS=800

def _preview(item):
    # Full literal excerpts remain available through ExplicitMemory.read.
    text=item["text"]
    result={**item,"text":text[:PREVIEW_CHARS],"characters":len(text),
            "truncated":len(text)>PREVIEW_CHARS}
    if "links" in result:
        # Do not return broken URLs; full links available by reading the item.
        result["links"]=[u for u in result["links"] if len(u)<=PREVIEW_CHARS][:5]
        result["links_truncated"]=len(result["links"])!=len(item["links"])
    return result

class ContinuityContext:
    def __init__(self,store,*,semantic=None):
        self.store=store
        self.explicit=ExplicitMemory(store)
        self.derived=EpisodeMemory(store)
        if semantic is not None and semantic.store.db_path.resolve()!=store.db_path.resolve():
            raise ValueError("Semantic search must use the same episode database")
        self.semantic=semantic

    def _matches(self,namespace,words,limit):
        # Separate bounded lexical matches across ALL active entries, not just
        # the current page. Ranking is a retrieval signal, not truth/confidence.
        with closing(self.store._connect()) as c,c:
            c.execute("BEGIN")
            def score(text):
                tokens=set(w.casefold() for w in _WORD.findall(text or ""))
                return sum(w in tokens for w in words)
            c.create_function("continuity_score",1,score,deterministic=True)
            ex=c.execute("""SELECT e.id,continuity_score(e.quote) AS score
                FROM episode_explicit e WHERE e.namespace=?
                AND NOT EXISTS(SELECT 1 FROM episode_explicit_retired r WHERE r.entry_id=e.id)
                AND continuity_score(e.quote)>0 ORDER BY score DESC,e.id DESC LIMIT ?""",(namespace,limit+1)).fetchall()
            der=c.execute("""SELECT id,payload,continuity_score(json_extract(payload,'$.text')) AS score
                FROM episode_memory_entries WHERE namespace=? AND replaced_by IS NULL
                AND continuity_score(json_extract(payload,'$.text'))>0
                ORDER BY score DESC,id DESC LIMIT ?""",(namespace,limit+1)).fetchall()
            return {
                "strategy":"lexical_token_overlap","scores_are_confidence":False,
                "explicit":{"items":[{**_preview(self.explicit._item(self.explicit._row(c,namespace,r["id"]))),"score":r["score"]} for r in ex[:limit]],"more":len(ex)>limit},
                "derived":{"items":[{**_preview({"id":r["id"],**json.loads(r["payload"]),"replaced_by":None}),"score":r["score"]} for r in der[:limit]],"more":len(der)>limit}
            }

    def get(self,namespace,*,query=None,limit=5,explicit_after_id=0,derived_after_id=0,use_semantic=False):
        self.store._scope(namespace)
        _limit(limit,MAX_PAGE)
        if type(use_semantic) is not bool:raise ValueError("Invalid semantic option")
        if use_semantic and (query is None or self.semantic is None):
            raise ValueError("Semantic query requires configured search and query text")
        if query is not None:
            if not isinstance(query,str) or not query.strip() or len(query)>MAX_QUERY:
                raise ValueError("Invalid query")
            words=list(dict.fromkeys(w.casefold() for w in _WORD.findall(query)))
            if not 1<=len(words)<=32:raise ValueError("Query must contain 1 to 32 distinct terms")
        explicit=self.explicit.list(namespace,after_id=explicit_after_id,limit=limit)
        derived=self.derived.get(namespace,after_id=derived_after_id,limit=limit)
        explicit["items"]=[_preview(i) for i in explicit["items"]]
        derived["items"]=[_preview(i) for i in derived["items"]]
        recent=self.store.recent(namespace,limit=limit)
        matches=self._matches(namespace,words,limit) if query is not None else None
        retrieval=None
        if query is not None:
            if use_semantic:
                retrieval=self.semantic.search(namespace,query,limit=limit)
            else:
                retrieval={"strategy":"lexical","results":self.store.search(namespace,query,limit=limit)}
        return {"namespace":namespace,"explicit":explicit,"derived":derived,
                "recent_messages":recent,"memory_matches":matches,"episode_matches":retrieval,
                "source_policy":"Original messages and explicit excerpts are provenance, not independent truth verification. Derived claims may be incomplete or wrong. Read original sources before resolving conflicts.",
                "consistency":"independent_read_snapshots","read_only":True}
