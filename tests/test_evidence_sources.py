import gc,json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from unified_memory import UnifiedMemory
from test_unified_memory import Embed
from evidence_sources import read

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name)
        self.u=UnifiedMemory(p/"f.db",p/"e.db",embedder=Embed())
    def tearDown(self):
        self.u.close();del self.u;gc.collect();self.tmp.cleanup()
    def test_fact_read_scope_update_forget(self):
        self.u.engine.inject("Faro usa SQLite",namespace="p")
        i=self.u._catalog("p")[0]["row_id"];ref=f"library:{i}"
        self.assertEqual(read(self.u,"p",ref)["item"]["content"],"Faro usa SQLite")
        self.assertEqual(read(self.u,"other",ref)["status"],"missing")
        self.u.engine.update_memory(i,"Faro usa PostgreSQL","p")
        self.assertEqual(read(self.u,"p",ref)["item"]["content"],"Faro usa PostgreSQL")
        t=next(r for r in self.u._catalog("p") if r["state"]=="retired");old=f"trash:{t['row_id']}"
        self.assertEqual(read(self.u,"p",old)["status"],"missing")
        self.assertEqual(read(self.u,"p",old,history=True)["item"]["content"],"Faro usa SQLite")
        self.u.engine.forget(i,"p")
        self.assertEqual(read(self.u,"p",ref,history=True)["status"],"missing")
    def test_paginated_message(self):
        text="Faro "+("manual de configuracion. "*100)+" https://example.net/faro"
        self.u.record("p","one",[{"message_id":"1","role":"user","content":text}])
        ref='message:["one","1"]'
        self.assertEqual(read(self.u,"other",ref)["status"],"missing")
        parts=[];offset=0
        while offset is not None:
            x=read(self.u,"p",ref,offset=offset,limit=250)["item"];parts.append(x["content"]);offset=x["next_offset"]
        self.assertEqual("".join(parts),text)
    def test_explicit_lineage(self):
        self.u.record("p","one",[{"message_id":"1","role":"user","content":"Faro usa SQLite. La interfaz es azul."},{"message_id":"2","role":"user","content":"Faro usa PostgreSQL."}])
        m=self.u.continuity.explicit
        old=m.save("p","one","1","Faro usa SQLite.","one")["item"]["id"]
        new=m.save("p","one","2","Faro usa PostgreSQL.","two",replaces_id=old)["item"]["id"]
        self.assertEqual(read(self.u,"p",f"explicit:{old}")["status"],"missing")
        self.assertEqual(read(self.u,"p",f"explicit:{old}",history=True)["item"]["explicit_state"],"retired")
        x=read(self.u,"p",'message:["one","1"]')["item"]
        self.assertEqual(x["explicit_annotations"][0]["state"],"retired")
        self.assertEqual(x["explicit_annotations"][0]["quote"],"Faro usa SQLite.")
        self.assertIn("La interfaz es azul.",x["content"])
        self.assertEqual(read(self.u,"p",f"explicit:{new}")["item"]["replaces_id"],old)
        self.u.index("p");r=self.u.retrieve_semantic("p","Faro SQLite PostgreSQL")
        msg=next(x for x in r["evidence"] if x["ref"]=='message:["one","1"]')
        self.assertEqual(msg["explicit_annotations"][0]["state"],"retired")
        self.assertNotIn(f"explicit:{old}",r["explicit_refs"])
    def test_retired_quote_partial_page(self):
        quote="Faro usa SQLite y el codigo de prueba es AX-1234."
        text="Introduccion. "+quote+" Otro dato vigente."
        self.u.record("p","one",[{"message_id":"1","role":"user","content":text}])
        m=self.u.continuity.explicit;i=m.save("p","one","1",quote,"old")["item"]["id"];m.retire("p",i)
        page=read(self.u,"p",'message:["one","1"]',offset=20,limit=12)["item"]
        ann=page["explicit_annotations"][0]
        self.assertEqual(ann["state"],"retired");self.assertTrue(ann["partial_quote"])
        self.assertEqual(ann["quote"],page["content"]);self.assertNotIn("AX-1234",ann["quote"])
    def test_invalid_ref(self):
        for ref in ("foo","library:-1","library:99999999999999999999999999999999",'message:["one"]',"trash:1 OR 1=1"):
            with self.assertRaises(ValueError):read(self.u,"p",ref)
if __name__=="__main__":unittest.main(verbosity=2)
