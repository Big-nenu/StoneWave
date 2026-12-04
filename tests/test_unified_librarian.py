import unittest,tempfile,sys,gc,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from unified_memory import UnifiedMemory
from unified_librarian import Candidate,Assessment,retrieve
from test_unified_memory import Embed

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();root=Path(self.tmp.name)
        self.u=UnifiedMemory(root/"facts.db",root/"episodes.db",embedder=Embed())
    def tearDown(self):
        self.u.close();del self.u;gc.collect();self.tmp.cleanup()
    def record(self,text,ns="p",chat="one",mid="1"):
        self.u.record(ns,chat,[{"message_id":mid,"role":"user","content":text}])
    def test_literal_survives_rejection(self):
        self.record("Ticket QZ-7849")
        self.u.index("p")
        r=self.u.recall("p","QZ-7849",selector=lambda q,p:Assessment((),False))
        self.assertEqual(len(r["literal_evidence"]),1);self.assertFalse(r["sufficient"])
        self.assertIn("QZ-7849",r["evidence"][0]["excerpt"])
    def test_scope_and_no_mutation(self):
        self.u.engine.inject("Faro ticket AB-1234",namespace="p")
        self.record("AB-1234 SECRET_OTHER",ns="other")
        before=self.u._catalog("p")
        r=self.u.recall("p","AB-1234",selector=lambda q,p:Assessment((p[0].ref,),True))
        self.assertTrue(r["sufficient"]);self.assertNotIn("SECRET_OTHER",str(r))
        self.assertEqual(before,self.u._catalog("p"))
    def test_model_invalid_ref(self):
        self.record("AB-1234");self.u.index("p")
        r=self.u.recall("p","AB-1234",selector=lambda q,p:Assessment(("invented",),True))
        self.assertEqual(r["status"],"partial");self.assertFalse(r["sufficient"]);self.assertTrue(r["literal_evidence"])
    def test_model_offline(self):
        self.record("AB-1234");self.u.index("p")
        def fail(*args):raise RuntimeError("offline")
        r=self.u.recall("p","AB-1234",selector=fail)
        self.assertEqual(r["status"],"partial");self.assertIn("offline",r["error"]);self.assertTrue(r["literal_evidence"])
    def test_unknown_empty(self):
        r=self.u.recall("p","desconocido",selector=lambda q,p: self.fail("no candidates"))
        self.assertEqual(r["status"],"insufficient")
    def test_retired_permission(self):
        self.u.engine.inject("Ticket AB-1234",namespace="p");i=self.u._catalog("p")[0]["row_id"]
        self.u.engine.update_memory(i,"Ticket CD-5678","p")
        selector=lambda q,p:Assessment((),False)
        r=self.u.recall("p","AB-1234",selector=selector)
        self.assertEqual(r["literal_evidence"],[])
        r=self.u.recall("p","AB-1234",history=True,selector=selector)
        self.assertEqual(r["evidence"][0]["state"],"retired")
    def test_explicit_and_deleted_source(self):
        self.record("Recuerda usar Go AB-1234")
        self.u.continuity.explicit.save("p","one","1","usar Go AB-1234","r1")
        self.u.index("p");sel=lambda q,p:Assessment((),False)
        r=self.u.recall("p","AB-1234",selector=sel)
        self.assertEqual({x["source_kind"] for x in r["evidence"]},{"explicit","message"})
        self.u.store.delete_conversation("p","one")
        self.assertEqual(self.u.recall("p","AB-1234",selector=sel)["evidence"],[])
    def test_direct_route_and_fallback(self):
        a=Candidate("a","library","active","noise");b=Candidate("b","basement","archived","answer")
        def sel(p):return Assessment(("b",),True) if b in p else Assessment((),False)
        r=retrieve(signals={"basement":.9},load=lambda l:{"library":[a],"basement":[b]}.get(l,[]),assess=sel)
        self.assertEqual(r["visited"],("basement",))
        r=retrieve(signals={"library":.9},load=lambda l:{"library":[a],"basement":[b]}.get(l,[]),assess=sel)
        self.assertEqual(r["visited"],("library","basement"))
if __name__=="__main__":unittest.main(verbosity=2)
