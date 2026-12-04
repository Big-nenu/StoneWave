"""Temporary, offline tests of original conversation storage and retrieval."""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from episode_store import EpisodeStore, extract_links


def message(mid, content, role="user", date=None):
    return {"message_id": mid, "role": role, "content": content, "occurred_at": date}


class EpisodeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.path = self.root / "episodes.db"
        self.store = EpisodeStore(self.path)

    def test_reopen_and_exact_original(self):
        body = "  Revisa este enlace: https://example.org/model?q=a%20b&lang=es#parte\r\n\r\nNo lo resumimos todavia.  "
        self.store.record("stoneagent", "chat-1", [message("u1", body, date="2026-11-20T03:05:00-06:00")])
        reopened = EpisodeStore(self.path)
        result = reopened.read("stoneagent", "chat-1", "u1")
        self.assertEqual(result["content"], body)
        self.assertEqual(result["occurred_at"], "2026-11-20T09:05:00Z")
        self.assertEqual(result["links"], ["https://example.org/model?q=a%20b&lang=es#parte"])

    def test_idempotent_and_atomic_conflict(self):
        first = message("u1", "Primer dato.")
        self.store.record("default", "chat-1", [first])
        retry = self.store.record("default", "chat-1", [first])
        self.assertEqual(retry["messages"], [{"message_id":"u1","ordinal":1,"status":"existing"}])
        with self.assertRaises(ValueError):
            self.store.record("default", "chat-1", [message("u2","No debe quedar."),message("u1","Cambio")])
        self.assertIsNone(self.store.read("default","chat-1","u2"))
        self.assertEqual(len(self.store.recent("default")),1)

    def test_implicit_link_recovery_from_topic_and_nearby_source(self):
        url = "https://example.org/docs/retrieval?mode=local#intro"
        self.store.record("stonewave","chat-A",[
            message("u1","Quiero investigar recuperacion episodica de conversaciones."),
            message("a1","Hay una biblioteca de indexacion local que podria servir.","assistant"),
            message("u2",url),
            message("a2","La revisamos despues de terminar la memoria.","assistant")])
        self.store.record("stonewave","chat-B",[message("u1","Plan para actualizar el tema visual.")])
        hits = self.store.search("stonewave","recuperacion episodica")
        self.assertEqual(hits[0]["conversation_id"],"chat-A")
        self.assertEqual(hits[0]["message_id"],"u1")
        window = self.store.window("stonewave","chat-A","u1")
        self.assertEqual([r["message_id"] for r in window],["u1","a1","u2","a2"])
        links = self.store.links("stonewave","chat-A")
        self.assertEqual([(r["message_id"],r["url"]) for r in links],[("u2",url)])
        self.assertEqual(self.store.read("stonewave","chat-A","u2")["content"],url)

    def test_project_continuity_ordered_by_occurrence(self):
        self.store.record("stoneagent","new",[
            message("u1","Ya terminamos las herramientas locales.",date="2026-12-02T10:00:00Z"),
            message("a1","Pendiente: integrar memoria.","assistant","2026-12-02T10:05:00Z")])
        self.store.record("stoneagent","old",[
            message("u1","Discutimos el diseno inicial.",date="2026-11-20T10:00:00Z")])
        recent = self.store.recent("stoneagent",limit=2)
        self.assertEqual([r["message_id"] for r in recent],["a1","u1"])
        self.assertEqual(recent[0]["preview"],"Pendiente: integrar memoria.")
        self.assertEqual(self.store.recent("stoneagent",conversation_id="old")[0]["conversation_id"],"old")

    def test_namespace_isolation_and_scoped_ids(self):
        self.store.record("default","chat",[message("1","general exclusivo")])
        self.store.record("project","chat",[message("1","proyecto exclusivo https://example.org/project")])
        self.assertEqual(self.store.read("default","chat","1")["content"],"general exclusivo")
        self.assertEqual(self.store.search("default","proyecto"),[])
        self.assertEqual(self.store.search("project","general"),[])
        self.assertEqual(self.store.links("default","chat"),[])
        self.assertEqual(len(self.store.links("project","chat")),1)
        self.assertEqual(self.store.window("other","chat","1"),[])

    def test_literal_query_syntax_and_accents(self):
        self.store.record("default","chat",[message("1","Informacion de b\u00fasqueda en espa\u00f1ol"),message("2","other unrelated")])
        self.assertEqual(self.store.search("default","busqueda")[0]["message_id"],"1")
        self.assertEqual(self.store.search("default",'busqueda" OR (otra*)')[0]["message_id"],"1")
        with self.assertRaises(ValueError):
            self.store.search("default","***")

    def test_preview_not_silent_replacement_for_original(self):
        text = "A"*500 + "\nFINAL"
        self.store.record("default","chat",[message("1",text)])
        preview = self.store.recent("default")[0]
        self.assertEqual(len(preview["preview"]),400)
        self.assertEqual(preview["characters"],len(text))
        self.assertTrue(preview["full_message_available"])
        self.assertEqual(self.store.read("default","chat","1")["content"],text)

    def test_explicit_deletion_removes_search_and_links_only_in_scope(self):
        self.store.record("default","chat",[message("1","secretfixture https://example.org/private")])
        self.store.record("other","chat",[message("1","secretfixture")])
        self.assertEqual(self.store.delete_conversation("default","chat"),1)
        self.assertEqual(self.store.search("default","secretfixture"),[])
        self.assertEqual(self.store.links("default","chat"),[])
        self.assertIsNone(self.store.read("default","chat","1"))
        self.assertEqual(len(self.store.search("other","secretfixture")),1)
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM episode_links").fetchone()[0],0)

    def test_existing_memory_db_not_modified(self):
        original = self.root/"facts.db"
        with closing(sqlite3.connect(original)) as conn, conn:
            conn.execute("CREATE TABLE facts(id INTEGER PRIMARY KEY,content TEXT)")
            conn.execute("INSERT INTO facts VALUES(1,'do not touch')")
        before = original.read_bytes()
        with self.assertRaises(ValueError):
            EpisodeStore(original)
        self.assertEqual(original.read_bytes(),before)

    def test_validation_before_storage(self):
        for bad in [message("u",""),message("u","x"*100001),message("u","bad","tool"),message("u","bad",date="2026-12-02"),message("u","bad",date=True)]:
            with self.assertRaises(ValueError):
                self.store.record("default","chat",[bad])
        with self.assertRaises(ValueError):
            self.store.record("default",None,[message("u","good")])
        with self.assertRaises(ValueError):
            self.store.recent("default",limit=10000)
        self.assertEqual(self.store.recent("default"),[])

    def test_concurrent_append_no_duplicate_ordinal(self):
        def append(i):
            return EpisodeStore(self.path).record("project","chat",[message(str(i),f"mensaje {i}")])
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(append,range(8)))
        rows = self.store.recent("project",limit=20)
        self.assertEqual(sorted(r["ordinal"] for r in rows),list(range(1,9)))

    def test_url_convenience_parser(self):
        self.assertEqual(extract_links("Mira [docs](https://example.org/a(b)?v=2#x). Otro: https://example.org/x, y <https://example.org/y>."),
                         ["https://example.org/a(b)?v=2#x","https://example.org/x","https://example.org/y"])


if __name__ == "__main__":
    unittest.main()
