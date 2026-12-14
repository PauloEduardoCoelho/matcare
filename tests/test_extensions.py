import datetime as dt
import tempfile, unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
import local_app as app
import extension

class Extensions(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.old=app.DB; app.DB=Path(self.tmp.name)/'db.sqlite'; app.init(); self.c=app.connect(); self.day=app.today().isoformat()
        self.p=app.save(self.c,'patients',dict(name='Paciente teste',phone='21999999999',email='',birth='',last_visit='',recall='',notes='',contact_allowed=1,recall_months=6))
        self.s=app.save(self.c,'stock',dict(name='Resina',unit='g',quantity=10,minimum=2,unit_cost=1000,expiry='',supplier=''))
        self.proc=app.save(self.c,'procedures',dict(name='Restauração',price=30000,base_cost=2000,minutes=30,active=1,materials=[dict(stock_id=self.s,quantity=2)]))
    def tearDown(self): self.c.close(); app.DB=self.old; self.tmp.cleanup()
    def row(self,t,i): return dict(self.c.execute('SELECT * FROM '+t+' WHERE id=?',(i,)).fetchone())
    def ap(self,**kw): return app.save(self.c,'appointments',dict(patient_id=self.p,procedure_id=self.proc,day=self.day,start='09:00',minutes=30,price=30000,base_cost=2000,status='scheduled',notes='')|kw)
    def test_consumption_correction(self):
        a=self.ap(); self.assertEqual(self.row('appointments',a)['cost'],4000); self.assertEqual(self.row('stock',self.s)['quantity'],10)
        app.save(self.c,'appointments',dict(status='completed',materials=[dict(stock_id=self.s,quantity=3)]),a)
        self.assertEqual(self.row('stock',self.s)['quantity'],7); self.assertEqual(self.row('appointments',a)['cost'],5000)
        self.assertEqual(app.month_summary(self.c,self.day[:7])['direct_cost'],5000)
        app.save(self.c,'appointments',dict(materials=[dict(stock_id=self.s,quantity=3)]),a); self.assertEqual(self.row('stock',self.s)['quantity'],7)
        app.save(self.c,'appointments',dict(materials=[dict(stock_id=self.s,quantity=1.5)]),a); self.assertEqual(self.row('stock',self.s)['quantity'],8.5); self.assertEqual(self.row('appointments',a)['cost'],3500)
        self.assertEqual(self.row('patients',self.p)['recall'],app.shift_month(app.today(),6).isoformat())
    def test_insufficient_rolls_back(self):
        a=self.ap();
        with self.assertRaises(app.Validation): app.save(self.c,'appointments',dict(status='completed',materials=[dict(stock_id=self.s,quantity=11)]),a)
        self.assertEqual(self.row('appointments',a)['status'],'scheduled'); self.assertEqual(self.row('stock',self.s)['quantity'],10)
    def test_cost_snapshot_and_repricing(self):
        a=self.ap(); app.save(self.c,'stock',{'unit_cost':2000},self.s); self.assertEqual(self.row('procedures',self.proc)['cost'],6000)
        app.save(self.c,'appointments',{'status':'completed'},a); self.assertEqual(self.row('appointments',a)['cost'],4000)
    def test_contact_consent_and_dedup(self):
        a=self.ap(day=(app.today()+dt.timedelta(days=1)).isoformat()); events=extension.contacts(self.c); self.assertEqual({e['kind'] for e in events},{'confirm','reminder'})
        k=events[0]['key']; extension.contact_action(self.c,{'key':k,'mode':'manual'},app.Validation)
        self.assertNotIn(k,[e['key'] for e in extension.contacts(self.c)]); app.save(self.c,'patients',{'contact_allowed':0},self.p); self.assertEqual(extension.contacts(self.c),[])
    def test_cloud_template_mock(self):
        self.ap(); event=next(e for e in extension.contacts(self.c) if e['kind']=='confirm'); response=MagicMock(); response.__enter__.return_value.read.return_value=b'{"messages":[{"id":"mock-id"}]}'
        with patch.dict('os.environ',{'MATCARE_WA_TOKEN':'test','MATCARE_WA_PHONE_ID':'123','MATCARE_WA_VERSION':'v23.0','MATCARE_WA_TEMPLATE_CONFIRM':'confirmacao'}), patch('urllib.request.urlopen',return_value=response) as call:
            extension.contact_action(self.c,{'key':event['key'],'mode':'cloud'},app.Validation); self.assertIn(b'confirmacao',call.call_args.args[0].data)
        self.assertEqual(extension.allrows(self.c,'contact_log')[0]['status'],'accepted_api')
    def test_fiscal_per_payment(self):
        a=self.ap(status='completed'); c=app.save(self.c,'cash',dict(day=self.day,direction='in',amount=10000,description='Parcela',method='Pix',appointment_id=a)); extension.fiscal_action(self.c,dict(kind='receita_saude',source_id=c),app.Validation); extension.fiscal_action(self.c,dict(kind='nfse',source_id=a),app.Validation)
        docs=extension.allrows(self.c,'fiscal_documents'); self.assertEqual([x['amount'] for x in docs],[10000,30000]); extension.fiscal_action(self.c,dict(action='issued',id=docs[0]['id'],number='DEMO'),app.Validation); self.assertEqual(self.row('fiscal_documents',docs[0]['id'])['status'],'issued')
        with self.assertRaises(app.Validation): app.save(self.c,'cash',{'amount':500},c)
if __name__=='__main__': unittest.main()
