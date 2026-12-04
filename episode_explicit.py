"""Explicit, verbatim user memory, separate from derived memory and model writes."""
import time
from contextlib import closing
from episode_store import _identifier,_limit,extract_links

MAX_QUOTE=8000

class ExplicitMemory:
    """Caller must authorize the action and select an exact user-message excerpt.

    Storage proves provenance, not user intent: authentication and authorization
    belong to the calling application. No model or automatic supersession.
    """
    def __init__(self,store):
        self.store=store
        with closing(store._connect()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            c.execute("""CREATE TABLE IF NOT EXISTS episode_explicit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                namespace TEXT NOT NULL,
                source_id INTEGER NOT NULL REFERENCES episode_messages(id) ON DELETE CASCADE,
                request_id TEXT NOT NULL,
                quote TEXT NOT NULL,
                replaces_id INTEGER,
                recorded_at REAL NOT NULL,
                UNIQUE(namespace,request_id)
            )""")
            c.execute("""CREATE INDEX IF NOT EXISTS episode_explicit_scope
                         ON episode_explicit(namespace,id)""")
            c.execute("""CREATE INDEX IF NOT EXISTS episode_explicit_replaces
                         ON episode_explicit(namespace,replaces_id)""")
            # A deleted successor must never silently reactivate an obsolete entry.
            # Preserve the retirement marker but not the deleted source or its content.
            c.execute("""CREATE TABLE IF NOT EXISTS episode_explicit_retired (
                entry_id INTEGER PRIMARY KEY REFERENCES episode_explicit(id) ON DELETE CASCADE,
                namespace TEXT NOT NULL
            )""")

    @staticmethod
    def _row(c,namespace,id):
        return c.execute("""SELECT e.*,m.conversation_id,m.message_id,m.ordinal,m.role,m.occurred_at,
            EXISTS(SELECT 1 FROM episode_explicit_retired r WHERE r.entry_id=e.id) AS retired
            FROM episode_explicit e JOIN episode_messages m ON m.id=e.source_id
            WHERE e.namespace=? AND m.namespace=e.namespace AND e.id=?""",(namespace,id)).fetchone()

    def _item(self,row):
        return {"id":row["id"],"text":row["quote"],"source":self.store._reference(row),
                "links":extract_links(row["quote"]),"replaces_id":row["replaces_id"],
                "active":not bool(row["retired"]),"explicit":True,"derived":False,
                "verification":"literal_user_excerpt"}

    def save(self,namespace,conversation_id,message_id,quote,request_id,*,replaces_id=None):
        self.store._scope(namespace,conversation_id,required=True)
        _identifier(message_id,"message_id")
        _identifier(request_id,"request_id")
        if not isinstance(quote,str) or not quote.strip() or len(quote)>MAX_QUOTE or "\x00" in quote:
            raise ValueError("Invalid explicit excerpt")
        if replaces_id is not None and (type(replaces_id) is not int or replaces_id<=0):
            raise ValueError("Invalid replacement ID")
        with closing(self.store._connect()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            m=c.execute("""SELECT * FROM episode_messages
                WHERE namespace=? AND conversation_id=? AND message_id=?""",
                (namespace,conversation_id,message_id)).fetchone()
            if m is None or m["role"]!="user" or quote not in m["content"]:
                raise ValueError("Exact excerpt of a user message in this namespace required")
            old=c.execute("SELECT * FROM episode_explicit WHERE namespace=? AND request_id=?",
                          (namespace,request_id)).fetchone()
            if old:
                if (old["source_id"],old["quote"],old["replaces_id"])!=(m["id"],quote,replaces_id):
                    raise ValueError("Conflicting explicit request_id")
                return {"status":"existing","item":self._item(self._row(c,namespace,old["id"]))}
            if replaces_id is not None:
                target=self._row(c,namespace,replaces_id)
                if target is None or target["retired"]:
                    raise ValueError("Replacement target must be active in the same namespace")
                if m["occurred_at"]<target["occurred_at"]:
                    raise ValueError("Replacement source precedes target")
            cur=c.execute("""INSERT INTO episode_explicit
                (namespace,source_id,request_id,quote,replaces_id,recorded_at)
                VALUES(?,?,?,?,?,?)""",(namespace,m["id"],request_id,quote,replaces_id,time.time()))
            if replaces_id is not None:
                c.execute("INSERT INTO episode_explicit_retired VALUES (?,?)",(replaces_id,namespace))
            return {"status":"stored","item":self._item(self._row(c,namespace,cur.lastrowid))}

    def list(self,namespace,*,history=False,after_id=0,limit=20):
        self.store._scope(namespace)
        _limit(limit)
        if type(history) is not bool or type(after_id) is not int or after_id<0:
            raise ValueError("Invalid pagination")
        clause="" if history else " AND NOT EXISTS(SELECT 1 FROM episode_explicit_retired r WHERE r.entry_id=e.id)"
        with closing(self.store._connect()) as c,c:
            c.execute("BEGIN")
            ids=c.execute("SELECT e.id FROM episode_explicit e WHERE e.namespace=? AND e.id>?"+clause+" ORDER BY e.id LIMIT ?",(namespace,after_id,limit+1)).fetchall()
            items=[self._item(self._row(c,namespace,r[0])) for r in ids[:limit]]
            return {"namespace":namespace,"items":items,"next_after_id":items[-1]["id"] if len(ids)>limit else None}

    def read(self,namespace,id):
        self.store._scope(namespace)
        if type(id) is not int or id<=0:raise ValueError("Invalid explicit ID")
        with closing(self.store._connect()) as c:
            row=self._row(c,namespace,id)
            return self._item(row) if row else None

    def retire(self,namespace,id):
        """Explicit withdrawal, preserves history until source conversation deletion."""
        self.store._scope(namespace)
        if type(id) is not int or id<=0:raise ValueError("Invalid explicit ID")
        with closing(self.store._connect()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            row=self._row(c,namespace,id)
            if row is None:raise ValueError("Unknown explicit entry")
            c.execute("INSERT OR IGNORE INTO episode_explicit_retired VALUES (?,?)",(id,namespace))
            return {"status":"retired","item":self._item(self._row(c,namespace,id))}
