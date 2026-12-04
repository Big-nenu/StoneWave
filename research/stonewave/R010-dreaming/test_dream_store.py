import gc,sys,tempfile,unittest
from pathlib import Path
from contextlib import closing
SW=Path(__file__).resolve().parents[3]/"StoneWave-unified"
sys.path[:0]=[str(SW),str(SW/"tests")]
from unified_memory import UnifiedMemory
from test_unified_memory import Embed
from source_forget import forget_source
from dream_store import DreamStore
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name)
        self.u=UnifiedMemory(self.p/"f.db",self.p/"e.db",embedder=Embed(),source_index=True)
        self.d=DreamStore(self.u)
        self.a=self.add("p","a","Faro usa SQLite.");self.b=self.add("p","b","Faro usa Python.")
    def tearDown(self):self.u.close();del self.u;gc.collect();self.tmp.cleanup()
    def add(self,ns,chat,text,replaces=None):
        self.u.record(ns,chat,[{"message_id":"1","role":"user","content":text}])
        return self.u.continuity.explicit.save(ns,chat,"1",text,chat,replaces_id=replaces)["item"]["id"]
    def proposal(self):return self.d.prepare("p","observation","Faro usa SQLite y Python.",[self.a,self.b])
    def counts(self):
        with closing(self.u.store._connect()) as c:
            return tuple(c.execute("SELECT count(*) FROM "+t).fetchone()[0] for t in ("research_dream_v1","research_dream_sources_v1"))
    def test_confirmation_and_idempotence(self):
        p=self.proposal();self.assertEqual(self.d.save(p,lambda x:False)["status"],"denied")
        self.assertEqual(self.counts(),(0,0))
        r=self.d.save(p,lambda x:True);self.assertEqual(r["status"],"stored")
        self.assertEqual(self.d.save(p,lambda x:True),{"status":"existing","id":r["id"]})
        self.assertEqual(self.counts(),(1,2));self.assertFalse(self.d.list("p")[0]["verified"])
        self.assertEqual(self.u._catalog("p"),[]);self.assertEqual(len(self.u.continuity.explicit.list("p")["items"]),2)
    def test_scope_and_validation(self):
        i=self.add("other","c","SECRET")
        for ids in ([self.a,i],[self.a,self.a],[self.a],[self.a,999]):
            with self.assertRaises(ValueError):self.d.prepare("p","observation","text",ids)
        self.assertEqual(self.d.list("other"),[])
    def test_retirement_and_replacement(self):
        self.d.save(self.proposal(),lambda x:True)
        new=self.add("p","c","Faro usa PostgreSQL.",self.a)
        self.assertEqual(self.counts(),(0,0));self.assertEqual(self.d.list("p"),[])
        forget_source(self.u.store,"p","c","1",lambda x:True)
        self.assertFalse(self.u.continuity.explicit.read("p",self.a)["active"])
        self.assertEqual(self.counts(),(0,0))
    def test_forget_cascade_full_text(self):
        self.d.save(self.proposal(),lambda x:True)
        forget_source(self.u.store,"p","a","1",lambda x:True)
        self.assertEqual(self.counts(),(0,0))
        self.assertIsNotNone(self.u.continuity.explicit.read("p",self.b))
        with closing(self.u.store._connect()) as c:self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(),[])
    def test_stale_after_confirmation(self):
        p=self.proposal()
        def confirm(x):self.u.continuity.explicit.retire("p",self.a);return True
        with self.assertRaises(ValueError):self.d.save(p,confirm)
        self.assertEqual(self.counts(),(0,0))
    def test_reopen_and_global_independence(self):
        self.u.index("p");before=self.u.retrieve_semantic("p","Faro SQLite")["evidence"]
        self.d.save(self.proposal(),lambda x:True)
        self.assertEqual(before,self.u.retrieve_semantic("p","Faro SQLite")["evidence"])
        self.u.close();self.u=UnifiedMemory(self.p/"f.db",self.p/"e.db",embedder=Embed(),source_index=True);self.d=DreamStore(self.u)
        self.assertEqual(len(self.d.list("p")),1)
    def test_source_edit_invalidates(self):
        self.d.save(self.proposal(),lambda x:True)
        with closing(self.u.store._connect()) as c,c:
            c.execute("UPDATE episode_explicit SET quote='Faro' WHERE id=?",(self.a,))
        self.assertEqual(self.counts(),(0,0))
    def test_bundle_preserves_sources_without_claim(self):
        p=self.d.prepare_bundle("p","hypothesis",[self.a,self.b]);self.d.save(p,lambda x:True)
        r=self.d.list("p")[0]
        self.assertNotIn("SQLite",r["text"]);self.assertNotIn("Python",r["text"])
        self.assertEqual(r["refs"],[f"explicit:{self.a}",f"explicit:{self.b}"])
        with self.assertRaises(ValueError):self.d.prepare_bundle("p","none",[self.a,self.b])
    def test_message_change_between_prepare_and_save(self):
        p=self.proposal()
        def confirm(x):
            with closing(self.u.store._connect()) as c,c:c.execute("UPDATE episode_messages SET content=content||' Otra nota.' WHERE id=?",(p["sources"][0]["source_id"],))
            return True
        with self.assertRaises(ValueError):self.d.save(p,confirm)
        self.assertEqual(self.counts(),(0,0))
if __name__=="__main__":unittest.main(verbosity=2)
