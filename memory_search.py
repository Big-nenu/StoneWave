"""Búsqueda de evidencia para el MCP. Cada estado se clasifica por separado."""
import math
import re
import sqlite3
import unicodedata
from collections import Counter
from contextlib import closing

from mem_engine import RESULTS, STOPWORDS


QUERY_MIN_SIM = 0.32
SECONDARY_MIN_SIM = 0.42
IDENTIFIERS = re.compile(r"\b[a-z]{2,}[-_]\d{2,}\b")
QUERY_STOPWORDS = STOPWORDS | {
    "anotado", "antes", "archivo", "actual", "anterior", "cambio", "consta",
    "dato", "detalle", "guardado", "indica", "memoria", "pasado", "queda",
    "quedo", "recuerdo", "registrado", "segun", "sobre", "tenia", "tienen",
    "vigente", "ultimo",
}


def normalize(text):
    return "".join(
        char for char in unicodedata.normalize("NFKD", text.casefold())
        if not unicodedata.combining(char)
    )


def terms(text):
    return {word for word in re.findall(r"[^\W_]+", text)
            if len(word) > 2 and word not in QUERY_STOPWORDS}


def _rank(engine, table, rows, query, vector, namespace, limit, *, min_similarity=QUERY_MIN_SIM):
    """Reserva espacio para coincidencias literales y completa con similitud de la pregunta."""
    words = terms(query)
    anchors = set(IDENTIFIERS.findall(query))
    texts = {row["id"]: normalize(row["content"]) for row in rows}
    overlap = {rid: terms(text) & words for rid, text in texts.items()}
    frequencies = Counter(word for found in overlap.values() for word in found)
    lexical = []
    allowed = set(texts)
    if anchors:
        allowed = {rid for rid, text in texts.items() if anchors.intersection(IDENTIFIERS.findall(text))}
    for rid in allowed:
        found = overlap[rid]
        literal = len(query) >= 4 and query in texts[rid]
        if not (anchors or literal or len(found) >= 2 or (len(words) == 1 and found)):
            continue
        score = sum(math.log((len(rows) + 1) / (frequencies[word] + .5)) for word in found)
        lexical.append((rid, literal, score))
    lexical.sort(key=lambda row: (-row[1], -row[2], row[0]))
    semantic = []
    if vector is not None and allowed:
        candidate_ids, scores = engine._sims(vector, namespace, table)
        semantic = sorted(
            ((rid, float(score)) for rid, score in zip(candidate_ids, scores)
             if rid in allowed and score >= min_similarity),
            key=lambda row: (-row[1], row[0]),
        )
    ordered = dict.fromkeys([row[0] for row in lexical[:2]] + [row[0] for row in semantic] +
                            [row[0] for row in lexical[2:]])
    by_id = {row["id"]: dict(row) for row in rows}
    return [by_id[rid] for rid in list(ordered)[:limit]]


def search(engine, text, namespace):
    query = normalize(text).strip()
    result = {"active": [], "archived": [], "history": [], "conclusions": [], "semantic_available": True}
    if not query:
        return result
    vectors = engine.get_embeddings([text])
    vector = vectors[0] if vectors else None
    result["semantic_available"] = vector is not None
    with closing(engine._connect()) as conn:
        conn.row_factory = sqlite3.Row
        active = conn.execute("SELECT id, content FROM facts WHERE namespace=?", (namespace,)).fetchall()
        archived = conn.execute(
            "SELECT id, content FROM archived_facts WHERE namespace=? AND COALESCE(reason, '') != 'contradiccion'",
            (namespace,),
        ).fetchall()
        history = conn.execute("""
            SELECT t.id, t.content, t.reason, t.deleted_at AS deleted_ts, f.content AS current
            FROM trash t LEFT JOIN facts f ON f.id=t.replaced_by AND f.namespace=t.namespace
            WHERE t.namespace=?
        """, (namespace,)).fetchall()
        conclusions = conn.execute("SELECT id, content, status FROM conclusions WHERE namespace=?",
                                   (namespace,)).fetchall()
    result["active"] = _rank(engine, "facts", active, query, vector, namespace, RESULTS)
    asks_past = engine._asks_past(text)
    secondary_min = QUERY_MIN_SIM if asks_past else SECONDARY_MIN_SIM
    if not result["active"] or asks_past:
        result["archived"] = _rank(
            engine, "archived_facts", archived, query, vector, namespace, RESULTS, min_similarity=secondary_min,
        )
    result["history"] = _rank(
        engine, "trash", history, query, vector, namespace, 2, min_similarity=secondary_min,
    )
    result["conclusions"] = _rank(
        engine, "conclusions", conclusions, query, vector, namespace, 2, min_similarity=SECONDARY_MIN_SIM,
    )
    return result
