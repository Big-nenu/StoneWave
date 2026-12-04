"""Optional local conversation journal. Original sources, not inferred facts.

The client supplies stable conversation/message identifiers and the allowed
namespace. This module does not read chats, call models or inject memories
automatically. A separate database keeps the existing memory schema untouched.
"""
import math
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

MAX_MESSAGE = 100_000
MAX_QUERY = 1000
MAX_RESULTS = 20
MAX_BATCH = 100
MAX_BATCH_CHARS = 500_000
_URL = re.compile(r'https?://[^\s<>"\x60]+', re.IGNORECASE)
_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def _identifier(value, label, maximum=200):
    if not isinstance(value, str) or not value or value != value.strip() or len(value) > maximum or any(ord(c) < 32 for c in value):
        raise ValueError(f"Invalid {label}")
    return value


def _timestamp(value):
    if value is None:
        return None
    if isinstance(value, str):
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            raise ValueError("Timestamp must include a timezone")
        value = dt.timestamp()
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Invalid timestamp")
    try:
        datetime.fromtimestamp(value, timezone.utc)
    except (ValueError, OverflowError, OSError) as exc:
        raise ValueError("Timestamp out of range") from exc
    return float(value)


def _iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat().replace("+00:00", "Z")


def _limit(value, maximum=MAX_RESULTS):
    if type(value) is not int or not 1 <= value <= maximum:
        raise ValueError(f"Limit must be between 1 and {maximum}")
    return value


def extract_links(text):
    """Convenience extraction, not a URL validator. The source stays verbatim."""
    links = []
    for match in _URL.finditer(text):
        url = match.group(0).rstrip(".,;:!?")
        # Markdown closing delimiters are not normally part of the URL.
        while url.endswith(")") and url.count(")") > url.count("("):
            url = url[:-1]
        while url.endswith("]") and url.count("]") > url.count("["):
            url = url[:-1]
        try:
            parsed = urlsplit(url)
            if parsed.scheme.lower() in ("http", "https") and parsed.hostname and url not in links:
                links.append(url)
        except ValueError:
            continue
    return links


class EpisodeStore:
    """Append-only messages with scoped retrieval and explicit deletion.

    The caller chooses the path; never open or migrate StoneWave's facts DB.
    """
    def __init__(self, db_path):
        if not db_path or str(db_path) == ":memory:":
            raise ValueError("An explicit episode database path is required")
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            # Refuse existing non-episode databases instead of modifying them.
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if tables and "episode_metadata" not in tables:
                raise ValueError("Path is not an episode database")
            conn.execute("CREATE TABLE IF NOT EXISTS episode_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            version = conn.execute("SELECT value FROM episode_metadata WHERE key='schema_version'").fetchone()
            if version and version[0] != "1":
                raise ValueError("Unsupported episode database schema")
            conn.execute("""CREATE TABLE IF NOT EXISTS episode_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                namespace TEXT NOT NULL, conversation_id TEXT NOT NULL,
                message_id TEXT NOT NULL, ordinal INTEGER NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('user','assistant')),
                content TEXT NOT NULL, occurred_at REAL NOT NULL,
                recorded_at REAL NOT NULL,
                UNIQUE(namespace, conversation_id, message_id),
                UNIQUE(namespace, conversation_id, ordinal)
            )""")
            conn.execute("CREATE INDEX IF NOT EXISTS episode_recent ON episode_messages(namespace, occurred_at DESC, id DESC)")
            conn.execute("""CREATE TABLE IF NOT EXISTS episode_links (
                episode_id INTEGER NOT NULL REFERENCES episode_messages(id) ON DELETE CASCADE,
                ordinal INTEGER NOT NULL, url TEXT NOT NULL,
                PRIMARY KEY(episode_id, ordinal)
            )""")
            try:
                conn.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS episode_fts USING fts5(
                    content, content='episode_messages', content_rowid='id',
                    tokenize='unicode61 remove_diacritics 2'
                )""")
            except sqlite3.OperationalError as exc:
                raise RuntimeError("SQLite FTS5 is required for episode retrieval") from exc
            conn.execute("""CREATE TRIGGER IF NOT EXISTS episode_ai AFTER INSERT ON episode_messages BEGIN
                INSERT INTO episode_fts(rowid, content) VALUES(new.id, new.content);
            END""")
            conn.execute("""CREATE TRIGGER IF NOT EXISTS episode_ad AFTER DELETE ON episode_messages BEGIN
                INSERT INTO episode_fts(episode_fts, rowid, content) VALUES('delete', old.id, old.content);
            END""")
            conn.execute("INSERT OR IGNORE INTO episode_metadata VALUES('schema_version','1')")

    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA secure_delete=ON")
        return conn

    @staticmethod
    def _scope(namespace, conversation_id=None, *, required=False):
        _identifier(namespace, "namespace", 100)
        if required or conversation_id is not None:
            _identifier(conversation_id, "conversation_id")

    @staticmethod
    def _message(message):
        if not isinstance(message, dict) or set(message) - {"message_id", "role", "content", "occurred_at"} or not {"message_id", "role", "content"} <= set(message):
            raise ValueError("Expected message_id, role, content and optional occurred_at")
        mid = _identifier(message["message_id"], "message_id")
        role, content = message["role"], message["content"]
        if role not in ("user", "assistant"):
            raise ValueError("Only user and assistant messages are stored")
        if not isinstance(content, str) or not content.strip() or len(content) > MAX_MESSAGE or "\x00" in content:
            raise ValueError("Invalid or oversized message")
        return mid, role, content, _timestamp(message.get("occurred_at"))

    def record(self, namespace, conversation_id, messages):
        """Atomic append. Exact retries return existing references; conflicts fail."""
        self._scope(namespace, conversation_id, required=True)
        if not isinstance(messages, list) or not 1 <= len(messages) <= MAX_BATCH:
            raise ValueError(f"Expected 1 to {MAX_BATCH} messages")
        checked = [self._message(m) for m in messages]
        if sum(len(m[2]) for m in checked) > MAX_BATCH_CHARS:
            raise ValueError("Message batch exceeds character limit")
        results = []
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            ordinal = conn.execute("SELECT COALESCE(MAX(ordinal),0) FROM episode_messages WHERE namespace=? AND conversation_id=?", (namespace, conversation_id)).fetchone()[0]
            for mid, role, content, timestamp in checked:
                old = conn.execute("SELECT id, ordinal, role, content, occurred_at FROM episode_messages WHERE namespace=? AND conversation_id=? AND message_id=?", (namespace, conversation_id, mid)).fetchone()
                if old:
                    if old["role"] != role or old["content"] != content or (timestamp is not None and timestamp != old["occurred_at"]):
                        raise ValueError(f"Conflicting message_id: {mid}")
                    results.append({"message_id": mid, "ordinal": old["ordinal"], "status": "existing"})
                    continue
                ordinal += 1
                now = time.time()
                cur = conn.execute("""INSERT INTO episode_messages
                    (namespace,conversation_id,message_id,ordinal,role,content,occurred_at,recorded_at)
                    VALUES (?,?,?,?,?,?,?,?)""",
                    (namespace, conversation_id, mid, ordinal, role, content, now if timestamp is None else timestamp, now))
                conn.executemany("INSERT INTO episode_links VALUES (?,?,?)",
                                 [(cur.lastrowid, i, url) for i, url in enumerate(extract_links(content))])
                results.append({"message_id": mid, "ordinal": ordinal, "status": "stored"})
        return {"namespace": namespace, "conversation_id": conversation_id, "messages": results}

    @staticmethod
    def _reference(row):
        return {"namespace": row["namespace"], "conversation_id": row["conversation_id"],
                "message_id": row["message_id"], "ordinal": row["ordinal"], "role": row["role"],
                "occurred_at": _iso(row["occurred_at"])}

    def _preview(self, row, excerpt=None):
        text = row["content"]
        return {**self._reference(row), "preview": text[:400] if excerpt is None else excerpt[:400],
                "characters": len(text), "full_message_available": True}

    def read(self, namespace, conversation_id, message_id):
        """Return the original unmodified message and its extracted links."""
        self._scope(namespace, conversation_id, required=True)
        _identifier(message_id, "message_id")
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN")
            row = conn.execute("SELECT * FROM episode_messages WHERE namespace=? AND conversation_id=? AND message_id=?",
                               (namespace, conversation_id, message_id)).fetchone()
            if row is None:
                return None
            urls = [r[0] for r in conn.execute("SELECT url FROM episode_links WHERE episode_id=? ORDER BY ordinal", (row["id"],))]
            return {**self._reference(row), "content": row["content"], "links": urls}

    def recent(self, namespace, *, conversation_id=None, limit=10):
        """Newest original messages in a project, not highest-energy facts."""
        self._scope(namespace, conversation_id)
        _limit(limit)
        clause = " AND conversation_id=?" if conversation_id is not None else ""
        args = (namespace, conversation_id, limit) if conversation_id is not None else (namespace, limit)
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT * FROM episode_messages WHERE namespace=?" + clause + " ORDER BY occurred_at DESC,id DESC LIMIT ?", args)
            return [self._preview(row) for row in rows]

    def search(self, namespace, query, *, conversation_id=None, limit=10):
        """Lexical FTS5 retrieval; no LLM, intent routing or memory mutation."""
        self._scope(namespace, conversation_id)
        _limit(limit)
        if not isinstance(query, str) or len(query) > MAX_QUERY:
            raise ValueError("Invalid query")
        words = list(dict.fromkeys(w.casefold() for w in _WORD.findall(query)))
        if not words or len(words) > 32:
            raise ValueError("Query must contain 1 to 32 distinct search terms")
        # Quote all tokens; user text is not executable FTS syntax.
        expression = " OR ".join('"' + w + '"' for w in words)
        clause = " AND m.conversation_id=?" if conversation_id is not None else ""
        args = (expression, namespace, conversation_id, limit) if conversation_id is not None else (expression, namespace, limit)
        with closing(self._connect()) as conn:
            rows = conn.execute("""SELECT m.*,snippet(episode_fts,0,'','','...',32) AS excerpt
                FROM episode_fts JOIN episode_messages m ON m.id=episode_fts.rowid
                WHERE episode_fts MATCH ? AND m.namespace=?""" + clause +
                " ORDER BY bm25(episode_fts),m.occurred_at DESC,m.id DESC LIMIT ?", args)
            return [self._preview(row, row["excerpt"]) for row in rows]

    def window(self, namespace, conversation_id, message_id, *, radius=3):
        """Get the neighboring messages in original append order, as previews."""
        self._scope(namespace, conversation_id, required=True)
        _identifier(message_id, "message_id")
        _limit(radius, 10)
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN")
            target = conn.execute("SELECT ordinal FROM episode_messages WHERE namespace=? AND conversation_id=? AND message_id=?", (namespace, conversation_id, message_id)).fetchone()
            if target is None:
                return []
            rows = conn.execute("SELECT * FROM episode_messages WHERE namespace=? AND conversation_id=? AND ordinal BETWEEN ? AND ? ORDER BY ordinal",
                                (namespace, conversation_id, target[0]-radius, target[0]+radius))
            return [self._preview(row) for row in rows]

    def links(self, namespace, conversation_id, *, limit=20):
        """Exact extracted links with source message references in a conversation."""
        self._scope(namespace, conversation_id, required=True)
        _limit(limit)
        with closing(self._connect()) as conn:
            rows = conn.execute("""SELECT m.*, l.url FROM episode_links l JOIN episode_messages m ON m.id=l.episode_id
                WHERE m.namespace=? AND m.conversation_id=?
                ORDER BY m.ordinal DESC,l.ordinal LIMIT ?""", (namespace, conversation_id, limit))
            return [{**self._reference(row), "url": row["url"]} for row in rows]

    def delete_conversation(self, namespace, conversation_id):
        """Explicit local deletion, including indexes/links; not backup erasure."""
        self._scope(namespace, conversation_id, required=True)
        with closing(self._connect()) as conn, conn:
            return conn.execute("DELETE FROM episode_messages WHERE namespace=? AND conversation_id=?",
                                (namespace, conversation_id)).rowcount
