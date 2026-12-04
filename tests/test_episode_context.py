import json,sys,tempfile,unittest
from pathlib import Path
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from episode_context import ContinuityContext
from episode_store import EpisodeStore
from episode_memory import EpisodeMemory
from episode_explicit import ExplicitMemory

class Fake:
    model="fixture"
    def __init__(self,answer):self.answer=answer
    def generate(self,*a,**kw):return json.dumps(self.answer,ensure_ascii=False)

class Semantic:
    def __init__(self,store):self.store=store;self.calls=[]
    def search(self,namespace,query,limit):
        self.calls.append((namespace,query,limit))
        return {"strategy":"semantic_first","status":"partial","pending_messages":2,"results":[]}

class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.store=EpisodeStore(Path(t.name)/"test.db")
        self.ctx=ContinuityContext(self.store)
    def put(self,mid,text,ns="p",chat="a"):
        self.store.record(ns,chat,[{"message_id":str(mid),"role":"user","content":text}])
        with closing(self.store._connect()) as c:
            return c.execute("SELECT id FROM episode_messages WHERE namespace=? AND conversation_id=? AND message_id=?",(ns,chat,str(mid))).fetchone()[0]
    def save(self,mid,text,ns="p",chat="a"):
        self.put(mid,text,ns,chat)
        return self.ctx.explicit.save(ns,chat,str(mid),text,"req-"+str(mid))["item"]
    def derive(self,mid,text,ns="p"):
        sid=self.put(mid,text,ns)
        m=EpisodeMemory(self.store,Fake({"changes":[{"replace":"new","kind":"state","text":text,"evidence":[{"source":sid,"quote":text}]}]}))
        self.assertEqual(m.advance(ns)["status"],"ok")
    def test_empty(self):
        r=self.ctx.get("p")
        self.assertEqual(r["explicit"]["items"],[])
        self.assertEqual(r["derived"]["items"],[])
        self.assertEqual(r["recent_messages"],[])
        self.assertIsNone(r["episode_matches"])
    def test_layers(self):
        self.save(1,"Python")
        self.derive(2,"SQLite")
        r=self.ctx.get("p",query="SQLite")
        self.assertFalse(r["explicit"]["items"][0]["derived"])
        self.assertTrue(r["derived"]["derived"])
        self.assertEqual(r["derived"]["items"][0]["text"],"SQLite")
        self.assertEqual(r["memory_matches"]["derived"]["items"][0]["text"],"SQLite")
        self.assertEqual(r["episode_matches"]["results"][0]["message_id"],"2")
        self.assertEqual(r["derived"]["pending_messages"],0)
    def test_pagination_and_search_beyond_page(self):
        for i in range(1,13):self.save(i,"Python" if i==12 else "Dato "+str(i))
        r=self.ctx.get("p",query="Python",limit=3)
        self.assertEqual(len(r["explicit"]["items"]),3)
        self.assertEqual(r["memory_matches"]["explicit"]["items"][0]["text"],"Python")
        nxt=self.ctx.get("p",limit=3,explicit_after_id=r["explicit"]["next_after_id"])
        self.assertEqual(nxt["explicit"]["items"][0]["text"],"Dato 4")
    def test_namespace(self):
        self.save(1,"Python",ns="p")
        self.save(1,"Python secreto",ns="other")
        r=self.ctx.get("p",query="Python")
        self.assertNotIn("secreto",json.dumps(r,ensure_ascii=False))
        self.assertEqual(len(r["memory_matches"]["explicit"]["items"]),1)
    def test_retired(self):
        old=self.save(1,"SQLite")
        self.ctx.explicit.retire("p",old["id"])
        r=self.ctx.get("p",query="SQLite")
        self.assertEqual(r["explicit"]["items"],[])
        self.assertEqual(r["memory_matches"]["explicit"]["items"],[])
        self.assertEqual(len(r["episode_matches"]["results"]),1)
    def test_no_synthesis_on_read(self):
        self.put(1,"Falta FLAC")
        before=self.ctx.derived.get("p")["pending_messages"]
        r=self.ctx.get("p",query="FLAC")
        self.assertEqual(r["derived"]["pending_messages"],before)
        self.assertEqual(r["derived"]["items"],[])
        self.assertEqual(before,1)
    def test_preview(self):
        text="a"*1000
        old=self.save(1,text)
        item=self.ctx.get("p")["explicit"]["items"][0]
        self.assertTrue(item["truncated"])
        self.assertEqual(len(item["text"]),800)
        self.assertEqual(self.ctx.explicit.read("p",old["id"])["text"],text)
    def test_semantic_opt_in(self):
        sem=Semantic(self.store)
        ctx=ContinuityContext(self.store,semantic=sem)
        ctx.get("p",query="Python")
        self.assertEqual(sem.calls,[])
        r=ctx.get("p",query="Python",use_semantic=True)
        self.assertEqual(sem.calls,[("p","Python",5)])
        self.assertEqual(r["episode_matches"]["status"],"partial")
    def test_invalid(self):
        for args in [{"limit":11},{"query":" "},{"query":"..."},{"use_semantic":True,"query":"a"},{"explicit_after_id":-1}]:
            with self.assertRaises(ValueError):self.ctx.get("p",**args)
    def test_delete(self):
        self.save(1,"Python")
        self.store.delete_conversation("p","a")
        r=self.ctx.get("p",query="Python")
        self.assertEqual(r["explicit"]["items"],[])
        self.assertEqual(r["episode_matches"]["results"],[])
        self.assertEqual(r["memory_matches"]["explicit"]["items"],[])
if __name__=="__main__":unittest.main()
