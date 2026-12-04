import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from episode_memory_candidates import candidates
class Embed:
    def docs(self,texts):return [[1,0] if t=="db" else [0,1] for t in texts]
    def queries(self,texts):return [[1,0] for t in texts]
class Tests(unittest.TestCase):
    def test_rank(self):
        r=candidates([{"text":"database"}],[{"target":"entry-2","text":"image"},{"target":"entry-1","text":"db"}],Embed(),1)
        self.assertEqual(r[0][0]["target"],"entry-1")
    def test_empty(self):
        self.assertEqual(candidates([{"text":"db"}],[],Embed()),[[]])
    def test_incomplete(self):
        e=Embed();e.docs=lambda texts:[]
        with self.assertRaises(ValueError):candidates([{"text":"db"}],[{"target":"entry-1","text":"db"}],e)
    def test_dimension_mismatch(self):
        e=Embed();e.queries=lambda texts:[[1,0,0]]
        with self.assertRaises(ValueError):candidates([{"text":"db"}],[{"target":"entry-1","text":"db"}],e)
    def test_zero_vector(self):
        e=Embed();e.queries=lambda texts:[[0,0]]
        with self.assertRaises(ValueError):candidates([{"text":"db"}],[{"target":"entry-1","text":"db"}],e)
if __name__=="__main__":unittest.main()
