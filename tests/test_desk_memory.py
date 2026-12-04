import gc,sys,tempfile,time,unittest
from pathlib import Path
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from unified_memory import UnifiedMemory
from test_unified_memory import Embed
from desk_memory import DAY,energy
from source_forget import forget_source,preview
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.u=UnifiedMemory(self.root/"f.db",self.root/"e.db",embedder=Embed(),source_index=True,desk_priority=True)
        self.d=self.u.desk_priority
        self.now=time.time()+10
    def tearDown(self):
        self.u.close();del self.u;gc.collect();self.tmp.cleanup()
    def entry(self,chat,text,ns="p",replace=None):
        self.u.record(ns,chat,[{"message_id":"1","role":"user","content":text}])
        return self.u.continuity.explicit.save(ns,chat,"1",text,chat,replaces_id=replace)["item"]["id"]
    def snapshot(self):
        with closing(self.u.store._connect()) as c:
            return [tuple(r) for r in c.execute("SELECT * FROM desk_priority_v1")],[tuple(r) for r in c.execute("SELECT * FROM desk_usage_v1")]
    def test_lazy_decay_and_idempotent_use(self):
        i=self.entry("a","Faro usa Python")
        self.assertAlmostEqual(energy(.5,0,14*DAY),.25)
        a=self.d.confirm_use("p",i,"turn1",now=self.now)
        self.assertAlmostEqual(a["energy"],.6,places=4)
        self.assertEqual(self.d.confirm_use("p",i,"turn1",now=self.now)["status"],"existing")
        self.assertAlmostEqual(self.d.select("p",now=self.now+14*DAY)["items"][0]["energy"],.3,places=4)
        before=self.snapshot()
        self.d.select("p",now=self.now+60*DAY);self.assertEqual(before,self.snapshot())
    def test_retry_after_later_usage(self):
        i=self.entry("a","Faro usa Python")
        self.d.confirm_use("p",i,"first",now=self.now)
        self.d.confirm_use("p",i,"second",now=self.now+DAY)
        before=self.snapshot()
        self.assertEqual(self.d.confirm_use("p",i,"first",now=self.now)["status"],"existing")
        self.assertEqual(before,self.snapshot())
        with self.assertRaises(ValueError):self.d.confirm_use("p",i,"third",now=self.now)
    def test_pin_and_budget(self):
        i=self.entry("a","Faro usa Python");j=self.entry("b","x"*4000);k=self.entry("c","Vela usa Rust")
        self.d.pin("p",i,True,now=self.now);self.d.pin("p",j,True,now=self.now)
        r=self.d.select("p",char_budget=400,now=self.now)
        self.assertEqual(r["items"][0]["ref"],f"explicit:{i}")
        self.assertNotIn(f"explicit:{j}",[x["ref"] for x in r["items"]]);self.assertGreaterEqual(r["oversize_skipped"],1)
        self.assertLessEqual(r["item_chars"],400)
    def test_retired_and_forgotten(self):
        i=self.entry("a","Faro usa SQLite");self.d.pin("p",i,True,now=self.now)
        j=self.entry("b","Faro usa PostgreSQL",replace=i)
        self.assertEqual([x["ref"] for x in self.d.select("p",now=self.now)["items"]],[f"explicit:{j}"])
        with self.assertRaises(ValueError):self.d.confirm_use("p",i,"turn",now=self.now)
        self.d.confirm_use("p",j,"turn",now=self.now)
        self.assertEqual(preview(self.u.store,"p","b","1")["affected"]["desk_usage_v1"],1)
        forget_source(self.u.store,"p","b","1",lambda x:True)
        self.assertEqual(self.d.select("p",now=self.now)["items"],[])
        self.assertEqual(self.snapshot()[1],[])
    def test_scope_and_legacy(self):
        i=self.entry("a","Faro usa Python");j=self.entry("b","SECRET",ns="other")
        self.u.engine.inject("Identidad anterior",namespace="p",pinned=True)
        self.assertNotIn("SECRET",str(self.d.select("p",now=self.now)))
        self.assertTrue(any(x["ref"].startswith("library:") for x in self.d.select("p",now=self.now)["items"]))
        with self.assertRaises(ValueError):self.d.pin("p",j,True,now=self.now)
    def test_retrieval_independent(self):
        i=self.entry("a","Faro usa Python");j=self.entry("b","Vela usa Rust")
        self.u.index("p")
        a=self.u.retrieve_semantic("p","Faro Python")
        before=self.snapshot()
        self.u.retrieve_semantic("p","Faro Python");self.assertEqual(before,self.snapshot())
        self.d.confirm_use("p",j,"turn",now=self.now);self.d.pin("p",j,True,now=self.now)
        b=self.u.retrieve_semantic("p","Faro Python")
        self.assertEqual(a["explicit_semantic_refs"],b["explicit_semantic_refs"])
        self.assertEqual(a["evidence"],b["evidence"])
        self.assertIn(f"explicit:{i}",self.u.retrieve_semantic("p","Faro Python")["explicit_refs"])
    def test_persistence_and_no_resurrection(self):
        i=self.entry("a","Faro usa Python");self.d.pin("p",i,True,now=self.now)
        self.u.close();self.u=UnifiedMemory(self.root/"f.db",self.root/"e.db",embedder=Embed(),desk_priority=True);self.d=self.u.desk_priority
        self.assertTrue(self.d.select("p",now=self.now)["items"][0]["pinned"])
        self.u.continuity.explicit.retire("p",i);self.assertEqual(self.d.select("p",now=self.now)["items"],[])
    def test_policies_and_invalid_inputs(self):
        i=self.entry("a","Faro usa Python")
        for p in ("energy","recent","frequency","hybrid"):self.assertEqual(len(self.d.select("p",policy=p)["items"]),1)
        with self.assertRaises(ValueError):self.d.select("p",char_budget=0)
        with self.assertRaises(ValueError):self.d.select("p",policy="unknown")
        with self.assertRaises(ValueError):self.d.confirm_use("p",i,"evt",now=float("nan"))
if __name__=="__main__":unittest.main(verbosity=2)
