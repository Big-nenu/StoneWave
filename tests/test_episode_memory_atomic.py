import json,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from episode_memory_atomic import parse,extract
class Fake:
    def __init__(self,raw):self.raw=raw
    def generate(self,*args,**kwargs):return self.raw
class Tests(unittest.TestCase):
    def setUp(self):
        self.sources=[{"source":1,"role":"user","text":"Faro usa Python y SQLite."}]
        self.claim={"entity":"Faro","property":"lenguaje","value":"Python","mode":"actual","qualifier":"","kind":"state","text":"Faro usa Python.","evidence":[{"source":1,"quote":"Faro usa Python y SQLite."}]}
    def run_parse(self,c):return parse(json.dumps({"items":[c]}),self.sources)
    def test_valid(self):
        self.assertEqual(self.run_parse(self.claim),[self.claim])
    def test_missing_field(self):
        c=dict(self.claim);del c["qualifier"]
        with self.assertRaises(ValueError):self.run_parse(c)
    def test_invalid_mode(self):
        with self.assertRaises(ValueError):self.run_parse(dict(self.claim,mode="fake"))
    def test_evidence(self):
        with self.assertRaises(ValueError):self.run_parse(dict(self.claim,evidence=[{"source":1,"quote":"inventado"}]))
    def test_decision_role(self):
        self.sources[0]["role"]="assistant"
        with self.assertRaises(ValueError):self.run_parse(dict(self.claim,mode="decision"))
    def test_empty(self):
        self.assertEqual(extract(Fake('{"items":[]}'),self.sources),[])
if __name__=="__main__":unittest.main()
