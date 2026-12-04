import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from episode_memory_verify import verify,permit_replacement
class Fake:
    def __init__(self,raw):self.raw=raw
    def generate(self,*args,**kwargs):return self.raw
class Tests(unittest.TestCase):
    def test_agreement(self):
        self.assertTrue(permit_replacement("replace","safe"))
        for v in ["preserve","uncertain","error"]:self.assertFalse(permit_replacement("replace",v))
    def test_no_promotion(self):
        for p in ["equivalent","compatible","uncertain","error"]:self.assertFalse(permit_replacement(p,"safe"))
    def test_valid(self):
        self.assertEqual(verify(Fake('{"verdict":"safe"}'),"a","b"),"safe")
    def test_malformed(self):
        for raw in [None,"bad",'{"verdict":"yes"}','{"verdict":"safe","extra":1}','[]']:
            self.assertEqual(verify(Fake(raw),"a","b"),"error")
if __name__=="__main__":unittest.main()
