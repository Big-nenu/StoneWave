import json,sys,tempfile,unittest
from pathlib import Path
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from episode_store import EpisodeStore
from llm import Embedder
from unified_memory import UnifiedMemory

async def call(s,name,args=None):
    r=await s.call_tool(name,args or {})
    if r.isError:raise AssertionError(r.content)
    return r.structuredContent if r.structuredContent is not None else json.loads(r.content[0].text)

class Tests(unittest.IsolatedAsyncioTestCase):
    async def test_scoped_stdio(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"facts.db";e=Path(d)/"episodes.db"
            store=EpisodeStore(e)
            store.record("test","one",[{"message_id":"1","role":"user","content":"Manual https://example.org/test"}])
            store.record("other","private",[{"message_id":"1","role":"user","content":"SECRET_OTHER"}])
            params=StdioServerParameters(command=sys.executable,args=[str(ROOT/"mcp_unified.py"),"--facts-db",str(f),"--episodes-db",str(e),"--namespace","test"])
            async with stdio_client(params) as (r,w):
                async with ClientSession(r,w) as s:
                    await s.initialize()
                    tools=(await s.list_tools()).tools
                    self.assertEqual({t.name for t in tools},{"unified_desk","unified_query","unified_locations","unified_read_message","unified_recall","unified_semantic","unified_read_evidence"})
                    self.assertTrue(all(t.annotations.readOnlyHint for t in tools))
                    self.assertEqual((await call(s,"unified_locations"))["conversation:source"],1)
                    desk=await call(s,"unified_desk")
                    self.assertIn("example.org",str(desk));self.assertNotIn("SECRET_OTHER",str(desk))
                    msg=await call(s,"unified_read_message",{"conversation_id":"one","message_id":"1"})
                    self.assertEqual(msg["item"]["links"],["https://example.org/test"])
                    hits=await call(s,"unified_semantic",{"query":"Manual","semantic":False})
                    self.assertIn("example.org",str(hits));self.assertNotIn("SECRET_OTHER",str(hits));self.assertEqual(hits["embedding_calls"],0)
                    ref=hits["evidence"][0]["ref"]
                    source=await call(s,"unified_read_evidence",{"ref":ref})
                    self.assertEqual(source["item"]["content"],"Manual https://example.org/test")
                    missing=await call(s,"unified_read_message",{"conversation_id":"private","message_id":"1"})
                    self.assertEqual(missing["status"],"missing")
    async def test_semantic_only_stdio(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"facts.db";e=Path(d)/"episodes.db"
            EpisodeStore(e).record("test","one",[{"message_id":"1","role":"user","content":"Manual AX-1234"}])
            params=StdioServerParameters(command=sys.executable,args=[str(ROOT/"mcp_unified.py"),"--facts-db",str(f),"--episodes-db",str(e),"--namespace","test","--semantic-only"])
            async with stdio_client(params) as (r,w):
                async with ClientSession(r,w) as s:
                    await s.initialize()
                    self.assertEqual({t.name for t in (await s.list_tools()).tools},{"unified_semantic","unified_read_evidence"})
                    x=await call(s,"unified_semantic",{"query":"AX-1234","semantic":False})
                    self.assertTrue(x["literal_refs"])
                    source=await call(s,"unified_read_evidence",{"ref":x["literal_refs"][0]})
                    self.assertEqual(source["item"]["content"],"Manual AX-1234")
    async def test_desk_priority_stdio(self):
        from episode_explicit import ExplicitMemory
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"facts.db";e=Path(d)/"episodes.db";store=EpisodeStore(e);m=ExplicitMemory(store)
            store.record("test","one",[{"message_id":"1","role":"user","content":"Faro usa SQLite."},{"message_id":"2","role":"user","content":"Faro usa PostgreSQL."}])
            old=m.save("test","one","1","Faro usa SQLite.","old")["item"]["id"]
            new=m.save("test","one","2","Faro usa PostgreSQL.","new",replaces_id=old)["item"]["id"]
            store.record("other","private",[{"message_id":"1","role":"user","content":"SECRET_OTHER"}]);m.save("other","private","1","SECRET_OTHER","secret")
            params=StdioServerParameters(command=sys.executable,args=[str(ROOT/"mcp_unified.py"),"--facts-db",str(f),"--episodes-db",str(e),"--namespace","test","--semantic-only","--desk-priority"])
            async with stdio_client(params) as (r,w):
                async with ClientSession(r,w) as s:
                    await s.initialize();tools=(await s.list_tools()).tools
                    self.assertEqual({t.name for t in tools},{"unified_semantic","unified_read_evidence","unified_start_context"})
                    self.assertTrue(all(t.annotations.readOnlyHint for t in tools))
                    desk=await call(s,"unified_start_context",{"char_budget":600,"limit":3})
                    self.assertEqual([x["ref"] for x in desk["items"]],[f"explicit:{new}"])
                    self.assertEqual(desk["policy"],"hybrid")
                    self.assertNotIn("SQLite",str(desk));self.assertNotIn("SECRET_OTHER",str(desk))
if __name__=="__main__":unittest.main(verbosity=2)
