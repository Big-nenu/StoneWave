import gc,sys,tempfile,unittest
from pathlib import Path
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from unified_memory import UnifiedMemory
from test_unified_memory import Embed
from source_forget import preview,forget_source

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name)
        self.u=UnifiedMemory(p/"f.db",p/"e.db",embedder=Embed())
        self.s=self.u.store;self.m=self.u.continuity.explicit
        self.u.record("p","chat",[{"message_id":"a","role":"user","content":"Codigo privado INV-5372 https://example.net/privado"},{"message_id":"b","role":"user","content":"Faro utiliza Python."}])
        self.a=self.m.save("p","chat","a","Codigo privado INV-5372","a")["item"]["id"]
        self.b=self.m.save("p","chat","b","Faro utiliza Python.","b")["item"]["id"]
        self.u.record("other","chat",[{"message_id":"a","role":"user","content":"INV-5372 otra fuente"}])
        self.u.index("p");self.u.index("other")
    def tearDown(self):self.u.close();del self.u;gc.collect();self.tmp.cleanup()
    def test_targeted_delete(self):
        p=preview(self.s,"p","chat","a");self.assertEqual(p["affected"]["episode_explicit"],1);self.assertEqual(p["affected"]["episode_vectors"],1)
        r=forget_source(self.s,"p","chat","a",lambda x:True);self.assertEqual(r["status"],"deleted")
        self.assertIsNone(self.s.read("p","chat","a"));self.assertIsNone(self.m.read("p",self.a))
        self.assertIsNotNone(self.m.read("p",self.b));self.assertIsNotNone(self.s.read("other","chat","a"))
        packet=self.u.retrieve_semantic("p","INV-5372")
        self.assertNotIn("INV-5372",str(packet["evidence"]));self.assertIn("independent library facts",r["not_erased"])
        with closing(self.s._connect()) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM episode_vectors WHERE episode_id=?",(p["row_id"],)).fetchone()[0],0)
            self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(),[])
    def test_denial_and_missing(self):
        self.assertEqual(forget_source(self.s,"p","chat","a",lambda x:False)["status"],"denied")
        self.assertIsNotNone(self.m.read("p",self.a))
        self.assertEqual(forget_source(self.s,"p","chat","missing",lambda x:True)["status"],"missing")
    def test_changed_dependencies_block(self):
        def confirm(x):
            self.m.save("p","chat","a","INV-5372","extra");return True
        with self.assertRaises(ValueError):forget_source(self.s,"p","chat","a",confirm)
        self.assertIsNotNone(self.s.read("p","chat","a"))
    def test_successor_deletion_no_resurrection(self):
        self.u.record("p","later",[{"message_id":"c","role":"user","content":"Faro utiliza Rust."}])
        n=self.m.save("p","later","c","Faro utiliza Rust.","new",replaces_id=self.b)["item"]["id"]
        forget_source(self.s,"p","later","c",lambda x:True)
        self.assertIsNone(self.m.read("p",n));self.assertFalse(self.m.read("p",self.b)["active"])
    def test_exact_legacy_copy_audit_is_read_only(self):
        from source_forget import audit_legacy_copies
        self.u.engine.inject("Codigo privado INV-5372",namespace="p")
        self.u.engine.inject("Codigo privado INV-5372",namespace="other")
        before=self.u._catalog("p")
        r=audit_legacy_copies(self.u,"p","chat","a")
        self.assertEqual(len(r["matches"]),1);self.assertEqual(r["matches"][0]["location"],"library")
        self.assertEqual(before,self.u._catalog("p"))
        forget_source(self.s,"p","chat","a",lambda x:True)
        self.assertEqual(before,self.u._catalog("p"))
        self.assertEqual(audit_legacy_copies(self.u,"p","chat","a")["status"],"missing")
if __name__=="__main__":unittest.main(verbosity=2)
