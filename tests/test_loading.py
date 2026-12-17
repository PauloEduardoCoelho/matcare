import datetime as dt
import tempfile
import unittest
from pathlib import Path
import app

class LoadingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.old=app.DB
        app.DB=Path(self.tmp.name)/'test.sqlite3'; app.init(); self.c=app.connect()
        app.seed(self.c); self.c.commit()
        self.day=app.today().isoformat(); self.month=self.day[:7]
    def tearDown(self):
        self.c.close(); app.DB=self.old; self.tmp.cleanup()
    def test_dashboard_excludes_history_and_keeps_today(self):
        c=self.c
        c.execute("UPDATE patients SET recall=? WHERE id=1",(self.day,))
        c.execute("INSERT INTO appointments(patient_id,procedure_id,day,start,minutes,price,cost,status) VALUES(1,1,?,'15:00',30,10000,1000,'scheduled')",(self.day,))
        c.execute("INSERT INTO records(patient_id,day,text) VALUES(1,?,'PRIVATE CLINICAL NOTE')",(self.day,))
        c.execute("INSERT INTO patients(name,notes) VALUES('Unrelated patient','PRIVATE PATIENT NOTE')")
        c.execute("INSERT INTO obligations(title,kind,scope,due,amount,reminder) VALUES('CRO','annual','pf',?,10000,30)",(self.day,))
        data=app.dashboard_payload(c,self.month); part=data['state']; full=app.full_state(c)
        self.assertEqual(data['summary'],app.month_summary(c,self.month))
        self.assertEqual({x['id'] for x in part['appointments']},{x['id'] for x in full['appointments'] if x['day']==self.day})
        self.assertNotIn('records',part); self.assertNotIn('contact_log',part); self.assertNotIn('audit',part)
        self.assertTrue(all('notes' not in x for x in part['patients']+part['appointments']))
        self.assertTrue(any(x['recall']==self.day for x in part['patients']))
        self.assertTrue(any(x['due']==self.day for x in part['obligations']))
        self.assertNotIn('password_hash',part['settings'])
        self.assertEqual(full['records'][0]['text'],'PRIVATE CLINICAL NOTE')
    def test_reports_are_independent(self):
        data=app.reports_payload(self.c,self.month)
        self.assertEqual(len(data['forecasts']),6); self.assertEqual(len(data['history']),3)
        self.assertEqual(data['forecasts'][0],app.month_summary(self.c,self.month))
    def test_indexes_added_to_existing_database(self):
        app.init()
        names={x[1] for x in self.c.execute("PRAGMA index_list(appointments)")}
        self.assertIn('matcare_appointments_day',names)

if __name__=='__main__': unittest.main()
