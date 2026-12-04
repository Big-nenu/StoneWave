import unittest,tempfile,sys,gc,sqlite3,time
from pathlib import Path
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from unified_memory import UnifiedMemory
from test_semantic_retrieval import CountEmbed

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.u=UnifiedMemory(self.root/"facts.db",self.root/"episodes.db",embedder=CountEmbed())
    def tearDown(self):
        self.u.close();del self.u;gc.collect();self.tmp.cleanup()
    def fact(self,t,ns="p",**kw):
        self.u.engine.inject(t,namespace=ns,**kw)
        return next(r["row_id"] for r in self.u._catalog(ns) if r["content"]==t and r["location"]=="library")
    def ask(self,q="Faro",ns="p",**kw):return self.u.retrieve_semantic(ns,q,**kw)
    def refs(self,r):return {x["ref"]:x["excerpt"] for x in r["evidence"]}
    def test_cold_warm_and_uncached_parity(self):
        self.fact("Faro SQLite");self.fact("Faro Rust")
        a=self.ask();b=self.ask();c=self.ask(cached=False)
        self.assertFalse(a["profile"]["cache_hit"]);self.assertTrue(b["profile"]["cache_hit"]);self.assertFalse(c["profile"]["cache_hit"])
        for key in ("evidence","semantic_refs","lexical_fact_refs","literal_refs","historical_refs"):
            self.assertEqual(a[key],b[key]);self.assertEqual(b[key],c[key])
        self.assertEqual(b["profile"]["vector_prepare_ms"],0);self.assertEqual(b["profile"]["fts_build_ms"],0)
    def test_update_invalidates_and_history(self):
        i=self.fact("Faro SQLite AX-1234");self.ask();self.ask(history=True)
        self.u.engine.update_memory(i,"Faro PostgreSQL","p")
        r=self.ask("AX-1234");self.assertFalse(r["profile"]["cache_hit"]);self.assertNotIn("SQLite",str(r["evidence"]))
        h=self.ask("AX-1234",history=True);self.assertTrue(h["historical_refs"]);self.assertIn("SQLite",str(h["evidence"]))
        self.assertFalse(set(h["historical_refs"])&set(h["semantic_refs"]))
    def test_forget_invalidates_all_scopes(self):
        i=self.fact("Faro privado AX-1234");self.ask();self.ask(history=True)
        self.u.engine.forget(i,"p")
        for h in (False,True):
            r=self.ask("AX-1234",history=h)
            self.assertNotIn("AX-1234",str(r["evidence"]));self.assertFalse(r["literal_refs"])
    def test_decay_invalidates_without_revival(self):
        i=self.fact("Sensor TMP117",energy=.05,created_at=100,source="origin");self.ask("TMP117")
        with closing(sqlite3.connect(self.u.db)) as c:
            c.execute("UPDATE facts SET last_used=? WHERE id=?",(time.time()-86400*90,i));c.commit()
        self.u.engine.decay("p");r=self.ask("TMP117")
        self.assertFalse(r["profile"]["cache_hit"])
        item=next(x for x in r["evidence"] if x["location"]=="basement")
        self.assertEqual(item["original_id"],i);self.assertEqual(item["source"],"origin")
    def test_external_commit_rollback_and_namespace(self):
        i=self.fact("Faro primero");self.fact("Faro SECRET",ns="other")
        self.ask()
        with closing(sqlite3.connect(self.u.db)) as c:
            c.execute("UPDATE facts SET content='Faro segundo' WHERE id=?",(i,));c.rollback()
            self.assertTrue(self.ask()["profile"]["cache_hit"])
            c.execute("UPDATE facts SET content='Faro tercero' WHERE id=?",(i,));c.commit()
        r=self.ask();self.assertFalse(r["profile"]["cache_hit"]);self.assertIn("Faro tercero",str(r["evidence"]));self.assertNotIn("SECRET",str(r["evidence"]))
        self.assertIn("SECRET",str(self.ask(ns="other")["evidence"]))
        self.assertNotIn("SECRET",str(self.ask()["evidence"]))
    def test_restart_and_scheme_guard(self):
        self.fact("Faro Rust");self.ask();self.u.close()
        self.u=UnifiedMemory(self.root/"facts.db",self.root/"episodes.db",embedder=CountEmbed())
        self.assertFalse(self.ask()["profile"]["cache_hit"]);self.assertTrue(self.ask()["profile"]["cache_hit"])
        self.u.engine.embedder.scheme="different"
        with self.assertRaises(ValueError):self.ask()
    def test_scope_cache_eviction(self):
        for ns in ("p","q","r"):self.fact("Faro "+ns,ns=ns)
        for ns in ("p","q","r"):self.ask(ns=ns)
        self.assertEqual(len(self.u.fact_index.entries),2);self.assertFalse(self.ask(ns="p")["profile"]["cache_hit"])
    def test_invalid_vector_and_fallback(self):
        i=self.fact("Manual AX-1234");self.ask()
        with closing(sqlite3.connect(self.u.db)) as c:
            c.execute("UPDATE facts SET embedding='invalid' WHERE id=?",(i,));c.commit()
        r=self.ask("AX-1234");self.assertEqual(r["status"],"partial");self.assertTrue(r["literal_refs"]);self.assertFalse(r["semantic_refs"])
        r=self.ask("AX-1234",semantic=False);self.assertEqual(r["status"],"candidates");self.assertTrue(r["literal_refs"])
if __name__=="__main__":unittest.main(verbosity=2)
