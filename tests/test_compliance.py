import tempfile, unittest, datetime as dt
from pathlib import Path
import local_app as app
import compliance
class ComplianceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.old=app.DB; app.DB=Path(self.tmp.name)/'test.sqlite3'; app.init(); self.c=app.connect(); self.day=app.today().isoformat()
    def tearDown(self): self.c.close(); app.DB=self.old; self.tmp.cleanup()
    def act(self,**p): return compliance.action(self.c,p,app)
    def create(self,amount=10000):
        self.act(action='save',title='Anuidade CRO',kind='annual',scope='pf',due=self.day,amount=amount,reminder=30,notes='',reference=''); return compliance.state(self.c)['obligations'][-1]['id']
    def test_financial_and_settlement(self):
        i=self.create(); self.assertEqual(app.month_summary(self.c,self.day[:7])['obligations'],10000)
        self.act(action='settle',id=i,day=self.day,method='Pix',reference='123'); self.assertEqual(app.month_summary(self.c,self.day[:7])['cash_out'],10000)
        o=compliance.state(self.c)['obligations'][0]; self.assertEqual(o['reference'],'123')
        with self.assertRaises(app.Validation): self.act(action='settle',id=i,day=self.day)
        with self.assertRaises(app.Validation): app.save(self.c,'cash',{'amount':1},o['cash_id'])
        with self.assertRaises(app.Validation): app.delete(self.c,'cash',o['cash_id'])
        self.act(action='reopen',id=i); self.assertEqual(app.month_summary(self.c,self.day[:7])['cash_out'],0); self.assertEqual(app.month_summary(self.c,self.day[:7])['obligations'],10000)
    def test_free_document(self):
        i=self.create(0); self.act(action='settle',id=i,day=self.day); self.assertEqual(len(app.rows(self.c,'cash')),0)
    def test_profile(self):
        self.act(action='profile',uf='RJ',registration='12345',company_registration='',verified=self.day); self.assertEqual(compliance.state(self.c)['professional']['registration'],'12345')
        with self.assertRaises(app.Validation): self.act(action='profile',uf='XX')
    def test_future_and_invalid(self):
        i=self.create(); tomorrow=(app.today()+dt.timedelta(days=1)).isoformat()
        with self.assertRaises(app.Validation): self.act(action='settle',id=i,day=tomorrow)
        with self.assertRaises(app.Validation): self.act(action='delete',id=999)
        with self.assertRaises(app.Validation): self.act(action='save',title='x',kind='annual',scope='pf',due=self.day,amount=1,reminder=366)
