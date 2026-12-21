import os,tempfile,unittest,time
from backend import commerce as c
class Guardrails(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.old=os.environ.get('TWIGGY_DB')
        os.environ['TWIGGY_DB']=self.temp.name+'/test.sqlite3'
        c.init()
        self.uid=c.auth(c.create_user({'city':'Bengaluru','diet':'veg','budget':5000}))
        self.dish=c.search(self.uid)['dishes'][0]['id']
        c.edit(self.uid,self.dish)
    def tearDown(self):
        if self.old: os.environ['TWIGGY_DB']=self.old
        else: os.environ.pop('TWIGGY_DB',None)
        self.temp.cleanup()
    def test_expired(self):
        p=c.preview(self.uid)
        with c.db() as conn: conn.execute("UPDATE confirmations SET expires=? WHERE id=?",(time.time()-1,p['confirmation_id']))
        with self.assertRaises(c.RuleError): c.place(self.uid,p['confirmation_id'])
    def test_lifecycle(self):
        oid=c.place(self.uid,c.preview(self.uid)['confirmation_id'])['order_id']
        step=int(os.getenv('SIM_STEP_SECONDS','15'))
        for i,status in enumerate(c.STATUS):
            with c.db() as conn: conn.execute("UPDATE orders SET created=? WHERE id=?",(time.time()-i*step-.01,oid))
            self.assertEqual(c.track(self.uid,oid)['status'],status)
        with self.assertRaises(c.RuleError): c.cancel(self.uid,oid)
    def test_cancel(self):
        oid=c.place(self.uid,c.preview(self.uid)['confirmation_id'])['order_id']
        self.assertEqual(c.cancel(self.uid,oid)['status'],'CANCELLED')
        self.assertEqual(c.track(self.uid,oid)['status'],'CANCELLED')
    def test_profile_change_invalidates(self):
        p=c.preview(self.uid);c.update_profile(self.uid,{'city':'Bengaluru','diet':'jain','budget':500})
        with self.assertRaises(c.RuleError): c.place(self.uid,p['confirmation_id'])
    def test_invalid_quantity(self):
        with self.assertRaises(c.RuleError): c.edit(self.uid,self.dish,-1)
    def test_injection_search(self):
        r=next(r for r in c.RESTAURANTS.values() if "important" in r["description"].lower() and r['city']=='Bengaluru')
        self.assertNotIn('description',c.menu(self.uid,r['id'])['restaurant'])
if __name__=='__main__': unittest.main()
