import sys,json,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from episode_memory_coverage import review
class Fake:
    def __init__(self,raw):self.raw=raw
    def generate(self,*args,**kwargs):return self.raw
class Tests(unittest.TestCase):
    def setUp(self):
        self.sources=[{"source":1,"role":"user","text":"Falta exportar JSON."}]
        self.c={"kind":"pending","text":"Falta exportar JSON.","evidence":[{"source":1,"quote":"Falta exportar JSON."}]}
    def call(self,status,corrections,issues):
        return review(Fake(json.dumps(dict(status=status,corrections=corrections,issues=issues))),self.sources,[])
    def test_missing(self):
        self.assertEqual(self.call("incomplete",[self.c],["Tarea omitida"])["corrections"],[self.c])
    def test_complete(self):
        self.assertEqual(self.call("complete",[],[])["status"],"complete")
    def test_inconsistent(self):
        with self.assertRaises(ValueError):self.call("complete",[self.c],[])
    def test_empty_incomplete(self):
        with self.assertRaises(ValueError):self.call("incomplete",[],[])
    def test_bad_evidence(self):
        c=dict(self.c,evidence=[{"source":1,"quote":"inventado"}])
        with self.assertRaises(ValueError):self.call("incomplete",[c],[])
    def test_role(self):
        self.sources[0]["role"]="assistant"
        with self.assertRaises(ValueError):self.call("incomplete",[dict(self.c,kind="decision")],[])
if __name__=="__main__":unittest.main()
