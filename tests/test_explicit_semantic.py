import gc,sys,tempfile,unittest
from pathlib import Path
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from unified_memory import UnifiedMemory
from test_unified_memory import Embed
from source_forget import forget_source,preview
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.u=UnifiedMemory(self.root/"f.db",self.root/"e.db",embedder=Embed(),source_index=True)
    def tearDown(self):
        self.u.close();del self.u;gc.collect();self.tmp.cleanup()
    def entry(self,chat,text,ns="p",replace=None):
        self.u.record(ns,chat,[{"message_id":"1","role":"user","content":text}])
        return self.u.continuity.explicit.save(ns,chat,"1",text,chat,replaces_id=replace)["item"]["id"]
    def test_retrieval_and_no_copy(self):
        i=self.entry("a","Faro usa Python")
        self.assertEqual(self.u.explicit_semantic.pending("p"),1)
        self.assertEqual(self.u.index("p")["explicit"]["indexed"],1)
        r=self.u.retrieve_semantic("p","Faro Python",lexical_limit=0)
        self.assertIn(f"explicit:{i}",r["explicit_semantic_refs"]);self.assertEqual(r["embedding_calls"],1)
        self.assertEqual(self.u._catalog("p"),[])
        self.assertEqual(self.u.index("p")["explicit"]["indexed"],0)
    def test_history_and_replacement(self):
        a=self.entry("a","Faro SQLite");self.u.index("p")
        b=self.entry("b","Faro PostgreSQL",replace=a);self.u.index("p")
        r=self.u.retrieve_semantic("p","Faro SQLite",lexical_limit=0)
        self.assertEqual(r["explicit_semantic_refs"],[f"explicit:{b}"]);self.assertFalse(r["explicit_historical_refs"])
        r=self.u.retrieve_semantic("p","Faro SQLite",history=True,lexical_limit=0)
        self.assertEqual(r["explicit_historical_refs"],[f"explicit:{a}"])
        self.assertEqual(next(x["state"] for x in r["evidence"] if x["ref"]==f"explicit:{a}"),"retired")
    def test_scope_and_forget(self):
        a=self.entry("a","Faro INV-5372");b=self.entry("a","Faro SECRET",ns="other")
        self.u.index("p");self.u.index("other")
        r=self.u.retrieve_semantic("p","Faro",lexical_limit=0)
        self.assertNotIn("SECRET",str(r));self.assertEqual(r["explicit_semantic_refs"],[f"explicit:{a}"])
        self.assertEqual(preview(self.u.store,"p","a","1")["affected"]["explicit_vectors_v1"],1)
        self.assertEqual(forget_source(self.u.store,"p","a","1",lambda x:True)["status"],"deleted")
        r=self.u.retrieve_semantic("p","INV-5372",history=True)
        self.assertNotIn("INV-5372",str(r["evidence"]));self.assertFalse(r["explicit_semantic_refs"])
        with closing(self.u.store._connect()) as c:
            self.assertEqual(c.execute("SELECT entry_id FROM explicit_vectors_v1").fetchall()[0][0],b)
            self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(),[])
    def test_pending_and_lexical_fallback(self):
        a=self.entry("a","Faro Python")
        r=self.u.retrieve_semantic("p","Faro Python")
        self.assertEqual(r["status"],"partial");self.assertEqual(r["explicit_pending"],1)
        self.assertIn(f"explicit:{a}",r["explicit_refs"])
        r=self.u.retrieve_semantic("p","Faro Python",semantic=False)
        self.assertEqual(r["embedding_calls"],0);self.assertIn(f"explicit:{a}",r["explicit_refs"])
    def test_reopen_and_edit_invalidation(self):
        a=self.entry("a","Faro Python");self.u.index("p");self.u.close()
        self.u=UnifiedMemory(self.root/"f.db",self.root/"e.db",embedder=Embed(),source_index=True)
        self.assertEqual(self.u.explicit_semantic.pending("p"),0)
        with closing(self.u.store._connect()) as c,c:c.execute("UPDATE episode_explicit SET quote='Faro' WHERE id=?",(a,))
        self.assertEqual(self.u.explicit_semantic.pending("p"),1)
        self.assertEqual(self.u.index("p")["explicit"]["indexed"],1)
if __name__=="__main__":unittest.main(verbosity=2)
