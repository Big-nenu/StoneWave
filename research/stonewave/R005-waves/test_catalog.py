"""Lifecycle tests against unmodified StoneWave main and a temporary database."""
import json,sqlite3,tempfile,time,gc,unittest
from pathlib import Path
from contextlib import closing
from catalog import Catalog,install,read,key
from benchmark import sw

class FakeEmbed:
    scheme="test-v1"
    def doc(self,text,retries=3):
        # Distinct stable vectors for fixtures; no semantic quality claim.
        import hashlib
        v=[0.0]*768
        v[int.from_bytes(hashlib.sha256(text.encode()).digest()[:4],"little")%768]=1.0
        return v
    def docs(self,texts):return [self.doc(t) for t in texts]
    def queries(self,texts):return self.docs(texts)
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="sw_catalog_")
        self.db=str(Path(self.tmp.name)/"fixture.db")
        self.embed=FakeEmbed();self.engine=sw.StoneWaveEngine(db_path=self.db,embedder=self.embed)
        install(self.db)
    def tearDown(self):
        self.engine.close();del self.engine;gc.collect();self.tmp.cleanup()
    def inject(self,text,ns="x",**kw):
        self.engine.inject(text,namespace=ns,**kw)
        return next(r for r in read(self.db,ns) if r["location"]=="A" and r["content"]==text)["row_id"]
    def sql(self,sql,args=()):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute(sql,args);c.commit()
    def test_archive_and_revival_preserve_origin(self):
        i=self.inject("El aparato Loto usa sensor DS18B20",energy=.1,source="source-1",created_at=1000)
        self.sql("UPDATE facts SET last_used=? WHERE id=?",(time.time()-86400*90,i))
        self.assertEqual(self.engine.decay("x"),1)
        row=read(self.db,"x")[0]
        self.assertEqual((row["location"],row["original_id"],row["created_at"],row["source"]),("B",i,1000,"source-1"))
        self.engine.query("El aparato Loto usa sensor DS18B20","x")
        row=read(self.db,"x")[0]
        self.assertEqual((row["location"],row["row_id"],row["source"]),("A",i,"source-1"))
    def test_update_and_trash(self):
        i=self.inject("Faro usa SQLite",source="original")
        self.assertEqual(self.engine.update_memory(i,"Faro usa PostgreSQL","x")["status"],"updated")
        rows=read(self.db,"x");self.assertEqual(len(rows),2)
        self.assertEqual(rows[0]["content"],"Faro usa PostgreSQL")
        self.assertEqual((rows[1]["state"],rows[1]["replaced_by"],rows[1]["original_id"]),("retired",i,None))
    def test_forget_purge(self):
        i=self.inject("Ticket AB-4711")
        self.engine.forget(i,"x")
        rows=read(self.db,"x")
        self.assertEqual(rows[0]["state"],"forgotten")
        cat=Catalog(self.db,"x",self.embed.scheme)
        self.assertEqual(cat.literal("AB-4711",True),[])
        self.assertEqual(cat.waves(cat.score([self.embed.doc("Ticket AB-4711")]),"T",True),[[]])
        self.engine.purge_trash("x")
        self.assertEqual(read(self.db,"x"),[])
    def test_explicit_restore(self):
        i=self.inject("Registro antiguo")
        self.engine.forget(i,"x")
        tid=read(self.db,"x")[0]["row_id"]
        self.assertEqual(self.engine.restore_from_trash(tid,"x")["status"],"restored")
        self.assertEqual([r["location"] for r in read(self.db,"x")],["A"])
    def test_scope_and_id_collision(self):
        i=self.inject("Ticket AZ-9001")
        self.inject("Otro proyecto AZ-9001","y")
        self.sql("INSERT INTO experimental_episode_refs VALUES(?,?,?,?,?)",(i,"x","Chat AZ-9001",json.dumps(self.embed.doc("Chat AZ-9001")),"chat-1"))
        cat=Catalog(self.db,"x",self.embed.scheme)
        self.assertEqual(set(cat.literal("AZ-9001")),{("A",i),("E",i)})
        self.assertTrue(all(r["namespace"]=="x" for r in cat.rows))
    def test_atomic_view_and_rollback(self):
        i=self.inject("dato inicial")
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("BEGIN IMMEDIATE");c.execute("UPDATE facts SET content='no confirmado' WHERE id=?",(i,))
            self.assertEqual(read(self.db,"x")[0]["content"],"dato inicial")
            c.rollback()
        self.assertEqual(read(self.db,"x")[0]["content"],"dato inicial")
    def test_reload_and_scheme(self):
        i=self.inject("antes")
        cat=Catalog(self.db,"x",self.embed.scheme)
        self.engine.update_memory(i,"despues","x")
        cat.reload()
        self.assertEqual(cat.by_key[("A",i)]["content"],"despues")
        with self.assertRaises(ValueError):Catalog(self.db,"x","other")
    def test_contradicted_not_retrievable(self):
        v=json.dumps(self.embed.doc("Ticket AX-1234"))
        self.sql("INSERT INTO archived_facts(namespace,content,energy,embedding,reason) VALUES(?,?,?,?,?)",("x","Ticket AX-1234",.1,v,"contradiccion"))
        cat=Catalog(self.db,"x",self.embed.scheme)
        self.assertEqual(cat.rows[0]["state"],"contradicted")
        self.assertEqual(cat.literal("AX-1234",True),[])
        self.assertEqual(cat.waves(cat.score([self.embed.doc("Ticket AX-1234")]),"B",True),[[]])
    def test_persist_after_reopen_and_backup(self):
        self.inject("persistente")
        install(self.db)
        self.assertEqual(read(self.db,"x")[0]["content"],"persistente")
        backup=str(Path(self.tmp.name)/"backup.db")
        with closing(sqlite3.connect(self.db)) as src,closing(sqlite3.connect(backup)) as dst:src.backup(dst)
        self.assertEqual(read(backup,"x"),read(self.db,"x"))
    def test_invalid_embedding(self):
        i=self.inject("bien")
        self.sql("UPDATE facts SET embedding='[1,2]' WHERE id=?",(i,))
        cat=Catalog(self.db,"x",self.embed.scheme)
        self.assertEqual(len(cat.valid),0)
        self.assertEqual(cat.score([self.embed.doc("bien")]).shape,(1,0))
if __name__=="__main__":unittest.main(verbosity=2)
