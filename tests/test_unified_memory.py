import json,sys,tempfile,unittest,gc,time,sqlite3,zlib,re
from pathlib import Path
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from unified_memory import UnifiedMemory

class Embed:
    scheme="unified-fixture"
    fail=False
    def doc(self,text,retries=3):
        if self.fail:return None
        v=[0.0]*256
        for w in re.findall(r"\w+",text.lower()):
            if len(w)>2:v[zlib.crc32(w.encode())%256]+=1
        return v
    def docs(self,texts):return [self.doc(t) for t in texts]
    queries=docs

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.f=Path(self.tmp.name)/"facts.db";self.e=Path(self.tmp.name)/"episodes.db"
        self.embed=Embed();self.u=UnifiedMemory(self.f,self.e,embedder=self.embed)
    def tearDown(self):
        self.u.close();del self.u;gc.collect();self.tmp.cleanup()
    def fact(self,text,ns="p",**kw):
        self.u.engine.inject(text,namespace=ns,**kw)
        return next(r["row_id"] for r in self.u._catalog(ns) if r["content"]==text and r["location"]=="library")
    def msg(self,content,ns="p",chat="one",mid="1",role="user"):
        self.u.record(ns,chat,[{"message_id":mid,"role":role,"content":content}])
    def test_desk_and_query(self):
        self.fact("Faro usa PostgreSQL",pinned=True)
        self.msg("Faro usa Rust y manual https://example.org/faro")
        self.u.index("p")
        d=self.u.desk("p");self.assertIn("PostgreSQL",str(d["library_context"]))
        self.assertIn("Rust",str(d["recent_messages"]))
        q=self.u.query("p","Faro usa PostgreSQL")
        self.assertIn("PostgreSQL",str(q["locations"]["library"]))
        self.assertIn("Rust",str(q["conversation_evidence"]))
    def test_scope(self):
        self.fact("Visible de Faro")
        self.fact("SECRETO_X Faro",ns="other")
        self.msg("SECRETO_X Faro",ns="other")
        self.msg("Faro visible")
        self.u.index("other");self.u.index("p")
        self.assertNotIn("SECRETO_X",json.dumps(self.u.query("p","Faro"),ensure_ascii=False))
    def test_corrected_history_and_forgotten(self):
        i=self.fact("Faro usa SQLite")
        self.u.engine.update_memory(i,"Faro usa PostgreSQL","p")
        q=self.u.query("p","Faro usa SQLite",use_semantic=False)
        self.assertEqual(q["locations"]["trash"],[])
        h=self.u.query("p","Faro usa SQLite",history=True,use_semantic=False)
        self.assertIn("SQLite",str(h["locations"]["trash"]))
        self.u.engine.forget(i,"p")
        h=self.u.query("p","Faro usa PostgreSQL",history=True,use_semantic=False)
        self.assertNotIn("PostgreSQL",str(h["locations"]))
        self.assertEqual(self.u.locations("p")["trash:forgotten"],1)
    def test_archive_read_does_not_revive(self):
        i=self.fact("Loto sensor temperatura DS18B20",energy=.05,source="fixture",created_at=100)
        with closing(sqlite3.connect(self.f)) as c:
            c.execute("UPDATE facts SET last_used=? WHERE id=?",(time.time()-86400*90,i));c.commit()
        self.u.engine.decay("p")
        q=self.u.query("p","Loto sensor temperatura DS18B20",use_semantic=False)
        self.assertTrue(q["locations"]["basement"])
        self.assertEqual(q["locations"]["basement"][0]["original_id"],i)
        self.assertEqual(self.u.locations("p")["basement:archived"],1)
        self.assertNotIn("library:active",self.u.locations("p"))
    def test_literal_and_episode_deletion(self):
        self.fact("Faro ticket AX-1234")
        self.msg("Ticket QZ-7849")
        self.u.index("p")
        q=self.u.query("p","AX-1234",use_semantic=False)
        self.assertEqual(q["literal_facts"][0]["content"],"Faro ticket AX-1234")
        self.u.store.delete_conversation("p","one")
        q=self.u.query("p","QZ-7849")
        self.assertNotIn("QZ-7849",str(q["conversation_evidence"]))
        self.assertEqual(self.u.locations("p")["conversation:source"],0)
    def test_restart_and_explicit_separate(self):
        self.msg("Recuerda usar Go")
        self.u.continuity.explicit.save("p","one","1","usar Go","r1")
        self.u.close();self.u=UnifiedMemory(self.f,self.e,embedder=self.embed)
        q=self.u.query("p","Go",use_semantic=False)
        self.assertEqual(q["conversation_evidence"]["explicit"]["items"][0]["text"],"usar Go")
        self.assertEqual(q["locations"]["library"],[])
    def test_unavailable_embeddings(self):
        self.msg("Manual AX-1234")
        self.embed.fail=True
        q=self.u.query("p","AX-1234")
        self.assertEqual(q["status"],"partial")
        self.assertIn("AX-1234",str(q["conversation_evidence"]))
    def test_paths(self):
        with self.assertRaises(ValueError):UnifiedMemory(self.f,self.f,embedder=self.embed)
        with self.assertRaises(ValueError):UnifiedMemory(self.e,self.f,embedder=self.embed)

if __name__=="__main__":unittest.main(verbosity=2)
