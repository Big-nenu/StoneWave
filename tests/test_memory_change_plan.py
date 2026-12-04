import gc,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from episode_store import EpisodeStore
from episode_explicit import ExplicitMemory
from memory_change_plan import prepare,apply
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.s=EpisodeStore(Path(self.tmp.name)/"episodes.db");self.m=ExplicitMemory(self.s)
        self.s.record("p","old",[{"message_id":"1","role":"user","content":"Proyecto Faro usa SQLite. Faro esta programado en Python.","occurred_at":100}])
        self.old=self.m.save("p","old","1","Proyecto Faro usa SQLite. Faro esta programado en Python.","old")["item"]["id"]
        self.s.record("p","new",[{"message_id":"2","role":"user","content":"Faro ya usa PostgreSQL.","occurred_at":200}])
    def tearDown(self):gc.collect();self.tmp.cleanup()
    def plan(self,**kwargs):
        return prepare(self.m,"p","new","2",{"action":"replace","target":self.old,"quote":"Faro ya usa PostgreSQL.","carry":["Faro esta programado en Python."],**kwargs})
    def test_atomic_carry_and_history(self):
        p=self.plan();r=apply(self.m,p,"one",lambda x:True)
        self.assertEqual(r["status"],"stored");self.assertEqual(len(r["ids"]),2)
        active=self.m.list("p")["items"]
        self.assertEqual([x["text"] for x in active],["Faro esta programado en Python.","Faro ya usa PostgreSQL."])
        self.assertEqual(active[0]["source"]["conversation_id"],"old")
        self.assertFalse(self.m.read("p",self.old)["active"])
        self.assertEqual(apply(self.m,p,"one",lambda x:self.fail("retry confirmed again"))["status"],"existing")
    def test_denied(self):
        p=self.plan();self.assertEqual(apply(self.m,p,"deny",lambda x:False)["status"],"denied")
        self.assertEqual(len(self.m.list("p")["items"]),1)
    def test_stale(self):
        p=self.plan()
        def confirm(x):self.m.retire("p",self.old);return True
        with self.assertRaises(ValueError):apply(self.m,p,"stale",confirm)
        self.assertEqual(len(self.m.list("p",history=True)["items"]),1)
    def test_bad_quotes(self):
        for kw in ({"carry":["Ruby"]},{"quote":"Faro usa MariaDB."},{"target":999},{"carry":["Proyecto Faro usa SQLite. Faro esta programado en Python."]},{"carry":["Proyecto Faro usa SQLite.","Faro esta programado en Python."]}):
            with self.assertRaises(ValueError):self.plan(**kw)
    def test_scope_assistant_old_message(self):
        self.s.record("other","new",[{"message_id":"2","role":"user","content":"Faro ya usa PostgreSQL."}])
        with self.assertRaises(ValueError):prepare(self.m,"other","new","2",{"action":"replace","target":self.old,"quote":"Faro ya usa PostgreSQL.","carry":[]})
        self.s.record("p","assistant",[{"message_id":"3","role":"assistant","content":"Faro usa Oracle.","occurred_at":300}])
        with self.assertRaises(ValueError):prepare(self.m,"p","assistant","3",{"action":"add","target":None,"quote":"Faro usa Oracle.","carry":[]})
        self.s.record("p","late",[{"message_id":"4","role":"user","content":"Faro usa Oracle.","occurred_at":90}])
        with self.assertRaises(ValueError):prepare(self.m,"p","late","4",{"action":"replace","target":self.old,"quote":"Faro usa Oracle.","carry":[]})
    def test_review_and_add(self):
        for action in ("review","ignore"):
            p=self.plan(action=action,target=None,quote="",carry=[])
            self.assertEqual(apply(self.m,p,action,lambda x:self.fail("nonwrite confirmed"))["status"],action)
        p=self.plan(action="add",target=None,carry=[])
        self.assertEqual(apply(self.m,p,"add",lambda x:True)["status"],"stored")
        self.assertEqual(len(self.m.list("p")["items"]),2)
    def test_conflicting_request(self):
        p=self.plan(action="add",target=None,carry=[])
        apply(self.m,p,"same",lambda x:True)
        p=self.plan()
        with self.assertRaises(ValueError):apply(self.m,p,"same",lambda x:True)
    def test_source_delete(self):
        p=self.plan();r=apply(self.m,p,"one",lambda x:True)
        self.s.delete_conversation("p","old")
        self.assertIsNone(self.m.read("p",r["ids"][0]))
        self.assertTrue(self.m.read("p",r["ids"][1])["active"])
        self.s.delete_conversation("p","new")
        self.assertEqual(self.m.list("p",history=True)["items"],[])
if __name__=="__main__":unittest.main(verbosity=2)
