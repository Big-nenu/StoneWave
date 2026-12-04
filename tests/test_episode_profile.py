import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from episode_store import EpisodeStore
from episode_profile import EpisodeProfile


class Fake:
    model="fixture"
    def __init__(self):
        self.reply=json.dumps({"items":[{"kind":"pending","text":"Falta integrar memoria.",
            "evidence":[{"source":1,"quote":"Falta integrar memoria."}]}]})
    def generate(self,prompt,timeout,format_schema=None):
        return self.reply


class ProfileTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"episodes.db"
        self.store=EpisodeStore(self.path)
        self.generator=Fake()
        self.profile=EpisodeProfile(self.store,self.generator)

    def put(self,ns="project",chat="chat",mid="1",text="Falta integrar memoria."):
        self.store.record(ns,chat,[{"message_id":mid,"role":"user","content":text}])

    def test_source_link_persistence(self):
        self.put()
        result=self.profile.refresh("project")
        self.assertEqual(result["status"],"ok",result)
        self.assertTrue(result["derived"])
        self.assertTrue(result["coverage"]["complete"])
        ev=result["items"][0]["evidence"][0]
        self.assertEqual(ev["role"],"user")
        self.assertEqual(self.store.read(ev["namespace"],ev["conversation_id"],ev["message_id"])["content"],ev["quote"])
        self.assertEqual(EpisodeProfile(EpisodeStore(self.path),self.generator).get("project"),result)

    def test_new_message_marks_profile_stale(self):
        self.put()
        self.assertEqual(self.profile.refresh("project")["status"],"ok")
        self.put(mid="2",text="Ya integramos memoria.")
        self.assertEqual(self.profile.get("project"),{"status":"stale","namespace":"project"})
        self.generator.reply=json.dumps({"items":[{"kind":"state","text":"Memoria integrada.",
            "evidence":[{"source":2,"quote":"Ya integramos memoria."}]}]})
        self.assertEqual(self.profile.refresh("project")["items"][0]["text"],"Memoria integrada.")

    def test_delete_invalidates_snapshot_only_in_scope(self):
        self.put()
        self.put(ns="other")
        self.profile.refresh("project")
        self.profile.refresh("other")
        self.store.delete_conversation("project","chat")
        self.assertEqual(self.profile.get("project")["status"],"missing")
        self.assertEqual(self.profile.get("other")["status"],"ok")

    def test_bad_quote_or_reference_never_published(self):
        self.put()
        for source,quote in [(2,"Falta integrar memoria."),(1,"Ya se termino.")]:
            self.generator.reply=json.dumps({"items":[{"kind":"state","text":"Inventado",
                "evidence":[{"source":source,"quote":quote}]}]})
            self.assertEqual(self.profile.refresh("project")["status"],"error")
            self.assertEqual(self.profile.get("project")["status"],"missing")

    def test_failed_refresh_preserves_valid_same_revision(self):
        self.put()
        old=self.profile.refresh("project")
        self.generator.reply=None
        self.assertEqual(self.profile.refresh("project")["status"],"error")
        self.assertEqual(self.profile.get("project"),old)

    def test_concurrent_update_rejects_old_generation(self):
        self.put()
        def generate(prompt,timeout,format_schema=None):
            self.put(mid="2",text="Actualizacion")
            return self.generator.reply
        self.generator.generate=generate
        self.assertEqual(self.profile.refresh("project")["status"],"changed")
        self.assertEqual(self.profile.get("project")["status"],"missing")

    def test_bounded_coverage_and_empty(self):
        self.assertEqual(self.profile.refresh("project")["status"],"empty")
        for i in range(33):
            self.put(mid=str(i),text="X"*2000)
        self.generator.reply='{"items":[]}'
        result=self.profile.refresh("project")
        self.assertEqual(result["status"],"ok")
        self.assertEqual(result["coverage"]["total_messages"],33)
        self.assertLess(result["coverage"]["included_messages"],33)
        self.assertGreater(result["coverage"]["truncated_messages"],0)
        self.assertFalse(result["coverage"]["complete"])


if __name__=="__main__":
    unittest.main()
