import gc,sys,tempfile,time,unittest
from pathlib import Path
from contextlib import closing
SW=Path(__file__).resolve().parents[3]/"StoneWave-unified"
sys.path[:0]=[str(SW),str(SW/"tests")]
from unified_memory import UnifiedMemory
from test_unified_memory import Embed
from source_forget import forget_source
from topic_map import TopicMap,DAY

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name)
        self.u=UnifiedMemory(self.p/"facts.db",self.p/"episodes.db",embedder=Embed(),source_index=True)
        self.t=TopicMap(self.u);self.now=time.time()+10
    def tearDown(self):self.u.close();del self.u;gc.collect();self.tmp.cleanup()
    def add(self,ns,chat,text,replaces=None):
        self.u.record(ns,chat,[{"message_id":"1","role":"user","content":text}])
        return self.u.continuity.explicit.save(ns,chat,"1",text,chat,replaces_id=replaces)["item"]["id"]
    def test_shared_concept_no_copy(self):
        a=self.t.create("p","Faro");b=self.t.create("p","Mirlo");s=self.t.create("p","SQLite","concept")
        i=self.add("p","a","Faro y Mirlo usan SQLite.")
        for n in (a,b,s):self.t.attach("p",n,i)
        graph=self.t.graph("p")
        self.assertEqual(len(graph["links"]),2)
        self.assertEqual({r for n in graph["nodes"] for r in n["refs"]},{f"explicit:{i}"})
        self.assertEqual(self.u._catalog("p"),[])
        self.assertEqual(len(self.u.continuity.explicit.list("p")["items"]),1)
    def test_scope(self):
        a=self.t.create("p","Faro");b=self.t.create("other","Faro")
        i=self.add("other","a","SECRET")
        with self.assertRaises(ValueError):self.t.attach("p",a,i)
        with self.assertRaises(ValueError):self.t.attach("p",b,i)
        self.t.attach("other",b,i);self.u.index("other")
        self.assertEqual(self.t.graph("p"),{"nodes":[],"links":[]})
        with self.assertRaises(ValueError):self.t.candidates("p","secret",[b])
    def test_decay_reopen_and_overlay(self):
        a=self.t.create("p","Faro");i=self.add("p","a","Faro usa Python.");self.t.attach("p",a,i)
        self.t.confirm_use("p",a,"e1",self.now)
        self.assertEqual(self.t.confirm_use("p",a,"e1",self.now),"existing")
        self.assertEqual(self.t.desk("p",now=self.now)["usual"],[a])
        self.assertEqual(self.t.desk("p",now=self.now+100*DAY)["usual"],[])
        self.u.close();self.u=UnifiedMemory(self.p/"facts.db",self.p/"episodes.db",embedder=Embed(),source_index=True);self.t=TopicMap(self.u)
        self.assertEqual(self.t.desk("p",[a],now=self.now+100*DAY)["effective"],[a])
        self.assertEqual(self.t.desk("p",now=self.now+100*DAY)["effective"],[])
        self.assertEqual(self.t.graph("p")["nodes"][0]["refs"],[f"explicit:{i}"])
    def test_retired_and_forget(self):
        a=self.t.create("p","Faro");s=self.t.create("p","SQLite","concept")
        i=self.add("p","a","Faro usa SQLite.")
        self.t.attach("p",a,i);self.t.attach("p",s,i);self.t.confirm_use("p",a,"e1",self.now)
        self.u.index("p")
        self.assertEqual(self.t.candidates("p","Faro",[a])["refs"][0]["ref"],f"explicit:{i}")
        j=self.add("p","b","Faro usa PostgreSQL.",i)
        self.t.attach("p",a,j);self.u.index("p")
        self.assertNotIn(f"explicit:{i}",str(self.t.graph("p")))
        self.assertNotIn("sqlite",str(self.t.graph("p")))
        self.assertEqual([x["ref"] for x in self.t.candidates("p","SQLite",[a])["refs"]],[f"explicit:{j}"])
        forget_source(self.u.store,"p","b","1",lambda x:True)
        self.assertEqual(self.t.graph("p"),{"nodes":[],"links":[]})
        self.assertEqual(self.t.desk("p",now=self.now)["usual"],[])
        self.assertEqual(self.t.candidates("p","Faro",[a])["refs"],[])
        forget_source(self.u.store,"p","a","1",lambda x:True)
        with closing(self.u.store._connect()) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM research_topic_members_v1").fetchone()[0],0)
            self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(),[])
    def test_global_unchanged(self):
        a=self.t.create("p","Faro");i=self.add("p","a","Faro usa Python.");self.t.attach("p",a,i)
        j=self.add("p","b","Mirlo usa Rust.");self.u.index("p")
        before=self.u.retrieve_semantic("p","Mirlo Rust")
        r=self.t.retrieve("p","Mirlo Rust",[a])
        self.assertEqual(before["evidence"],r["global"]["evidence"])
        self.assertIn(f"explicit:{j}",r["global"]["explicit_refs"])
        self.assertEqual(r["topic"]["refs"][0]["ref"],f"explicit:{i}")
    def test_pending_index(self):
        a=self.t.create("p","Faro");i=self.add("p","a","Faro usa Python.");self.t.attach("p",a,i)
        self.assertEqual(self.t.candidates("p","Faro",[a])["status"],"partial")
        self.assertEqual(self.t.candidates("p","Faro",[])["embedding_calls"],0)
if __name__=="__main__":unittest.main(verbosity=2)
