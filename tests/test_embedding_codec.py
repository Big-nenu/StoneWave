import unittest,tempfile,sqlite3,gc,sys,json,time
from pathlib import Path
from contextlib import closing
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from unified_memory import UnifiedMemory
from embedding_codec import array,encode,decode,convert_fixture
from test_semantic_retrieval import CountEmbed

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.u=UnifiedMemory(self.root/"f.db",self.root/"e.db",embedder=CountEmbed(),incremental_index=True,binary_embeddings=True)
    def tearDown(self):
        self.u.close();del self.u;gc.collect();self.tmp.cleanup()
    def fact(self,text,**kw):
        self.u.engine.inject(text,namespace="p",**kw)
        return next(r["row_id"] for r in self.u._catalog("p") if r["content"]==text)
    def test_codec(self):
        v=[.123456789,-.5,2.];b=encode(v,True)
        np.testing.assert_array_equal(array(b),array(encode(v)))
        self.assertEqual(len(b),16);self.assertEqual(decode(b),array(b).tolist())
        for invalid in (b"bad",b"SWF1x",b"SWF1",encode([1.],True)[:-1],"null","[NaN]"):
            with self.assertRaises(ValueError):array(invalid)
    def test_mixed_and_roundtrip(self):
        i=self.fact("Faro Rust AX-1234")
        with closing(sqlite3.connect(self.u.db)) as c:
            self.assertEqual(c.execute("SELECT typeof(embedding) FROM facts").fetchone()[0],"blob")
            c.execute("INSERT INTO facts(namespace,content,embedding,energy) VALUES(?,?,?,?)",("p","Faro Python",json.dumps(self.u.engine.embedder.doc("Faro Python")),.7));c.commit()
        a=self.u.retrieve_semantic("p","Faro")
        self.assertEqual(convert_fixture(self.u.db),1);b=self.u.retrieve_semantic("p","Faro")
        self.assertEqual(a["semantic_refs"],b["semantic_refs"]);self.assertEqual(a["evidence"],b["evidence"])
        self.assertEqual(convert_fixture(self.u.db,to_binary=False),2)
        c=self.u.retrieve_semantic("p","Faro");self.assertEqual(b["evidence"],c["evidence"])
    def test_legacy_query_and_lifecycle(self):
        i=self.fact("Faro SQLite AX-1234")
        self.assertIn("SQLite",str(self.u.engine.query("Faro SQLite","p")))
        self.assertEqual(self.u.engine.update_memory(i,"Faro MariaDB AZ-5678","p")["status"],"updated")
        r=self.u.retrieve_semantic("p","AX-1234",history=True);self.assertTrue(r["historical_refs"])
        self.assertEqual(self.u.engine.forget(i,"p")["status"],"deleted")
        self.assertNotIn("AZ-5678",str(self.u.retrieve_semantic("p","AZ-5678",history=True)["evidence"]))
    def test_conversion_rollback(self):
        self.fact("Faro Rust")
        with closing(sqlite3.connect(self.u.db)) as c:
            c.execute("UPDATE facts SET embedding=?",(json.dumps([1.,2.]),))
            c.execute("INSERT INTO facts(namespace,content,embedding) VALUES('p','bad','invalid')");c.commit()
        with self.assertRaises(ValueError):convert_fixture(self.u.db)
        with closing(sqlite3.connect(self.u.db)) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM facts WHERE typeof(embedding)='blob'").fetchone()[0],0)
    def test_archive_and_reopen(self):
        i=self.fact("Arena TMP117",energy=.01,source="fixture",created_at=100)
        with closing(sqlite3.connect(self.u.db)) as c:
            c.execute("UPDATE facts SET last_used=? WHERE id=?",(time.time()-86400*90,i));c.commit()
        self.u.engine.decay("p")
        self.u.close();self.u=UnifiedMemory(self.root/"f.db",self.root/"e.db",embedder=CountEmbed(),incremental_index=True)
        r=self.u.retrieve_semantic("p","TMP117")
        self.assertTrue(any(x["location"]=="basement" and x["original_id"]==i for x in r["evidence"]))
        self.assertIn("TMP117",str(self.u.query("p","TMP117")))
if __name__=="__main__":unittest.main(verbosity=2)
