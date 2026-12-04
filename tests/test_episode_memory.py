import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from episode_store import EpisodeStore
from episode_memory import EpisodeMemory


def change(source,quote,kind="decision",text=None,replace=0):
    return {"replace":f"entry-{replace}" if replace else "new","kind":kind,"text":text or quote,
            "evidence":[{"source":source,"quote":quote}]}


class Fake:
    model="fixture"
    def __init__(self):
        self.changes=[]
    def generate(self,prompt,timeout,format_schema=None):
        self.prompt=prompt
        return json.dumps({"changes":self.changes})


class MemoryTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"episodes.db"
        self.store=EpisodeStore(self.path)
        self.model=Fake()
        self.mem=EpisodeMemory(self.store,self.model)

    def put(self,mid,text,*,ns="project",chat="chat",role="user",date=None):
        m={"message_id":str(mid),"role":role,"content":text}
        if date is not None:
            m["occurred_at"]=date
        self.store.record(ns,chat,[m])
        with self.store._connect() as conn:
            result=conn.execute("SELECT id FROM episode_messages WHERE namespace=? AND conversation_id=? AND message_id=?",
                                (ns,chat,str(mid))).fetchone()[0]
        conn.close()
        return result

    def initial(self,ns="project"):
        msg=self.put(1,"Conservar SQLite.",ns=ns)
        self.model.changes=[change(msg,"Conservar SQLite.")]
        self.assertEqual(self.mem.advance(ns)["status"],"ok")
        return self.mem.get(ns)["items"][0]["id"]

    def test_old_decision_survives_many_batches_and_reopen(self):
        first=self.initial()
        for i in range(2,46):
            self.put(i,"Conversacion casual sin decision.")
        self.model.changes=[]
        while self.mem.advance("project")["status"]=="ok":
            pass
        result=EpisodeMemory(EpisodeStore(self.path),self.model).get("project")
        self.assertEqual(result["pending_messages"],0)
        self.assertEqual(len(result["items"]),1)
        self.assertEqual(result["items"][0]["id"],first)
        self.assertEqual(result["items"][0]["text"],"Conservar SQLite.")
        self.assertIn("Conservar SQLite.",self.model.prompt)

    def test_explicit_update_preserves_history(self):
        old=self.initial()
        mid=self.put(2,"Cambiamos a PostgreSQL.")
        self.model.changes=[change(mid,"Cambiamos a PostgreSQL.",replace=old)]
        self.assertEqual(self.mem.advance("project")["replaced"],1)
        active=self.mem.get("project")["items"]
        self.assertEqual([i["text"] for i in active],["Cambiamos a PostgreSQL."])
        history=self.mem.get("project",history=True)["items"]
        self.assertEqual(history[0]["replaced_by"],active[0]["id"])
        ref=history[0]["evidence"][0]
        self.assertEqual(self.store.read(ref["namespace"],ref["conversation_id"],ref["message_id"])["content"],"Conservar SQLite.")

    def test_invalid_batch_atomic_and_retriable(self):
        old=self.initial()
        mid=self.put(2,"Cambiamos a PostgreSQL.")
        self.model.changes=[change(mid,"Cambiamos a PostgreSQL.",replace=old),
                            change(mid,"Inventado")]
        self.assertEqual(self.mem.advance("project")["status"],"error")
        self.assertEqual(self.mem.get("project")["pending_messages"],1)
        self.assertEqual(self.mem.get("project")["items"][0]["id"],old)
        self.model.changes.pop()
        self.assertEqual(self.mem.advance("project")["status"],"ok")

    def test_assistant_cannot_replace_user_decision(self):
        old=self.initial()
        mid=self.put(2,"Sugiero PostgreSQL.",role="assistant")
        self.model.changes=[change(mid,"Sugiero PostgreSQL.",replace=old)]
        self.assertEqual(self.mem.advance("project")["status"],"error")
        self.assertEqual(self.mem.get("project")["items"][0]["id"],old)
        self.model.changes=[change(mid,"Sugiero PostgreSQL.")]
        self.assertEqual(self.mem.advance("project")["status"],"error")

    def test_late_old_evidence_cannot_replace(self):
        mid=self.put(1,"Conservar SQLite.",date="2026-12-01T10:00:00Z")
        self.model.changes=[change(mid,"Conservar SQLite.")]
        self.mem.advance("project")
        old=self.mem.get("project")["items"][0]["id"]
        mid=self.put(2,"Usar PostgreSQL.",date="2026-11-10T10:00:00Z")
        self.model.changes=[change(mid,"Usar PostgreSQL.",replace=old)]
        self.assertEqual(self.mem.advance("project")["status"],"error")

    def test_namespace_and_delete_rebuild(self):
        old=self.initial("project")
        other=self.initial("other")
        mid=self.put(2,"Otra decision.",ns="project")
        self.model.changes=[change(mid,"Otra decision.",replace=other)]
        self.assertEqual(self.mem.advance("project")["status"],"error")
        self.store.delete_conversation("project","chat")
        self.assertEqual(self.mem.get("project")["items"],[])
        self.assertEqual(self.mem.get("other")["items"][0]["id"],other)
        self.assertNotEqual(old,other)

    def test_concurrent_change_not_committed(self):
        self.put(1,"Primer mensaje.")
        def generate(prompt,timeout,format_schema=None):
            self.put(2,"Segundo mensaje.")
            return '{"changes":[]}'
        self.model.generate=generate
        self.assertEqual(self.mem.advance("project")["status"],"changed")
        self.assertEqual(self.mem.get("project")["pending_messages"],2)

    def test_no_silent_skip_on_long_source(self):
        self.put(1,"X"*8001)
        self.assertEqual(self.mem.advance("project")["status"],"blocked")
        self.assertEqual(self.mem.get("project")["pending_messages"],1)

    def test_duplicate_addition_and_pagination(self):
        self.initial()
        mid=self.put(2,"Conservar SQLite.")
        self.model.changes=[change(mid,"Conservar SQLite.")]
        self.assertEqual(self.mem.advance("project")["added"],0)
        mid=self.put(3,"Importar JSON.")
        self.model.changes=[change(mid,"Importar JSON.",kind="pending")]
        self.mem.advance("project")
        page=self.mem.get("project",limit=1)
        self.assertIsNotNone(page["next_after_id"])
        self.assertEqual(self.mem.get("project",after_id=page["next_after_id"])["items"][0]["text"],"Importar JSON.")


if __name__=="__main__":
    unittest.main()
