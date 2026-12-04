import gc,sys,tempfile,unittest,sqlite3
from pathlib import Path
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from episode_store import EpisodeStore
from episode_explicit import ExplicitMemory
from memory_change_batch import prepare_batch,apply_batch

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.s=EpisodeStore(Path(self.tmp.name)/"e.db");self.m=ExplicitMemory(self.s)
        self.s.record("p","old",[{"message_id":"1","role":"user","content":"Faro usa SQLite. Faro usa Python.","occurred_at":100},
            {"message_id":"2","role":"user","content":"Migracion de Faro pendiente.","occurred_at":200}])
        self.a=self.m.save("p","old","1","Faro usa SQLite. Faro usa Python.","a")["item"]["id"]
        self.b=self.m.save("p","old","2","Migracion de Faro pendiente.","b")["item"]["id"]
        self.s.record("p","new",[{"message_id":"3","role":"user","content":"Faro usa PostgreSQL. Migracion de Faro terminada.","occurred_at":300}])
    def tearDown(self):gc.collect();self.tmp.cleanup()
    def proposals(self):
        return [{"action":"replace","target":self.a,"quote":"Faro usa PostgreSQL.","carry":["Faro usa Python."]},
                {"action":"replace","target":self.b,"quote":"Migracion de Faro terminada.","carry":[]}]
    def plan(self,props=None):
        return prepare_batch(self.m,"p","new","3",props if props is not None else self.proposals())
    def test_atomic_batch_and_retry(self):
        p=self.plan();r=apply_batch(self.m,p,"req",lambda x:True)
        self.assertEqual(r["status"],"stored");self.assertEqual(len(r["ids"]),3)
        self.assertEqual([x["text"] for x in self.m.list("p")["items"]],["Faro usa Python.","Faro usa PostgreSQL.","Migracion de Faro terminada."])
        self.assertFalse(self.m.read("p",self.a)["active"]);self.assertFalse(self.m.read("p",self.b)["active"])
        self.assertEqual(apply_batch(self.m,p,"req",lambda x:self.fail("retry"))["status"],"existing")
        self.m.retire("p",r["ids"][1]);self.assertEqual(apply_batch(self.m,p,"req",lambda x:True)["status"],"previously_applied")
    def test_denial_and_review(self):
        before=self.m.list("p",history=True)
        self.assertEqual(apply_batch(self.m,self.plan(),"deny",lambda x:False)["status"],"denied")
        p=self.proposals();p.append({"action":"review","target":None,"quote":"","carry":[]})
        self.assertEqual(apply_batch(self.m,self.plan(p),"review",lambda x:self.fail("confirm"))["status"],"review")
        self.assertEqual(before,self.m.list("p",history=True))
    def test_stale_one_target_blocks_everything(self):
        p=self.plan()
        def confirm(x):self.m.retire("p",self.b);return True
        with self.assertRaises(ValueError):apply_batch(self.m,p,"stale",confirm)
        self.assertTrue(self.m.read("p",self.a)["active"])
        self.assertEqual(len(self.m.list("p",history=True)["items"]),2)
    def test_transaction_rollback(self):
        p=self.plan()
        # Fail on the last inserted record, after the first correction has run.
        with closing(self.s._connect()) as c,c:
            c.execute("""CREATE TRIGGER fail_fixture BEFORE INSERT ON episode_explicit
              WHEN NEW.quote='Migracion de Faro terminada.' BEGIN SELECT RAISE(ABORT,'fixture'); END""")
        before=self.m.list("p",history=True)
        with self.assertRaises(sqlite3.IntegrityError):apply_batch(self.m,p,"fail",lambda x:True)
        self.assertEqual(before,self.m.list("p",history=True))
        with closing(self.s._connect()) as c,c:c.execute("DROP TRIGGER fail_fixture")
        self.assertEqual(apply_batch(self.m,p,"fail",lambda x:True)["status"],"stored")
    def test_duplicate_targets_or_quotes(self):
        p=self.proposals()
        with self.assertRaises(ValueError):self.plan([p[0],p[0]])
        p[1]["quote"]=p[0]["quote"]
        with self.assertRaises(ValueError):self.plan(p)
    def test_callback_cannot_mutate(self):
        p=self.plan()
        def confirm(x):x["plans"][0]["quote"]="FAKE";p["plans"][0]["quote"]="FAKE";return True
        r=apply_batch(self.m,p,"safe",confirm)
        self.assertEqual(self.m.read("p",r["ids"][1])["text"],"Faro usa PostgreSQL.")
    def test_source_removed_no_resurrection(self):
        r=apply_batch(self.m,self.plan(),"req",lambda x:True)
        self.s.delete_conversation("p","new")
        self.assertFalse(self.m.read("p",self.a)["active"]);self.assertFalse(self.m.read("p",self.b)["active"])
        self.assertEqual([x["text"] for x in self.m.list("p")["items"]],["Faro usa Python."])
    def test_conflict_request(self):
        p=self.plan();r=apply_batch(self.m,p,"req",lambda x:True)
        p["plans"][0]["quote"]="Faro"
        with self.assertRaises(ValueError):apply_batch(self.m,p,"req",lambda x:True)
if __name__=="__main__":unittest.main(verbosity=2)
