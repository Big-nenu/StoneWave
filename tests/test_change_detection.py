import gc,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from unified_memory import UnifiedMemory
from test_unified_memory import Embed
from memory_change_detection import discover
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name)
        self.u=UnifiedMemory(p/"f.db",p/"e.db",embedder=Embed())
    def tearDown(self):
        self.u.close();del self.u;gc.collect();self.tmp.cleanup()
    def record(self,chat,text,ns="p",role="user"):
        self.u.record(ns,chat,[{"message_id":"1","role":role,"content":text}])
    def explicit(self,chat,text,ns="p"):
        self.record(chat,text,ns)
        return self.u.continuity.explicit.save(ns,chat,"1",text,chat)["item"]["id"]
    def test_discovery_and_no_mutation(self):
        i=self.explicit("old","Faro usa SQLite");self.record("new","Faro ya usa PostgreSQL")
        self.u.index("p");before=self.u.continuity.explicit.list("p",history=True)
        r=discover(self.u,"p","new","1")
        self.assertIn(f"explicit:{i}",[x["ref"] for x in r["candidates"]])
        self.assertFalse(r["mutation"]);self.assertEqual(before,self.u.continuity.explicit.list("p",history=True))
    def test_retired_and_namespace(self):
        i=self.explicit("old","Faro SQLite");self.u.continuity.explicit.retire("p",i)
        self.explicit("other","Faro SECRET",ns="other");self.record("new","Faro SQLite")
        self.u.index("p");self.u.index("other")
        r=discover(self.u,"p","new","1");self.assertNotIn(f"explicit:{i}",[x["ref"] for x in r["candidates"]]);self.assertNotIn("SECRET",str(r))
    def test_self_and_fact(self):
        i=self.explicit("new","Faro usa Rust")
        self.u.engine.inject("Faro usa Python",namespace="p");self.u.index("p")
        r=discover(self.u,"p","new","1");self.assertNotIn(f"explicit:{i}",[x["ref"] for x in r["candidates"]])
        self.assertTrue(any(x["ref"].startswith("library:") for x in r["candidates"]))
    def test_role_limit(self):
        self.record("a","Faro",role="assistant")
        with self.assertRaises(ValueError):discover(self.u,"p","a","1")
        self.record("long","Faro "*250)
        self.assertEqual(discover(self.u,"p","long","1")["status"],"review")
    def test_lexical(self):
        i=self.explicit("old","Faro usa Rust");self.record("new","Faro usa Rust")
        r=discover(self.u,"p","new","1",semantic=False)
        self.assertEqual(r["embedding_calls"],0);self.assertTrue(next(x for x in r["candidates"] if x["ref"]==f"explicit:{i}")["exact_repeat"])
    def test_triage_without_model(self):
        from change_triage import triage
        self.explicit("old","Faro usa SQLite");self.record("new","Faro ya usa PostgreSQL")
        r=triage(self.u,"p","new","1",semantic=False)
        self.assertEqual(r["status"],"unassessed");self.assertFalse(r["assessments"])
    def test_triage_advisory_no_write(self):
        from change_triage import triage
        i=self.explicit("old","Faro usa SQLite");self.record("new","Faro ya usa PostgreSQL")
        r=triage(self.u,"p","new","1",semantic=False,evaluator=lambda old,new:"replace")
        self.assertEqual(r["assessments"][0]["action"],"replace");self.assertFalse(r["mutation"])
        self.assertTrue(self.u.continuity.explicit.read("p",i)["active"])
    def test_triage_invalid_model(self):
        from change_triage import triage
        self.explicit("old","Faro usa SQLite");self.record("new","Faro ya usa PostgreSQL")
        r=triage(self.u,"p","new","1",semantic=False,evaluator=lambda *a:"invented")
        self.assertEqual(r["status"],"partial");self.assertEqual(r["assessments"][0]["action"],"review")
    def test_triage_stale_candidate(self):
        from change_triage import triage
        self.explicit("old","Faro usa SQLite");self.record("new","Faro ya usa PostgreSQL")
        def fail(*a):raise ConnectionError("offline")
        r=triage(self.u,"p","new","1",semantic=False,evaluator=fail)
        self.assertEqual(r["assessments"][0]["action"],"review");self.assertIsNotNone(r["assessments"][0]["error"])
if __name__=="__main__":unittest.main(verbosity=2)
