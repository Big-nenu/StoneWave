"""Rank related active memories. Scores are retrieval signals, never decisions."""
from episode_search import unit
from llm import Embedder

def candidates(claims, entries, embedder=None, limit=5):
    if type(limit) is not int or limit<1:
        raise ValueError("Invalid candidate limit")
    if not claims or not entries:
        return [[] for _ in claims]
    model=embedder if embedder is not None else Embedder()
    docs=model.docs([e["text"] for e in entries])
    queries=model.queries([c["text"] for c in claims])
    if not isinstance(docs,list) or not isinstance(queries,list) or len(docs)!=len(entries) or len(queries)!=len(claims):
        raise ValueError("Incomplete candidate embeddings")
    dv=[unit(v) for v in docs]
    qv=[unit(v) for v in queries]
    if len({v.size for v in dv+qv})!=1:
        raise ValueError("Candidate embedding dimension mismatch")
    return [
        sorted([dict(entry,score=float(d@q)) for entry,d in zip(entries,dv)],key=lambda e:(-e["score"],e["target"]))[:limit]
        for q in qv
    ]
