import tempfile,unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from episode_store import EpisodeStore
from episode_explicit import ExplicitMemory
from episode_memory import EpisodeMemory

class Fake:
    model="fixture"
    def generate(self,*a,**kw):return '{"changes":[]}'

class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.path=Path(t.name)/"test.db"
        self.store=EpisodeStore(self.path)
        self.mem=ExplicitMemory(self.store)
    def put(self,text,mid="1",chat="a",ns="p",role="user",date=None):
        m=dict(message_id=mid,role=role,content=text)
        if date:m["occurred_at"]=date
        self.store.record(ns,chat,[m])
    def first(self):
        self.put("Recuerda usar SQLite.")
        return self.mem.save("p","a","1","usar SQLite","r1")["item"]
    def test_verbatim_link_and_reopen(self):
        self.put("Guarda https://example.org/manual?v=2")
        result=self.mem.save("p","a","1","https://example.org/manual?v=2","r1")
        item=ExplicitMemory(EpisodeStore(self.path)).read("p",result["item"]["id"])
        self.assertEqual(item["text"],"https://example.org/manual?v=2")
        self.assertEqual(item["links"],[item["text"]])
        self.assertEqual(item["source"]["message_id"],"1")
        self.assertFalse(item["derived"])
    def test_retry(self):
        item=self.first()
        self.assertEqual(self.mem.save("p","a","1","usar SQLite","r1")["status"],"existing")
        self.assertEqual(len(self.mem.list("p")["items"]),1)
        with self.assertRaises(ValueError):self.mem.save("p","a","1","SQLite","r1")
    def test_wrong_source(self):
        self.put("Recuerda Python",role="assistant")
        with self.assertRaises(ValueError):self.mem.save("p","a","1","Python","r")
        self.put("Recuerda SQLite",mid="2")
        with self.assertRaises(ValueError):self.mem.save("p","a","2","PostgreSQL","r")
        with self.assertRaises(ValueError):self.mem.save("other","a","2","SQLite","r")
    def test_replace_history(self):
        old=self.first()
        self.put("Usar PostgreSQL",mid="2",chat="b")
        new=self.mem.save("p","b","2","Usar PostgreSQL","r2",replaces_id=old["id"])["item"]
        self.assertEqual(self.mem.list("p")["items"],[new])
        self.assertFalse(self.mem.read("p",old["id"])["active"])
        self.assertEqual(len(self.mem.list("p",history=True)["items"]),2)
        with self.assertRaises(ValueError):self.mem.save("p","b","2","PostgreSQL","r3",replaces_id=old["id"])
    def test_deleted_successor_not_reactivate(self):
        old=self.first()
        self.put("Usar PostgreSQL",mid="2",chat="b")
        self.mem.save("p","b","2","Usar PostgreSQL","r2",replaces_id=old["id"])
        self.store.delete_conversation("p","b")
        self.assertEqual(self.mem.list("p")["items"],[])
        self.assertFalse(self.mem.read("p",old["id"])["active"])
        self.assertEqual(len(self.mem.list("p",history=True)["items"]),1)
    def test_delete_source(self):
        old=self.first()
        self.store.delete_conversation("p","a")
        self.assertIsNone(self.mem.read("p",old["id"]))
        self.assertEqual(self.mem.list("p",history=True)["items"],[])
    def test_namespace(self):
        old=self.first();self.put("Usar nube",ns="other")
        with self.assertRaises(ValueError):self.mem.save("other","a","1","Usar nube","r",replaces_id=old["id"])
        self.assertIsNone(self.mem.read("other",old["id"]))
        with self.assertRaises(ValueError):self.mem.retire("other",old["id"])
    def test_retire(self):
        old=self.first()
        self.mem.retire("p",old["id"]);self.mem.retire("p",old["id"])
        self.assertEqual(self.mem.list("p")["items"],[])
        self.assertFalse(self.mem.read("p",old["id"])["active"])
    def test_late_evidence(self):
        self.put("SQLite",date="2026-12-01T10:00:00Z")
        old=self.mem.save("p","a","1","SQLite","r1")["item"]
        self.put("PostgreSQL",mid="2",date="2026-11-01T10:00:00Z")
        with self.assertRaises(ValueError):self.mem.save("p","a","2","PostgreSQL","r2",replaces_id=old["id"])
        self.assertTrue(self.mem.read("p",old["id"])["active"])
    def test_pagination(self):
        self.first()
        self.put("Python",mid="2")
        self.mem.save("p","a","2","Python","r2")
        page=self.mem.list("p",limit=1)
        self.assertEqual(len(page["items"]),1)
        self.assertEqual(self.mem.list("p",after_id=page["next_after_id"])["items"][0]["text"],"Python")
    def test_derived_isolation(self):
        old=self.first()
        derived=EpisodeMemory(self.store,Fake())
        self.assertEqual(derived.advance("p")["status"],"ok")
        self.assertEqual(self.mem.list("p")["items"],[old])
        self.assertEqual(derived.get("p")["items"],[])
if __name__=="__main__":unittest.main()
