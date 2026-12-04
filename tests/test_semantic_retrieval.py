import unittest,tempfile,sys,gc,json,time,sqlite3
from pathlib import Path
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from unified_memory import UnifiedMemory
from test_unified_memory import Embed

class CountEmbed(Embed):
    def __init__(self):self.calls=[]
    def queries(self,texts):
        self.calls.append(list(texts));return self.docs(texts)

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.embed=CountEmbed()
        self.u=UnifiedMemory(self.root/"facts.db",self.root/"episodes.db",embedder=self.embed)
    def tearDown(self):
        self.u.close();del self.u;gc.collect();self.tmp.cleanup()
    def fact(self,t,ns="p",**kw):
        self.u.engine.inject(t,namespace=ns,**kw)
        return next(r["row_id"] for r in self.u._catalog(ns) if r["content"]==t and r["location"]=="library")
    def msg(self,t,ns="p",chat="one",mid="1",role="user"):
        self.u.record(ns,chat,[{"message_id":mid,"role":role,"content":t}])
    def test_one_embedding_and_no_mutation(self):
        self.fact("Faro PostgreSQL");self.msg("Faro manual AX-1234")
        self.u.index("p");before=self.u._catalog("p")
        r=self.u.retrieve_semantic("p","Faro AX-1234")
        self.assertEqual(self.embed.calls,[["Faro AX-1234"]])
        self.assertEqual(r["embedding_calls"],1);self.assertEqual(r["status"],"candidates");self.assertIsNone(r["sufficient"])
        self.assertEqual(before,self.u._catalog("p"));self.assertTrue(r["literal_refs"])
        self.assertTrue(any(x["source_kind"]=="message" for x in r["evidence"]))
    def test_history_is_separate_and_forgotten_excluded(self):
        i=self.fact("Faro SQLite AX-1234");self.u.engine.update_memory(i,"Faro PostgreSQL","p")
        self.assertFalse(self.u.retrieve_semantic("p","AX-1234")["historical_refs"])
        r=self.u.retrieve_semantic("p","AX-1234",history=True)
        self.assertTrue(r["historical_refs"]);self.assertFalse(set(r["historical_refs"])&set(r["semantic_refs"]))
        self.u.engine.forget(i,"p")
        r=self.u.retrieve_semantic("p","PostgreSQL",history=True)
        self.assertFalse(any("PostgreSQL" in x["excerpt"] for x in r["evidence"]))
    def test_archive_not_revived(self):
        i=self.fact("Sensor TMP117",energy=.05,created_at=100,source="origin")
        with closing(sqlite3.connect(self.u.db)) as c:
            c.execute("UPDATE facts SET last_used=? WHERE id=?",(time.time()-86400*90,i));c.commit()
        self.u.engine.decay("p");r=self.u.retrieve_semantic("p","TMP117")
        item=next(x for x in r["evidence"] if x["location"]=="basement")
        self.assertEqual(item["original_id"],i);self.assertEqual(item["source"],"origin")
        self.assertNotIn("library:active",self.u.locations("p"))
    def test_scope_and_deleted_episode(self):
        self.fact("Faro SECRET_OTHER",ns="other");self.msg("Faro SECRET_OTHER",ns="other")
        self.msg("Faro AX-1234",role="assistant");self.u.index("p");self.u.index("other")
        r=self.u.retrieve_semantic("p","Faro")
        self.assertNotIn("SECRET_OTHER",str(r));self.assertEqual(r["evidence"][0]["role"],"assistant")
        self.u.store.delete_conversation("p","one")
        self.assertFalse(self.u.retrieve_semantic("p","AX-1234")["evidence"])
    def test_lexical_fallback(self):
        self.fact("Faro manual AX-1234");self.msg("Faro ticket QZ-7849")
        self.embed.fail=True;r=self.u.retrieve_semantic("p","AX-1234 QZ-7849")
        self.assertEqual(r["status"],"partial");self.assertEqual(len(r["literal_refs"]),2);self.assertFalse(r["semantic_refs"])
        r=self.u.retrieve_semantic("p","AX-1234",semantic=False)
        self.assertEqual(r["embedding_calls"],0);self.assertEqual(r["status"],"candidates")
    def test_explicit_and_pending(self):
        self.msg("Recuerda usar Rust")
        self.u.continuity.explicit.save("p","one","1","usar Rust","r1")
        r=self.u.retrieve_semantic("p","Rust")
        self.assertTrue(r["explicit_refs"]);self.assertEqual(r["pending_messages"],1);self.assertEqual(r["status"],"partial")
        self.u.store.delete_conversation("p","one")
        self.assertFalse(self.u.retrieve_semantic("p","Rust")["explicit_refs"])
    def test_expansion_separate(self):
        a=self.fact("Faro servidor Nomad");b=self.fact("Cauce conector TLS")
        c=self.fact("Privado secreto",ns="other")
        with closing(sqlite3.connect(self.u.db)) as db:
            db.executemany("INSERT INTO links VALUES(?,?,?,?)",[(a,b,.7,"relacionado"),(a,c,.9,"relacionado")]);db.commit()
        r=self.u.retrieve_semantic("p","Faro servidor Nomad",limit=1,lexical_limit=0)
        self.assertEqual(r["semantic_refs"],[f"library:{a}"])
        self.assertEqual(r["related"],[{"ref":f"library:{b}","from_ref":f"library:{a}","link_score":.7}])
        self.assertNotIn("Privado secreto",str(r))
    def test_limit_and_no_stones(self):
        for i in range(8):self.fact(f"Faro modulo {i} clave ABC-{1000+i}")
        def fail(*args):self.fail("Wave path called")
        self.u.engine._make_stones=fail;self.u.engine._rank=fail
        r=self.u.retrieve_semantic("p","Faro",limit=3,lexical_limit=0,expand_links=False)
        self.assertLessEqual(len(r["semantic_refs"]),3)
        self.assertEqual(r["embedding_calls"],1)
        with self.assertRaises(ValueError):self.u.retrieve_semantic("p","Faro",limit=21)
if __name__=="__main__":unittest.main(verbosity=2)
