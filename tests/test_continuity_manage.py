import sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT.parent/"StoneAgent")]
from core import Registry
from permissions import PermissionGate
from episode_store import EpisodeStore
from continuity_capture import CaptureSession
from continuity_manage import MemoryManagement,terminal_confirm

class Agent:
    def __init__(self,fn):self.fn=fn
    def run(self,prompt):self.fn();return "Respuesta"

class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.store=EpisodeStore(Path(t.name)/"test.db")
        self.approvals=[];self.allow=True
        self.m=MemoryManagement(self.store,"faro","chat",self.confirm)
        self.registry=Registry(PermissionGate(mode="workspace"))
        self.m.register(self.registry)
    def confirm(self,p):
        self.approvals.append(p);return self.allow
    def turn(self,prompt,fn):
        s=CaptureSession(self.store,"faro",Agent(fn),"chat");s.management=self.m
        return s.respond(prompt)
    def call(self,name,**args):return self.registry.execute(name,args)
    def save(self):
        self.turn("Recuerda usar SQLite.",lambda:self.assertTrue(self.call("remember_explicit",quote="usar SQLite")["ok"]))
        return self.m.memory.list("faro")["items"][0]
    def test_authorized_save_and_replace(self):
        old=self.save()
        self.turn("Ahora usar PostgreSQL.",lambda:self.assertTrue(self.call("replace_explicit",entry_id=old["id"],quote="usar PostgreSQL")["ok"]))
        self.assertEqual(self.approvals[-1]["old"],"usar SQLite")
        self.assertEqual([x["text"] for x in self.m.memory.list("faro")["items"]],["usar PostgreSQL"])
        self.assertFalse(self.m.memory.read("faro",old["id"])["active"])
    def test_denial_and_no_repeated_prompt(self):
        self.allow=False
        def fn():
            for _ in range(2):self.assertFalse(self.call("remember_explicit",quote="SQLite")["ok"])
        self.turn("Recuerda SQLite.",fn)
        self.assertEqual(len(self.approvals),1)
        self.assertEqual(self.m.memory.list("faro")["items"],[])
    def test_exact_quote_only(self):
        self.turn("Recuerda SQLite.",lambda:self.assertFalse(self.call("remember_explicit",quote="MongoDB")["ok"]))
        self.assertEqual(self.approvals,[])
    def test_no_active_turn(self):
        self.assertFalse(self.call("remember_explicit",quote="SQLite")["ok"])
        self.assertEqual(self.approvals,[])
    def test_retire_denial_then_approval(self):
        old=self.save();self.allow=False
        self.turn("Retira el recuerdo.",lambda:self.assertFalse(self.call("retire_explicit",entry_id=old["id"])["ok"]))
        self.assertTrue(self.m.memory.read("faro",old["id"])["active"])
        self.allow=True
        self.turn("Retira el recuerdo.",lambda:self.assertTrue(self.call("retire_explicit",entry_id=old["id"])["ok"]))
        self.assertFalse(self.m.memory.read("faro",old["id"])["active"])
    def test_repeat_approved_no_duplicate(self):
        def fn():
            a=self.call("remember_explicit",quote="SQLite")
            b=self.call("remember_explicit",quote="SQLite")
            self.assertTrue(a["ok"]);self.assertEqual(a,b)
        self.turn("Recuerda SQLite",fn)
        self.assertEqual(len(self.approvals),1)
        self.assertEqual(len(self.m.memory.list("faro")["items"]),1)
    def test_cross_scope(self):
        self.store.record("other","chat",[{"message_id":"1","role":"user","content":"SQLite"}])
        old=self.m.memory.save("other","chat","1","SQLite","r")["item"]
        self.turn("Retira el recuerdo.",lambda:self.assertFalse(self.call("retire_explicit",entry_id=old["id"])["ok"]))
        self.assertEqual(self.approvals,[])
        self.assertTrue(self.m.memory.read("other",old["id"])["active"])
    def test_failed_turn_clears_authority(self):
        def fn():raise RuntimeError("model error")
        with self.assertRaises(RuntimeError):self.turn("Recuerda SQLite",fn)
        self.assertFalse(self.call("remember_explicit",quote="SQLite")["ok"])
    def test_confirmation_requires_exact_yes(self):
        for answer,expected in [("",False),("n",False),("s",False),("y",True)]:
            self.assertIs(terminal_confirm({"action":"save"},ask=lambda _:answer,show=lambda *a,**k:None),expected)
        def eof(_):raise EOFError()
        self.assertFalse(terminal_confirm({"action":"save"},ask=eof,show=lambda *a,**k:None))
if __name__=="__main__":unittest.main()
