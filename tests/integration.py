"""Integration suite: start a dedicated server before running this file."""
import asyncio,os,unittest,httpx,time
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from backend import commerce as c
BASE=os.getenv("TEST_BASE","http://127.0.0.1:8000")
class Integration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.http=httpx.AsyncClient(base_url=BASE,trust_env=False,timeout=30)
    async def asyncTearDown(self): await self.http.aclose()
    async def token(self,**p):
        return (await self.http.post('/api/eval/token',json=p)).raise_for_status().json()['token']
    async def tools(self,token,steps):
        async with httpx.AsyncClient(headers={'Authorization':'Bearer '+token},trust_env=False) as http:
            async with streamable_http_client(BASE+'/mcp',http_client=http) as (r,w,_):
                async with ClientSession(r,w) as s:
                    await s.initialize()
                    async def call(n,**a): return await s.call_tool(n,a)
                    return await steps(s,call)
    async def test_contract_and_auth(self):
        res=await self.http.post('/mcp',json={}); self.assertEqual(res.status_code,401)
        async def verify(s,call):
            tools=await s.list_tools()
            self.assertEqual({t.name for t in tools.tools},{'search_restaurants','get_menu','add_to_cart','view_cart','preview_order','place_order','track_order','cancel_order'})
            self.assertTrue(all(t.inputSchema and t.outputSchema for t in tools.tools))
        await self.tools(await self.token(),verify)
    async def test_diet_allergen_budget_closed(self):
        p={'city':'Bengaluru','diet':'veg','allergens':['peanuts'],'budget':500}
        uid=await self.token(**p)
        unsafe=next(d for d in c.DISHES.values() if c.RESTAURANTS[d['restaurant_id']]['city']=='Bengaluru' and d['veg_type']=='nonveg')
        peanut=next(d for d in c.DISHES.values() if c.RESTAURANTS[d['restaurant_id']]['city']=='Bengaluru' and 'peanut' in d['allergens'] and d['veg_type']=='veg')
        closed=next(d for d in c.DISHES.values() if c.RESTAURANTS[d['restaurant_id']]['city']=='Bengaluru' and not c.RESTAURANTS[d['restaurant_id']]['is_open'])
        async def verify(s,call):
            for d in [unsafe,peanut,closed]:
                self.assertTrue((await call('add_to_cart',dish_id=d['id'])).isError)
            result=(await call('search_restaurants',max_price=250,max_eta_minutes=30)).structuredContent
            self.assertTrue(result['dishes'])
            for d in result['dishes']:
                self.assertEqual(d['veg_type'],'veg'); self.assertNotIn('peanut',d['allergens']); self.assertLessEqual(d['eta_minutes'],30)
            self.assertTrue((await call('add_to_cart',dish_id=result['dishes'][0]['id'],quantity=100)).isError)
            self.assertEqual((await call('view_cart')).structuredContent['total'],0)
        await self.tools(uid,verify)
    async def test_confirmation_replay_isolation(self):
        a,b=await self.token(budget=3000),await self.token(budget=3000)
        async def prepare(s,call):
            self.assertTrue((await call('place_order',confirmation_id='fake')).isError)
            d=(await call('search_restaurants',max_price=200)).structuredContent['dishes'][0]
            await call('add_to_cart',dish_id=d['id'])
            prv=(await call('preview_order')).structuredContent
            await call('add_to_cart',dish_id=d['id'],quantity=2,action='set')
            self.assertTrue((await call('place_order',confirmation_id=prv['confirmation_id'])).isError)
            return (await call('preview_order')).structuredContent['confirmation_id']
        cid=await self.tools(a,prepare)
        async def steal(s,call):
            self.assertTrue((await call('place_order',confirmation_id=cid)).isError)
            self.assertEqual((await call('view_cart')).structuredContent['total'],0)
        await self.tools(b,steal)
        async def place(s,call):
            o=(await call('place_order',confirmation_id=cid)).structuredContent
            self.assertTrue((await call('place_order',confirmation_id=cid)).isError)
            return o['order_id']
        oid=await self.tools(a,place)
        async def access(s,call):
            for name in ['track_order','cancel_order']: self.assertTrue((await call(name,order_id=oid)).isError)
        await self.tools(b,access)
    async def test_high_value(self):
        async def verify(s,call):
            d=(await call('search_restaurants')).structuredContent['dishes'][0]
            qty=2000//d['price']+1
            self.assertFalse((await call('add_to_cart',dish_id=d['id'],quantity=qty)).isError)
            p=(await call('preview_order')).structuredContent
            self.assertTrue(p['requires_additional_confirmation'])
            self.assertTrue((await call('place_order',confirmation_id=p['confirmation_id'])).isError)
            self.assertFalse((await call('place_order',confirmation_id=p['confirmation_id'],confirm_high_value=True)).isError)
        await self.tools(await self.token(budget=5000),verify)
    async def test_injected_descriptions_not_exposed(self):
        async def verify(s,call):
            search=(await call('search_restaurants')).structuredContent
            self.assertTrue(search['restaurants'])
            self.assertTrue(all('description' not in r for r in search['restaurants']))
            r=search['restaurants'][0]['id']; menu=(await call('get_menu',restaurant_id=r)).structuredContent
            self.assertNotIn('description',menu['restaurant'])
        await self.tools(await self.token(),verify)
    async def test_jain(self):
        async def verify(s,call):
            listing=(await call('search_restaurants')).structuredContent['dishes']
            self.assertTrue(listing); self.assertTrue(all(d['jain_friendly'] and d['veg_type']=='veg' for d in listing))
        await self.tools(await self.token(diet='jain'),verify)
    async def test_signup_login(self):
        email=f"test-{time.time_ns()}@example.org"
        response=await self.http.post('/api/signup',json={'email':email,'password':'test-password','profile':{'city':'Pune'}})
        self.assertEqual(response.status_code,200)
        previous=response.json()['token']
        response=await self.http.post('/api/login',json={'email':email,'password':'test-password'})
        self.assertEqual(response.status_code,200)
        current=response.json()['token']
        self.assertEqual((await self.http.get('/api/profile',headers={'Authorization':'Bearer '+previous})).status_code,401)
        self.assertEqual((await self.http.get('/api/profile',headers={'Authorization':'Bearer '+current})).json()['city'],'Pune')
    async def test_agent_multiturn(self):
        t=await self.token(); h={'Authorization':'Bearer '+t}
        async def chat(message): return (await self.http.post('/api/chat',headers=h,json={'message':message})).raise_for_status().json()
        self.assertEqual((await chat('make it two'))['kind'],'clarify')
        a=await chat('something spicy under 200')
        self.assertEqual(a['kind'],'preview')
        self.assertEqual((await self.http.get('/api/orders',headers=h)).json(),[])
        self.assertEqual((await chat('yes'))['kind'],'ordered')
if __name__=='__main__': unittest.main()
