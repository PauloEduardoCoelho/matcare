import datetime as dt
import tempfile
import unittest
from pathlib import Path
import local_app as app

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.old=app.DB; app.DB=Path(self.tmp.name)/'test.sqlite3'; app.init(); self.c=app.connect()
        self.p=app.save(self.c,'patients',dict(name='Teste',phone='',email='',birth='',last_visit='',recall='',notes=''))
        self.proc=app.save(self.c,'procedures',dict(name='Limpeza',price=20000,cost=4000,minutes=30,active=1))
        self.day=app.today().isoformat(); self.month=self.day[:7]
    def tearDown(self): self.c.close(); app.DB=self.old; self.tmp.cleanup()
    def appointment(self, **kw):
        return app.save(self.c,'appointments',dict(patient_id=self.p,procedure_id=self.proc,day=self.day,start='09:00',minutes=30,price=20000,cost=4000,status='completed',notes='')|kw)
    def test_recurrence(self):
        e=dict(start='2024-01-31',end='2024-03-31',frequency='monthly')
        self.assertEqual(app.occurrences(e,dt.date(2024,2,1),dt.date(2024,3,31)),['2024-02-29','2024-03-31'])
        e=dict(start='2025-01-01',end='2025-01-15',frequency='weekly')
        self.assertEqual(app.occurrences(e,dt.date(2025,1,1),dt.date(2025,1,31)),['2025-01-01','2025-01-08','2025-01-15'])
    def test_financial_separation(self):
        a=self.appointment(); app.save(self.c,'expenses',dict(name='Aluguel',category='Estrutura',kind='fixed',amount=30000,frequency='monthly',start=self.month+'-01',end='',notes=''))
        app.save(self.c,'cash',dict(day=self.day,direction='in',amount=10000,description='Parcela',method='Pix',appointment_id=a))
        s=app.month_summary(self.c,self.month)
        self.assertEqual((s['revenue'],s['direct_cost'],s['margin'],s['result'],s['remaining'],s['cash_in'],s['cash_balance']),(20000,4000,16000,-14000,14000,10000,10000))
    def test_single_chair_and_locked_history(self):
        a=self.appointment()
        with self.assertRaises(app.Validation): self.appointment(start='09:15',status='scheduled')
        self.appointment(start='09:30',status='scheduled')
        self.appointment(start='09:15',status='cancelled')
        with self.assertRaises(app.Validation): app.save(self.c,'appointments',{'price':1},a)
        with self.assertRaises(app.Validation): app.delete(self.c,'appointments',a)
    def test_procedure_price_snapshot(self):
        self.appointment(); app.save(self.c,'procedures',{'price':30000},self.proc)
        self.assertEqual(app.month_summary(self.c,self.month)['revenue'],20000)
    def test_break_even(self):
        self.appointment(); app.save(self.c,'expenses',dict(name='Taxa',category='Estrutura',kind='fixed',amount=15000,frequency='once',start=self.day,end='',notes=''))
        s=app.month_summary(self.c,self.month); self.assertEqual(s['break_day'],self.day); self.assertEqual(s['remaining'],0); self.assertEqual(s['result'],1000)
    def test_password(self):
        h=app.hash_password('strong-password'); self.assertEqual(h,app.hash_password('strong-password',h.split(':')[0])); self.assertNotEqual(h,app.hash_password('other-password',h.split(':')[0]))
if __name__=='__main__': unittest.main()
