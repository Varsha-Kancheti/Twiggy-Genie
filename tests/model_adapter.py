"""Mock provider tests: validate request contract and privacy without paid credentials."""
import json,os,unittest
from types import SimpleNamespace
from unittest.mock import patch
import httpx
from backend.agent import llm_search,model_config
TOOL=SimpleNamespace(name="search_restaurants",description="Search safe dishes",inputSchema={"type":"object","properties":{"query":{"type":"string"}}})
class ModelAdapter(unittest.IsolatedAsyncioTestCase):
    async def test_groq_gpt_oss_tool_call(self):
        with patch.dict(os.environ,{"AI_PROVIDER":"groq","GROQ_API_KEY":"unit-test-only","GROQ_MODEL":"openai/gpt-oss-20b"},clear=True):
            def handler(request):
                self.assertEqual(str(request.url),"https://api.groq.com/openai/v1/chat/completions")
                body=json.loads(request.content)
                self.assertEqual(body["model"],"openai/gpt-oss-20b")
                self.assertEqual([x["function"]["name"] for x in body["tools"]],["search_restaurants"])
                self.assertNotIn("Private exact address",json.dumps(body))
                return httpx.Response(200,json={"choices":[{"message":{"tool_calls":[{"function":{"name":"search_restaurants","arguments":json.dumps({"query":"dosa","confirmation_id":"invalid","quantity":2})}}]}}],"usage":{"total_tokens":123}})
            args,tokens=await llm_search("something comforting",{"diet":"veg","allergens":["peanut"],"city":"Chennai","budget":300,"address":"Private exact address"},[TOOL],httpx.MockTransport(handler))
            self.assertEqual(args,{"query":"dosa","quantity":2})
            self.assertEqual(tokens,123)
    async def test_openai_provider(self):
        with patch.dict(os.environ,{"AI_PROVIDER":"openai","OPENAI_API_KEY":"unit-test-only"},clear=True):
            def handler(request):
                self.assertEqual(str(request.url),"https://api.openai.com/v1/chat/completions")
                return httpx.Response(200,json={"choices":[{"message":{"tool_calls":[]}}],"usage":{"total_tokens":20}})
            self.assertEqual(await llm_search("ambiguous",{},[TOOL],httpx.MockTransport(handler)),({},20))
    async def test_offline(self):
        with patch.dict(os.environ,{},clear=True):
            self.assertEqual(model_config()[0],"groq")
            self.assertEqual(await llm_search("food",{},[TOOL]),({},0))
    async def test_auth_failure_not_silenced_by_adapter(self):
        with patch.dict(os.environ,{"GROQ_API_KEY":"unit-test-only"},clear=True):
            with self.assertRaises(httpx.HTTPStatusError):
                await llm_search("food",{},[TOOL],httpx.MockTransport(lambda _:httpx.Response(401,json={"error":"unauthorized"})))
if __name__=="__main__":unittest.main()
