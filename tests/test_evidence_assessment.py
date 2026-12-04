import sys,unittest,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from evidence_assessment import assess,OllamaParts

def packet():
    return {"namespace":"p","status":"candidates","errors":[],"literal_truncated":False,"evidence":[
        {"namespace":"p","ref":"library:1","state":"active","source_kind":"fact","excerpt":"Servidor usa Linux."},
        {"namespace":"p","ref":"trash:2","state":"retired","source_kind":"fact","excerpt":"Servidor usaba BSD."},
        {"namespace":"p","ref":"message:3","state":"source","source_kind":"message","role":"assistant","excerpt":"Podriamos usar Windows."}]}
def result(*parts):return {"parts":[{"need":need,"ids":ids} for need,ids in parts]}
class Tests(unittest.TestCase):
    def test_no_model(self):
        self.assertEqual(assess(packet(),"Sistema?")["status"],"unassessed")
        with self.assertRaises(ValueError):OllamaParts("")
    def test_complete_partial_unknown(self):
        for parts,status in [([("sistema",["r1"])],"supported"),([("sistema",["r1"]),("version",[])],"partial"),([("version",[])],"unknown")]:
            p=packet();before=copy.deepcopy(p)
            r=assess(p,"Sistema?",evaluator=lambda *args:result(*parts))
            self.assertEqual(r["status"],status);self.assertFalse(r["verified"]);self.assertIsNone(r["sufficient"]);self.assertEqual(before,p)
    def test_history_access_and_roles(self):
        def current(q,records,history):
            self.assertFalse(history);self.assertNotIn("retired",[x["state"] for x in records]);self.assertEqual(records[1]["role"],"assistant")
            return result(("sistema",["r1"]))
        self.assertEqual(assess(packet(),"Sistema?",evaluator=current)["refs"],["library:1"])
        self.assertEqual(assess(packet(),"Antes?",history=True,evaluator=lambda *a:result(("anterior",["r2"])))["refs"],["trash:2"])
    def test_invalid_refs_and_malformed(self):
        for raw in [result(("x",["r99"])),result(("x",["r1","r1"])),{"parts":[]},{"parts":[{"need":"x","ids":[]}],"status":"supported"},result(("",[]))]:
            r=assess(packet(),"Q",evaluator=lambda *a:raw)
            self.assertEqual(r["status"],"inconclusive");self.assertEqual(r["refs"],[])
    def test_incomplete_retrieval(self):
        p=packet();p["errors"]=["offline"]
        def fail(*a):self.fail("Evaluator should not be called")
        self.assertEqual(assess(p,"Q",evaluator=fail)["status"],"inconclusive")
    def test_namespace_and_budget(self):
        p=packet();p["evidence"][0]["namespace"]="other"
        self.assertEqual(assess(p,"Q",evaluator=lambda *a:result(("x",["r1"])))["status"],"inconclusive")
        p=packet();p["evidence"][0]["excerpt"]="x"*14001
        self.assertEqual(assess(p,"Q",evaluator=lambda *a:result(("x",["r1"])))["status"],"inconclusive")
    def test_offline(self):
        def fail(*a):raise ConnectionError("offline")
        r=assess(packet(),"Q",evaluator=fail)
        self.assertEqual(r["status"],"inconclusive");self.assertIsNone(r["sufficient"])
if __name__=="__main__":unittest.main(verbosity=2)
