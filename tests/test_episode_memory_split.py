import json, tempfile, unittest, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from episode_store import EpisodeStore
from episode_memory_split import SplitEpisodeMemory

class Fake:
    model="fixture"
    def __init__(self): self.responses=[]; self.prompts=[]
    def generate(self,prompt,timeout,format_schema=None):
        self.prompts.append(prompt)
        return json.dumps(self.responses.pop(0))

class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.store=EpisodeStore(Path(t.name)/"test.db")
        self.model=Fake(); self.mem=SplitEpisodeMemory(self.store,self.model)
    def put(self,mid,text,role="user"):
        self.store.record("p","c",[{"message_id":str(mid),"role":role,"content":text}])
    def claim(self,source,text,kind="decision"):
        return {"kind":kind,"text":text,"evidence":[{"source":source,"quote":text}]}
    def plan(self,*pairs):
        return {"decisions":[{"claim":f"claim-{i+1}","action":a,"target":t} for i,(a,t) in enumerate(pairs)]}
    def initial(self):
        self.put(1,"Usar SQLite.")
        self.model.responses=[{"items":[self.claim(1,"Usar SQLite.")]},self.plan(("add","none"))]
        self.assertEqual(self.mem.advance("p")["status"],"ok")
        return self.mem.get("p")["items"][0]["id"]
    def test_split_extract_and_update(self):
        old=self.initial(); self.put(2,"Usar PostgreSQL. Falta FLAC.")
        self.model.responses=[{"items":[self.claim(2,"Usar PostgreSQL."),self.claim(2,"Falta FLAC.","pending")]},self.plan(("replace",f"entry-{old}"),("add","none"))]
        self.assertEqual(self.mem.advance("p")["status"],"ok")
        self.assertEqual({i["text"] for i in self.mem.get("p")["items"]},{"Usar PostgreSQL.","Falta FLAC."})
        self.assertNotIn("Usar SQLite.",self.model.prompts[-2])
        self.assertIn("Usar SQLite.",self.model.prompts[-1])
        self.assertEqual(len(self.mem.get("p",history=True)["items"]),3)
    def test_invalid_plan_atomic(self):
        old=self.initial(); self.put(2,"Usar PostgreSQL. Falta FLAC.")
        self.model.responses=[{"items":[self.claim(2,"Usar PostgreSQL."),self.claim(2,"Falta FLAC.","pending")]},self.plan(("replace",f"entry-{old}"))]
        self.assertEqual(self.mem.advance("p")["status"],"error")
        self.assertEqual(self.mem.get("p")["pending_messages"],1)
        self.assertEqual(self.mem.get("p")["items"][0]["id"],old)
    def test_equivalent_and_earlier_claim(self):
        self.put(1,"Local. Local.")
        self.model.responses=[{"items":[self.claim(1,"Local."),self.claim(1,"Local.")]},self.plan(("add","none"),("equivalent","claim-1"))]
        self.assertEqual(self.mem.advance("p")["added"],1)
    def test_role_validation_even_if_equivalent(self):
        old=self.initial(); self.put(2,"Usar SQLite.",role="assistant")
        self.model.responses=[{"items":[self.claim(2,"Usar SQLite.")]},self.plan(("equivalent",f"entry-{old}"))]
        self.assertEqual(self.mem.advance("p")["status"],"error")
    def test_empty_extraction(self):
        self.initial(); self.put(2,"Hola.")
        self.model.responses=[{"items":[]}]
        self.assertEqual(self.mem.advance("p")["status"],"ok")
        self.assertEqual(len(self.mem.get("p")["items"]),1)
    def test_reject_equivalent_to_future(self):
        self.put(1,"Local. WAV.")
        self.model.responses=[{"items":[self.claim(1,"Local."),self.claim(1,"WAV.")]},self.plan(("equivalent","claim-2"),("add","none"))]
        self.assertEqual(self.mem.advance("p")["status"],"error")
        self.assertEqual(self.mem.get("p")["pending_messages"],1)
if __name__=="__main__":unittest.main()
