"""HTTP tests of the Vercel endpoint and credential rotation.
Set MATCARE_TEST_POSTGRES_URL to additionally run the tests against PostgreSQL.
The PG tests create/drop only a unique schema with a randomized name.
"""
import http.client
import json
import os
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode
import app
import pgstore

PG_URL=os.getenv('MATCARE_TEST_POSTGRES_URL','')
HOST='matcare-test.vercel.app'
PASSWORD='strong-test-only-password'

class OnlineTests(unittest.TestCase):
    postgres=False
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=Path(self.tmp.name)/'matcare.sqlite3'
        self.schema='matcare_test_'+uuid.uuid4().hex[:16]
        self.addCleanup(self.tmp.cleanup)
        self.env=patch.dict(os.environ,{
            'MATCARE_PUBLIC_ORIGINS':'https://'+HOST,
            'MATCARE_ACCESS_PASSWORD':PASSWORD,
            'MATCARE_DEMO':'1',
            'MATCARE_DB_SCHEMA':self.schema,
            'DATABASE_URL':PG_URL if self.postgres else 'postgresql://dummy/test',
        })
        self.env.start(); self.addCleanup(self.env.stop)
        self.config=patch.multiple(app,DB=self.db,CLOUD=True,_ready=False)
        self.config.start(); self.addCleanup(self.config.stop)
        if not self.postgres:
            # Exercise the exact cloud HTTP/auth code with an isolated local DB;
            # PostgreSQL integration is tested separately when a server is available.
            def sqlconnect(readonly=False):
                import sqlite3
                c=sqlite3.connect(self.db,timeout=10,factory=app.ManagedConnection)
                c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); return c
            self.adapter=patch.object(app,'connect',sqlconnect)
            self.adapter.start(); self.addCleanup(self.adapter.stop)
            with app.connect() as c: app.install_schema(c); app.seed(c)
            app._ready=True
        else:
            self.addCleanup(self.drop_schema)
        self.start()
        self.addCleanup(self.stop)
    def drop_schema(self):
        import psycopg2
        with psycopg2.connect(PG_URL) as c:
            with c.cursor() as cur: cur.execute('DROP SCHEMA IF EXISTS "'+self.schema+'" CASCADE')
    def start(self):
        self.server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True); self.thread.start()
    def stop(self):
        if hasattr(self,'server'):
            self.server.shutdown(); self.server.server_close(); self.thread.join(); del self.server
    def request(self,route,method='GET',payload=None,cookie='',csrf='',origin='https://'+HOST,host=HOST,**query):
        c=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=20)
        headers={'Host':host,'Origin':origin,'Cookie':cookie,'X-CSRF-Token':csrf,'Content-Type':'application/json'}
        c.request(method,'/api/matcare?'+urlencode({'route':route,**query}),body=json.dumps(payload) if payload is not None else None,headers=headers)
        res=c.getresponse(); data=json.loads(res.read()); status=res.status; raw=res.getheader('Set-Cookie'); c.close()
        return status,data,raw
    def login(self,password=PASSWORD):
        status,body,raw=self.request('login','POST',{'password':password})
        self.assertEqual(status,200,body)
        self.assertIn('Secure',raw); self.assertIn('HttpOnly',raw)
        return raw.split(';')[0],body['csrf']
    def test_remote_access_and_persistence(self):
        self.assertEqual(self.request('session')[1]['configured'],True)
        self.assertEqual(self.request('dashboard')[0],401)
        self.assertEqual(self.request('setup','POST',{'password':'other-password'})[0],403)
        self.assertEqual(self.request('login','POST',{'password':'wrong'})[0],401)
        cookie,csrf=self.login()
        self.assertEqual(self.request('dashboard',cookie=cookie)[0],200)
        patient={'name':'Paciente de teste novo','phone':'','email':'','birth':'','last_visit':'','recall':'','notes':''}
        self.assertEqual(self.request('patients','POST',patient,cookie,'bad')[0],403)
        self.assertEqual(self.request('patients','POST',patient,cookie,csrf,origin='https://untrusted.example')[0],403)
        self.assertEqual(self.request('patients','POST',patient,cookie,csrf)[0],201)
        self.stop()
        if self.postgres: app._ready=False
        self.start()
        self.assertEqual(self.request('session',cookie=cookie)[1]['authenticated'],True)
        self.assertTrue(any(p['name']==patient['name'] for p in self.request('patients',cookie=cookie)[1]))
        # Changing the environment password invalidates the old session and keeps the data.
        os.environ['MATCARE_ACCESS_PASSWORD']='another-configuration-password'
        self.assertFalse(self.request('session',cookie=cookie)[1]['authenticated'])
        self.assertEqual(self.request('login','POST',{'password':PASSWORD})[0],401)
        cookie,csrf=self.login('another-configuration-password')
        self.assertTrue(any(p['name']==patient['name'] for p in self.request('patients',cookie=cookie)[1]))
        self.assertEqual(self.request('logout','POST',{},cookie,csrf)[0],200)
        self.assertEqual(self.request('dashboard',cookie=cookie)[0],401)
    def test_wrong_host(self):
        self.assertEqual(self.request('session',host='untrusted.example')[0],403)
    def test_rate_limit(self):
        if self.postgres: app.cloud_init()
        with app.connect() as c:
            import time
            c.execute('INSERT INTO login_gate VALUES(1,?,10)',(time.time(),))
        self.assertEqual(self.request('login','POST',{'password':'wrong'})[0],429)
    def test_dashboard_reports_write_and_export(self):
        cookie,csrf=self.login()
        status,d,_=self.request('workspace',cookie=cookie)
        self.assertEqual(status,200,d)
        today=d['state']['today']; month=today[:7]
        def put(route,payload,method='POST',expect=201):
            status,body,_=self.request(route,method,payload,cookie,csrf)
            self.assertEqual(status,expect,body); return body
        stock=put('stock',{'name':'Insumo de teste','unit':'un','quantity':10,'minimum':1,'unit_cost':100,'expiry':'','supplier':''})['id']
        patient=put('patients',{'name':'Paciente teste B','phone':'','email':'','birth':'','last_visit':'','recall':'','notes':''})['id']
        proc=put('procedures',{'name':'Procedimento teste','price':25000,'cost':0,'base_cost':0,'minutes':30,'active':1,'materials':[{'stock_id':stock,'quantity':2}]})['id']
        appt=put('appointments',{'patient_id':patient,'procedure_id':proc,'day':today,'start':'23:00','minutes':30,'price':25000,'cost':200,'base_cost':0,'status':'completed','notes':'','materials':[{'stock_id':stock,'quantity':3}]})['id']
        data=self.request('workspace',cookie=cookie,month=month)[1]
        self.assertEqual(next(x['quantity'] for x in data['state']['stock'] if x['id']==stock),7)
        put('expenses',{'name':'Despesa teste','category':'Teste','kind':'fixed','amount':50000,'frequency':'monthly','start':today,'end':'','notes':''})
        put('cash',{'day':today,'direction':'in','amount':25000,'description':'Teste','method':'Pix','appointment_id':appt})
        put('compliance',{'action':'save','title':'CRO teste','kind':'annual','scope':'pf','due':today,'amount':30000,'reminder':10,'notes':'','reference':''},expect=200)
        st,reports,_=self.request('reports',cookie=cookie,month=month)
        self.assertEqual(st,200,reports); self.assertEqual(len(reports['forecasts']),6)
        st,snapshot,_=self.request('backup',cookie=cookie)
        self.assertEqual(st,200); self.assertNotIn('sessions',snapshot); self.assertNotIn('password_hash',snapshot['settings'])
    def test_password_required(self):
        os.environ['MATCARE_ACCESS_PASSWORD']=''
        self.assertEqual(self.request('session')[0],503)

@unittest.skipUnless(PG_URL,'MATCARE_TEST_POSTGRES_URL não configurada')
class PostgresOnlineTests(OnlineTests):
    postgres=True

class SQLAdapterTests(unittest.TestCase):
    def test_postgres_sql(self):
        s=pgstore.sql_translate("CREATE TABLE IF NOT EXISTS expenses(id INTEGER PRIMARY KEY, start TEXT, end TEXT, amount INTEGER, quantity REAL)",ddl=True)
        self.assertIn('GENERATED BY DEFAULT AS IDENTITY',s)
        self.assertIn('"start" TEXT, "end" TEXT',s)
        self.assertIn('amount BIGINT, quantity DOUBLE PRECISION',s)
        self.assertIn('ON CONFLICT DO NOTHING',pgstore.sql_translate('INSERT OR IGNORE INTO settings(id) VALUES(1)',ddl=True))
        self.assertIn('ON CONFLICT (id) DO UPDATE',pgstore.sql_translate('INSERT OR REPLACE INTO login_gate VALUES(1,?,1)'))
        self.assertEqual(pgstore.sql_translate('SELECT SUM(CASE WHEN amount>0 THEN amount ELSE 0 END) FROM cash WHERE day=?'),'SELECT SUM(CASE WHEN amount>0 THEN amount ELSE 0 END) FROM cash WHERE day=%s')
        with self.assertRaises(ValueError): pgstore.checked_schema('public')
        with self.assertRaises(ValueError): pgstore.checked_schema('x;drop schema y')

if __name__=='__main__': unittest.main()
