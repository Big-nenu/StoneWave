import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from episode_store import EpisodeStore
from continuity_capture import CaptureSession

class Fake:
    def __init__(self,answer="Respuesta exacta",fail=False):
        self.answer=answer;self.fail=fail;self.calls=[]
    def run(self,prompt):
        self.calls.append(prompt)
        if self.fail:raise RuntimeError("Model failed")
        return self.answer

class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.path=Path(t.name)/"episodes.db"
        self.store=EpisodeStore(self.path)
        self.agent=Fake()
        self.session=CaptureSession(self.store,"faro",self.agent,"chat")
    def test_verbatim_capture_and_restart(self):
        r=self.session.respond("  Mensaje exacto \nsegunda línea  ",turn_id="t1")
        self.assertEqual(r["status"],"stored")
        store=EpisodeStore(self.path)
        self.assertEqual(store.read("faro","chat","t1:user")["content"],"  Mensaje exacto \nsegunda línea  ")
        self.assertEqual(store.read("faro","chat","t1:assistant")["content"],self.agent.answer)
        self.assertEqual(len(store.recent("faro")),2)
    def test_retry_no_replay(self):
        self.session.respond("hola",turn_id="t1")
        with self.assertRaises(ValueError):self.session.respond("hola",turn_id="t1")
        self.assertEqual(self.agent.calls,["hola"])
        self.assertEqual(len(self.store.recent("faro")),2)
    def test_conflicting_turn_id(self):
        self.session.respond("hola",turn_id="t1")
        with self.assertRaises(ValueError):self.session.respond("adios",turn_id="t1")
        self.assertEqual(self.agent.calls,["hola"])
    def test_failure_only_input(self):
        self.agent.fail=True
        with self.assertRaises(RuntimeError):self.session.respond("mensaje",turn_id="t1")
        self.assertIsNotNone(self.store.read("faro","chat","t1:user"))
        self.assertIsNone(self.store.read("faro","chat","t1:assistant"))
    def test_invalid_answer(self):
        self.agent.answer=""
        r=self.session.respond("mensaje",turn_id="t1")
        self.assertEqual(r["status"],"answer_not_recorded")
        self.assertIsNone(self.store.read("faro","chat","t1:assistant"))
    def test_namespace_and_conversations(self):
        self.session.respond("dato Faro",turn_id="t1")
        new=CaptureSession(self.store,"other",Fake(),"chat")
        new.respond("dato otro",turn_id="t1")
        self.assertEqual(self.store.read("faro","chat","t1:user")["content"],"dato Faro")
        self.assertEqual(self.store.read("other","chat","t1:user")["content"],"dato otro")
        another=CaptureSession(self.store,"faro",Fake())
        self.assertNotEqual(another.conversation_id,self.session.conversation_id)
if __name__=="__main__":unittest.main()
