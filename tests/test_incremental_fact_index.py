import unittest,tempfile,sys,gc,sqlite3,time
from pathlib import Path
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from unified_memory import UnifiedMemory
from test_semantic_retrieval import CountEmbed
from incremental_fact_index import JOURNAL

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.u=UnifiedMemory(self.root/"facts.db",self.root/"episodes.db",embedder=CountEmbed(),incremental_index=True)
    def tearDown(self):
        self.u.close();del self.u;gc.collect();self.tmp.cleanup()
    def fact(self,t,ns="p",**kw):
        self.u.engine.inject(t,namespace=ns,**kw)
        return next(r["row_id"] for r in self.u._catalog(ns) if r["content"]==t and r["location"]=="library")
    def ask(self,q="Faro",ns="p",**kw):return self.u.retrieve_semantic(ns,q,**kw)
    def parity(self,q="Faro",ns="p",**kw):
        a=self.ask(q,ns,**kw);b=self.ask(q,ns,cached=False,**kw)
        for k in ("semantic_refs","historical_refs","lexical_fact_refs","literal_refs","related"):
            self.assertEqual(a[k],b[k],k)
        self.assertEqual([{k:v for k,v in x.items() if k!="cosine"} for x in a["evidence"]],[{k:v for k,v in x.items() if k!="cosine"} for x in b["evidence"]])
        for x,y in zip(a["evidence"],b["evidence"]):
            if x["cosine"] is not None:self.assertAlmostEqual(x["cosine"],y["cosine"],places=6)
        return a
    def test_insert_update_forget(self):
        self.fact("Faro SQLite AX-1234");self.ask()
        i=self.fact("Faro Rust QZ-7849");r=self.parity("QZ-7849")
        self.assertEqual(r["profile"]["refresh_mode"],"incremental");self.assertEqual(r["profile"]["processed_rows"],1)
        self.u.engine.update_memory(i,"Faro Go QZ-9999","p");r=self.parity("QZ-7849")
        self.assertFalse(r["literal_refs"]);self.assertNotIn("Rust",str(r["evidence"]));self.assertEqual(r["profile"]["processed_rows"],1)
        self.u.engine.forget(i,"p");r=self.parity("QZ-9999")
        self.assertNotIn("QZ-9999",str(r["evidence"]));self.assertEqual(r["profile"]["processed_rows"],0)
    def test_history_and_archive(self):
        i=self.fact("Faro SQLite AX-1234",energy=.05,source="fixture",created_at=100);self.ask(history=True);self.ask()
        self.u.engine.update_memory(i,"Faro PostgreSQL","p")
        r=self.parity("AX-1234",history=True);self.assertTrue(r["historical_refs"]);self.assertEqual(r["profile"]["refresh_mode"],"incremental")
        r=self.parity("AX-1234");self.assertFalse(r["literal_refs"])
        with closing(sqlite3.connect(self.u.db)) as c:
            c.execute("UPDATE facts SET energy=.01,last_used=? WHERE id=?",(time.time()-86400*90,i));c.commit()
        self.u.engine.decay("p");r=self.parity("PostgreSQL")
        self.assertEqual(r["profile"]["refresh_mode"],"incremental");self.assertTrue(any(x["location"]=="basement" and x["original_id"]==i for x in r["evidence"]))
    def test_external_commit_rollback(self):
        i=self.fact("Faro AX-1234");self.ask()
        with closing(sqlite3.connect(self.u.db)) as c:
            c.execute("UPDATE facts SET content='Faro AX-4321' WHERE id=?",(i,));c.rollback()
            self.assertEqual(self.ask()["profile"]["refresh_mode"],"warm")
            c.execute("UPDATE facts SET content='Faro AX-4321' WHERE id=?",(i,));c.commit()
        r=self.parity("AX-4321");self.assertTrue(r["literal_refs"]);self.assertEqual(r["profile"]["processed_rows"],1)
    def test_move_namespace_and_replace(self):
        i=self.fact("Faro AX-1234");self.ask();self.ask(ns="q")
        with closing(sqlite3.connect(self.u.db)) as c:
            c.execute("UPDATE facts SET namespace='q' WHERE id=?",(i,));c.commit()
        self.assertFalse(self.parity("AX-1234")["evidence"]);self.assertTrue(self.parity("AX-1234",ns="q")["literal_refs"])
        with closing(sqlite3.connect(self.u.db)) as c:
            c.execute("INSERT OR REPLACE INTO facts(id,namespace,content,embedding,energy) SELECT id,'p','Faro QZ-1234',embedding,energy FROM facts WHERE id=?",(i,));c.commit()
        self.assertFalse(self.parity("AX-1234",ns="q")["evidence"]);self.assertTrue(self.parity("QZ-1234")["literal_refs"])
    def test_gap_falls_back(self):
        i=self.fact("Faro AX-1234");self.ask()
        with closing(sqlite3.connect(self.u.db)) as c:
            c.execute("UPDATE facts SET content='Faro AX-4321' WHERE id=?",(i,))
            c.execute(f"DELETE FROM {JOURNAL}");c.execute("UPDATE facts SET energy=.7 WHERE id=?",(i,));c.commit()
        r=self.parity("AX-4321");self.assertEqual(r["profile"]["refresh_mode"],"rebuild");self.assertTrue(r["literal_refs"])
    def test_trigger_removed_fails_closed(self):
        i=self.fact("Faro AX-1234");self.ask()
        with closing(sqlite3.connect(self.u.db)) as c:
            c.execute("DROP TRIGGER sw_ix_v1_facts_update");c.execute("UPDATE facts SET content='Faro AX-4321' WHERE id=?",(i,));c.commit()
        with self.assertRaises(RuntimeError):self.ask()
    def test_reopen_and_no_journal_text(self):
        self.fact("Faro AX-1234");self.ask()
        with closing(sqlite3.connect(self.u.db)) as c:
            self.assertEqual([r[1] for r in c.execute(f"PRAGMA table_info({JOURNAL})")],["seq","location","row_id"])
        self.u.close();self.u=UnifiedMemory(self.root/"facts.db",self.root/"episodes.db",embedder=CountEmbed(),incremental_index=True)
        self.assertEqual(self.ask()["profile"]["refresh_mode"],"rebuild");self.assertEqual(self.ask()["profile"]["refresh_mode"],"warm")
    def test_invalid_vector_repair(self):
        i=self.fact("Faro AX-1234");self.ask()
        with closing(sqlite3.connect(self.u.db)) as c:
            v=c.execute("SELECT embedding FROM facts WHERE id=?",(i,)).fetchone()[0]
            c.execute("UPDATE facts SET embedding='invalid' WHERE id=?",(i,));c.commit()
            r=self.parity("AX-1234");self.assertEqual(r["status"],"partial");self.assertTrue(r["literal_refs"])
            c.execute("UPDATE facts SET embedding=? WHERE id=?",(v,i));c.commit()
        self.assertEqual(self.parity("AX-1234")["status"],"candidates")
if __name__=="__main__":unittest.main(verbosity=2)
