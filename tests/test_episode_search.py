import sys
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from episode_store import EpisodeStore
from episode_search import EpisodeSearch, chunks


class Fake:
    scheme = "fixture"
    def __init__(self):
        self.fail = False
    def vector(self, text):
        if self.fail:
            return None
        t = text.lower()
        if any(w in t for w in ("coche","automovil","vehiculo","car")):
            return [1,0,0]
        if "telescope" in t:
            return [0,1,0]
        return [0,0,1]
    def docs(self,texts):
        return [self.vector(t) for t in texts]
    queries = docs


class SearchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = EpisodeStore(Path(tmp.name)/"episodes.db")
        self.model = Fake()
        self.search = EpisodeSearch(self.store,self.model)

    def put(self, ns, chat, mid, content):
        self.store.record(ns,chat,[{"message_id":mid,"role":"user","content":content}])

    def test_semantic_paraphrase_and_original_link(self):
        self.put("project","a","1","Reparar el coche")
        self.put("project","a","2","https://example.org/docs/a?x=1#section")
        self.put("project","b","1","telescope")
        self.assertEqual(self.store.search("project","automovil"),[])
        self.assertEqual(self.search.index("project")["indexed"],3)
        result = self.search.search("project","automovil")
        self.assertEqual(result["results"][0]["conversation_id"],"a")
        self.assertEqual(result["status"],"ok")
        self.assertEqual(self.store.links("project","a")[0]["url"],"https://example.org/docs/a?x=1#section")
        self.assertEqual(EpisodeSearch(self.store,self.model).index("project")["indexed"],0)

    def test_long_message_tail_and_offsets(self):
        text="x"*2600+" coche"
        self.put("project","a","1",text)
        self.search.index("project")
        hit=self.search.search("project","automovil")["semantic"][0]
        self.assertGreater(hit["match_start"],0)
        self.assertIn("coche",text[hit["match_start"]:hit["match_end"]])
        self.assertEqual(self.store.read("project","a","1")["content"],text)
        self.assertEqual("".join([part[2] for part in chunks("abc")]),"abc")

    def test_partial_fallback_and_retry(self):
        self.put("project","a","1","coche")
        self.model.fail=True
        report=self.search.index("project")
        self.assertEqual(report["indexed"],0)
        self.assertEqual(report["remaining"],1)
        self.assertTrue(report["error"])
        result=self.search.search("project","coche")
        self.assertEqual(result["status"],"partial")
        self.assertTrue(result["semantic_error"])
        self.assertEqual(result["results"][0]["message_id"],"1")
        self.model.fail=False
        self.assertEqual(self.search.index("project")["remaining"],0)

    def test_scoped_index_delete_and_model_change(self):
        self.put("project","a","1","coche")
        self.put("project","b","1","telescope")
        self.put("other","a","1","coche")
        self.search.index("project")
        self.search.index("other")
        r=self.search.search("project","automovil",conversation_id="b")
        self.assertTrue(all(x["conversation_id"]=="b" and x["namespace"]=="project" for x in r["results"]))
        self.store.delete_conversation("project","a")
        with closing(self.store._connect()) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM episode_vectors").fetchone()[0],2)
            self.assertEqual(c.execute("SELECT count(*) FROM episode_indexed").fetchone()[0],2)
        self.assertEqual(self.search.search("project","automovil")["results"][0]["conversation_id"],"b")
        self.model.scheme="different"
        new=EpisodeSearch(self.store,self.model)
        self.assertEqual(new.pending("project"),1)
        self.assertEqual(new.search("project","automovil")["semantic"],[])

    def test_invalid_vectors_not_committed(self):
        self.put("project","a","1","coche")
        self.model.docs=lambda texts:[[float("nan"),0,0] for _ in texts]
        self.assertEqual(self.search.index("project")["remaining"],1)
        with closing(self.store._connect()) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM episode_vectors").fetchone()[0],0)

    def test_delete_during_inference_does_not_recreate_message(self):
        self.put("project","a","1","coche")
        def docs(texts):
            self.store.delete_conversation("project","a")
            return [[1,0,0] for _ in texts]
        self.model.docs=docs
        self.assertEqual(self.search.index("project")["indexed"],0)
        self.assertEqual(self.search.search("project","automovil")["results"],[])

    def test_semantic_first_preserves_two_signals_and_pending(self):
        self.put("project","a","1","coche")
        self.put("project","a","2","telescope")
        self.search.index("project",limit=1)
        result=self.search.search("project","coche")
        self.assertEqual(result["status"],"partial")
        self.assertEqual(result["pending_messages"],1)
        hit=result["results"][0]
        self.assertEqual((hit["lexical_rank"],hit["semantic_rank"]),(1,1))


if __name__=="__main__":
    unittest.main()
