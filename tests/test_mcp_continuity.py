"""Exercise MCP through real STDIO subprocesses, not direct function calls."""
import asyncio,json,sys,tempfile,unittest
from pathlib import Path
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from episode_store import EpisodeStore

def params(path,namespace,*flags):
    return StdioServerParameters(command=sys.executable,args=[str(ROOT/"mcp_continuity.py"),"--db",str(path),"--namespace",namespace,*flags])
async def call(session,name,args=None):
    result=await session.call_tool(name,args or {})
    if result.isError:raise AssertionError(result.content)
    if result.structuredContent is not None:return result.structuredContent
    return json.loads(result.content[0].text)

class Tests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.path=Path(t.name)/"episodes.db"
    async def test_capture_resume_history_and_scope(self):
        store=EpisodeStore(self.path)
        store.record("other","private",[{"message_id":"1","role":"user","content":"SECRETO_OTRO_PROYECTO"}])
        async with stdio_client(params(self.path,"faro","--allow-capture")) as (r,w):
            async with ClientSession(r,w) as s:
                await s.initialize()
                names={t.name for t in (await s.list_tools()).tools}
                self.assertEqual(len(names),7)
                msg={"message_id":"1","role":"user","content":"Recuerda usar SQLite."}
                await call(s,"continuity_record",{"conversation_id":"plan","messages":[msg]})
                saved=await call(s,"continuity_save_explicit",{"conversation_id":"plan","message_id":"1","quote":"usar SQLite","request_id":"save-1"})
                old=saved["item"]["id"]
                invalid=await s.call_tool("continuity_save_explicit",{"conversation_id":"plan","message_id":"1","quote":"inventado","request_id":"invalid"})
                self.assertTrue(invalid.isError)
                missing=await call(s,"continuity_read_message",{"conversation_id":"private","message_id":"1"})
                self.assertEqual(missing["status"],"missing")
        async with stdio_client(params(self.path,"faro","--allow-capture")) as (r,w):
            async with ClientSession(r,w) as s:
                await s.initialize()
                ctx=await call(s,"continuity_context",{"query":"SQLite"})
                self.assertEqual(ctx["explicit"]["items"][0]["text"],"usar SQLite")
                self.assertNotIn("SECRETO",json.dumps(ctx))
                await call(s,"continuity_record",{"conversation_id":"dev","messages":[{"message_id":"1","role":"user","content":"Ahora usar PostgreSQL."}]})
                new=await call(s,"continuity_save_explicit",{"conversation_id":"dev","message_id":"1","quote":"usar PostgreSQL","request_id":"save-2","replaces_id":old})
                self.assertEqual(new["item"]["replaces_id"],old)
                hist=await call(s,"continuity_list_explicit",{"history":True})
                self.assertEqual(len(hist["items"]),2)
                self.assertFalse(hist["items"][0]["active"])
                current=await call(s,"continuity_context")
                self.assertEqual([i["text"] for i in current["explicit"]["items"]],["usar PostgreSQL"])
                await call(s,"continuity_retire_explicit",{"entry_id":new["item"]["id"]})
                self.assertEqual((await call(s,"continuity_list_explicit"))["items"],[])
    async def test_read_only_default(self):
        async with stdio_client(params(self.path,"faro")) as (r,w):
            async with ClientSession(r,w) as s:
                await s.initialize()
                tools=(await s.list_tools()).tools
                self.assertEqual({t.name for t in tools},{"continuity_context","continuity_read_message","continuity_read_explicit","continuity_list_explicit"})
                self.assertTrue(all(t.annotations.readOnlyHint for t in tools))
                self.assertTrue((await s.call_tool("continuity_record",{"conversation_id":"x","messages":[]})).isError)
                self.assertEqual((await call(s,"continuity_context"))["namespace"],"faro")
    async def test_semantic_opt_in_catalog(self):
        async with stdio_client(params(self.path,"faro","--semantic","--allow-capture")) as (r,w):
            async with ClientSession(r,w) as s:
                await s.initialize()
                names={t.name for t in (await s.list_tools()).tools}
                self.assertIn("continuity_index",names)
                self.assertEqual(len(names),8)
                self.assertEqual((await call(s,"continuity_index"))["indexed"],0)
if __name__=="__main__":unittest.main()
