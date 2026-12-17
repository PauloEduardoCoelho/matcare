"""Matcare — local, single-practitioner practice management application."""
import argparse, calendar, datetime as dt, hashlib, hmac, json, os, re, secrets, sqlite3, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import extension, compliance, pgstore
from zoneinfo import ZoneInfo
from urllib.parse import urlparse, parse_qs

ROOT=Path(__file__).resolve().parent
DB=Path(os.environ.get('MATCARE_DB', ROOT/'data'/'matcare.sqlite3'))
SESSION_TTL=12*3600
CLOUD=os.getenv('VERCEL')=='1' or os.getenv('MATCARE_CLOUD')=='1'
_ready=False
_ready_lock=threading.Lock()

def allowed_origins():
    origins={x.strip().rstrip('/') for x in os.getenv('MATCARE_PUBLIC_ORIGINS','').split(',') if x.strip()}
    if origins: return origins
    # Restrict default access to the stable production domain, not old deployment URLs.
    domain=(os.getenv('VERCEL_PROJECT_PRODUCTION_URL') or os.getenv('VERCEL_URL') or '').strip()
    return {'https://'+domain} if domain else set()

def access_password(): return os.getenv('MATCARE_ACCESS_PASSWORD','')
def database_url():
    return next((os.getenv(k) for k in ('DATABASE_URL','POSTGRES_URL','DATABASE_URL_UNPOOLED','POSTGRES_URL_NON_POOLING') if os.getenv(k)), '')
def database_schema(): return pgstore.checked_schema(os.getenv('MATCARE_DB_SCHEMA','matcare_demo'))

def checked_cloud_config():
    if not 12<=len(access_password())<=256:
        raise RuntimeError('Configure MATCARE_ACCESS_PASSWORD com 12 a 256 caracteres na Vercel.')
    if not database_url(): raise RuntimeError('Conecte o Neon ao projeto e configure DATABASE_URL.')
    database_schema()
    if not allowed_origins() or any(not re.fullmatch(r'https://[A-Za-z0-9.-]+',o) for o in allowed_origins()):
        raise RuntimeError('Configure MATCARE_PUBLIC_ORIGINS com o endereço HTTPS da Vercel.')

def session_key(token):
    # Rotating the Vercel access password invalidates sessions from the previous password.
    if CLOUD: return hmac.new(access_password().encode(),token.encode(),hashlib.sha256).hexdigest()
    return hashlib.sha256(token.encode()).hexdigest()

def cookie_value(token, age): return f'matcare={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={age}'+('; Secure' if CLOUD else '')

def cloud_init():
    global _ready
    if not CLOUD or _ready: return
    with _ready_lock:
        if _ready: return
        checked_cloud_config()
        with connect() as c:
            schema=database_schema()
            # The first deploy creates an isolated schema. A transaction lock prevents
            # two concurrent functions from initializing or seeding it twice.
            marker=c.execute('SELECT to_regclass(?)',(schema+'.matcare_meta',)).fetchone()[0]
            if marker and c.execute('SELECT 1 FROM matcare_meta WHERE version=1').fetchone():
                _ready=True
                return
            c.execute('BEGIN IMMEDIATE')
            c.execute('CREATE SCHEMA IF NOT EXISTS "'+schema+'"')
            c.execute('CREATE TABLE IF NOT EXISTS matcare_meta(version BIGINT PRIMARY KEY)')
            if not c.execute('SELECT 1 FROM matcare_meta WHERE version=1').fetchone():
                install_schema(c)
                if os.getenv('MATCARE_DEMO')=='1':
                    # Never insert fictitious data on top of existing data.
                    if not any(c.execute('SELECT 1 FROM '+t+' LIMIT 1').fetchone() for t in FIELDS):
                        seed(c)
                c.execute('INSERT INTO matcare_meta(version) VALUES(1)')
            c.commit()
        _ready=True

SCHEMA='''
CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY CHECK(id=1), clinic TEXT NOT NULL DEFAULT 'Matcare Odontologia', owner TEXT NOT NULL DEFAULT 'Dentista', daily_minutes INTEGER NOT NULL DEFAULT 480, weekdays TEXT NOT NULL DEFAULT '0,1,2,3,4', target INTEGER NOT NULL DEFAULT 1000000, opening_cash INTEGER NOT NULL DEFAULT 0, opening_date TEXT NOT NULL DEFAULT '2000-01-01', password_hash TEXT NOT NULL DEFAULT '');
INSERT OR IGNORE INTO settings(id) VALUES(1);
CREATE TABLE IF NOT EXISTS patients(id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT DEFAULT '', email TEXT DEFAULT '', birth TEXT DEFAULT '', last_visit TEXT DEFAULT '', recall TEXT DEFAULT '', notes TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS procedures(id INTEGER PRIMARY KEY, name TEXT NOT NULL, price INTEGER NOT NULL, cost INTEGER NOT NULL, minutes INTEGER NOT NULL, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS appointments(id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL REFERENCES patients(id), procedure_id INTEGER NOT NULL REFERENCES procedures(id), day TEXT NOT NULL, start TEXT NOT NULL, minutes INTEGER NOT NULL, price INTEGER NOT NULL, cost INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'scheduled', notes TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS expenses(id INTEGER PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL, kind TEXT NOT NULL, amount INTEGER NOT NULL, frequency TEXT NOT NULL, start TEXT NOT NULL, end TEXT DEFAULT '', notes TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS cash(id INTEGER PRIMARY KEY, day TEXT NOT NULL, direction TEXT NOT NULL, amount INTEGER NOT NULL, description TEXT NOT NULL, method TEXT DEFAULT '', appointment_id INTEGER REFERENCES appointments(id));
CREATE TABLE IF NOT EXISTS quotes(id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL REFERENCES patients(id), description TEXT NOT NULL, amount INTEGER NOT NULL, day TEXT NOT NULL, status TEXT NOT NULL, followup TEXT DEFAULT '', notes TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS stock(id INTEGER PRIMARY KEY, name TEXT NOT NULL, unit TEXT NOT NULL, quantity REAL NOT NULL, minimum REAL NOT NULL, unit_cost INTEGER NOT NULL, expiry TEXT DEFAULT '', supplier TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS equipment(id INTEGER PRIMARY KEY, name TEXT NOT NULL, acquisition TEXT DEFAULT '', value INTEGER NOT NULL, maintenance TEXT DEFAULT '', warranty TEXT DEFAULT '', notes TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS records(id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL REFERENCES patients(id), day TEXT NOT NULL, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, csrf TEXT NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS login_gate(id INTEGER PRIMARY KEY CHECK(id=1), started REAL NOT NULL, attempts INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, created TEXT NOT NULL, action TEXT NOT NULL, entity TEXT NOT NULL, entity_id INTEGER);
'''
FIELDS={
'patients':{'name':'text','phone':'optional','email':'optional','birth':'date?','last_visit':'date?','recall':'date?','notes':'optional'},
'procedures':{'name':'text','price':'money','cost':'money','minutes':'minutes','active':'bool'},
'appointments':{'patient_id':'id','procedure_id':'id','day':'date','start':'time','minutes':'minutes','price':'money','cost':'money','status':('scheduled','completed','cancelled','no_show'),'notes':'optional'},
'expenses':{'name':'text','category':'text','kind':('fixed','variable'),'amount':'positive_money','frequency':('once','weekly','monthly','yearly'),'start':'date','end':'date?','notes':'optional'},
'cash':{'day':'date','direction':('in','out'),'amount':'positive_money','description':'text','method':'optional','appointment_id':'id?'},
'quotes':{'patient_id':'id','description':'text','amount':'money','day':'date','status':('pending','accepted','declined','expired'),'followup':'date?','notes':'optional'},
'stock':{'name':'text','unit':'text','quantity':'quantity','minimum':'quantity','unit_cost':'money','expiry':'date?','supplier':'optional'},
'equipment':{'name':'text','acquisition':'date?','value':'money','maintenance':'date?','warranty':'date?','notes':'optional'},
'records':{'patient_id':'id','day':'date','text':'text'},
}
class Validation(Exception): pass

class ManagedConnection(sqlite3.Connection):
    def __exit__(self, *args):
        try: return super().__exit__(*args)
        finally: self.close()

def connect(readonly=False):
    if CLOUD: return pgstore.PGConnection(database_url(),database_schema(),readonly=readonly)
    DB.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB,timeout=10,factory=ManagedConnection); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); return c

def install_schema(c):
    c.executescript(SCHEMA); extension.migrate(c); compliance.migrate(c)
    c.executescript('''
        CREATE INDEX IF NOT EXISTS matcare_appointments_day ON appointments(day);
        CREATE INDEX IF NOT EXISTS matcare_cash_day ON cash(day);
        CREATE INDEX IF NOT EXISTS matcare_obligations_due ON obligations(due);
    ''')

def init():
    if CLOUD: return cloud_init()
    with connect() as c: install_schema(c)
    try: DB.chmod(0o600)
    except OSError: pass

def today(): return dt.datetime.now(ZoneInfo('America/Sao_Paulo')).date() if CLOUD else dt.date.today()

def parse_date(v):
    if not isinstance(v,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',v): raise Validation('Data inválida.')
    try: return dt.date.fromisoformat(v)
    except ValueError: raise Validation('Data inválida.')
def month_bounds(m):
    if not isinstance(m,str) or not re.fullmatch(r'\d{4}-\d{2}',m): raise Validation('Mês inválido.')
    a=parse_date(m+'-01'); return a,dt.date(a.year,a.month,calendar.monthrange(a.year,a.month)[1])
def shift_month(a,n):
    x=a.year*12+a.month-1+n; y,m=divmod(x,12); return dt.date(y,m+1,min(a.day,calendar.monthrange(y,m+1)[1]))
def rows(c,t): return [dict(r) for r in c.execute(f'SELECT * FROM {t} ORDER BY id DESC')]
def settings(c):
    s=dict(c.execute('SELECT * FROM settings WHERE id=1').fetchone()); s.pop('password_hash'); s['storage']='postgres' if CLOUD else 'sqlite'; return s

def validate(rule,v):
    if isinstance(rule,tuple):
        if v not in rule: raise Validation('Opção inválida.')
    elif rule in ('text','optional'):
        if not isinstance(v,str) or len(v)>10000 or (rule=='text' and not v.strip()): raise Validation('Preencha os campos de texto obrigatórios.')
        v=v.strip()
    elif rule in ('date','date?'):
        if v=='' and rule=='date?': return v
        parse_date(v)
    elif rule=='time':
        if not isinstance(v,str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',v): raise Validation('Horário inválido.')
    elif rule in ('money','positive_money','minutes','id','id?','bool'):
        if rule=='id?' and v in (None,''): return None
        if type(v)!=int: raise Validation('Valor numérico inválido.')
        low=1 if rule in ('positive_money','minutes','id','id?') else 0
        high=1440 if rule=='minutes' else 1 if rule=='bool' else 100000000000
        if not low<=v<=high: raise Validation('Valor fora do limite permitido.')
    elif rule=='quantity':
        if type(v) not in (int,float) or not 0<=v<=1000000000: raise Validation('Quantidade inválida.')
    return v

def minutes_of(s): h,m=map(int,s.split(':')); return h*60+m

def audit(c,action,entity,i=None): c.execute('INSERT INTO audit(created,action,entity,entity_id) VALUES(?,?,?,?)',(dt.datetime.now().isoformat(timespec='seconds'),action,entity,i))
def core_save(c,t,p,i=None):
    old=dict(c.execute(f'SELECT * FROM {t} WHERE id=?',(i,)).fetchone() or {}) if i else {}
    if i and not old: raise Validation('Registro não encontrado.')
    if t=='records' and i: raise Validation('Registros clínicos não são editáveis; adicione uma nova evolução.')
    merged={**old,**p}; d={}
    for k,r in FIELDS[t].items():
        if k not in merged: raise Validation('Campo obrigatório: '+k)
        d[k]=validate(r,merged[k])
    if t=='expenses' and d['end'] and d['end']<d['start']: raise Validation('O término não pode anteceder o início.')
    if t=='appointments':
        start=minutes_of(d['start']); end=start+d['minutes']
        if end>1440: raise Validation('O atendimento deve terminar no mesmo dia.')
        if d['status']=='completed' and d['day']>today().isoformat(): raise Validation('Não é possível concluir um atendimento futuro.')
        if d['status'] in ('scheduled','completed'):
            for a in c.execute("SELECT * FROM appointments WHERE day=? AND status IN ('scheduled','completed') AND id!=?",(d['day'],i or 0)):
                astart=minutes_of(a['start'])
                if start<astart+a['minutes'] and end>astart: raise Validation('A única cadeira já está ocupada neste horário.')
        if old and old['status']=='completed':
            if any(d[k]!=old[k] for k in ('patient_id','procedure_id','price','cost','minutes','day','start','status')): raise Validation('Atendimento concluído: dados financeiros e horários estão bloqueados.')
    if t=='cash' and d['day']<settings(c)['opening_date']: raise Validation('Movimento anterior à data do saldo inicial.')
    if t=='cash' and d['day']>today().isoformat(): raise Validation('O caixa registra apenas movimentos efetivos, sem datas futuras.')
    if t=='cash' and d['appointment_id']:
        if d['direction']!='in': raise Validation('Somente entradas podem ser vinculadas a atendimentos.')
    if i:
        c.execute(f'UPDATE {t} SET '+','.join(k+'=?' for k in d)+' WHERE id=?',(*d.values(),i)); action='update'
    else:
        i=c.execute(f'INSERT INTO {t} ('+','.join(d)+') VALUES ('+','.join('?' for _ in d)+')',tuple(d.values())).lastrowid; action='create'
    audit(c,action,t,i); return i

def save(c,t,p,i=None):
    c.execute('SAVEPOINT matcare_save')
    try:
        if t=='cash' and i and c.execute('SELECT 1 FROM obligations WHERE cash_id=?',(i,)).fetchone(): raise Validation('Edite o pagamento na central de obrigações.')
        if t=='cash' and i and c.execute("SELECT 1 FROM fiscal_documents WHERE cash_id=? AND status!='cancelled'",(i,)).fetchone():
            old=dict(c.execute('SELECT * FROM cash WHERE id=?',(i,)).fetchone())
            if any(k in p and p[k]!=old[k] for k in ('amount','day','direction','appointment_id')): raise Validation('Recebimento vinculado a documento fiscal ativo.')
        result=extension.save(c,t,p,i,core_save,Validation,audit,today,shift_month)
        c.execute('RELEASE matcare_save'); return result
    except Exception:
        c.execute('ROLLBACK TO matcare_save'); c.execute('RELEASE matcare_save'); raise

def delete(c,t,i):
    if t=='cash' and c.execute('SELECT 1 FROM obligations WHERE cash_id=?',(i,)).fetchone(): raise Validation('Reabra a obrigação para estornar o pagamento.')
    if t=='records': raise Validation('Evoluções clínicas não podem ser apagadas por esta interface.')
    if t=='appointments':
        a=c.execute('SELECT status FROM appointments WHERE id=?',(i,)).fetchone()
        if a and a['status']=='completed': raise Validation('Atendimentos concluídos não podem ser apagados.')
    if not c.execute(f'DELETE FROM {t} WHERE id=?',(i,)).rowcount: raise Validation('Registro não encontrado.')
    audit(c,'delete',t,i)

def occurrences(e,a,b):
    first=parse_date(e['start']); end=min(b,parse_date(e['end'])) if e['end'] else b
    if first>end: return []
    f=e['frequency']; out=[]
    if f=='once': return [first.isoformat()] if a<=first<=end else []
    if f=='weekly':
        d=first+dt.timedelta(days=7*max(0,((a-first).days+6)//7))
        while d<=end: out.append(d.isoformat()); d+=dt.timedelta(days=7)
    else:
        step=1 if f=='monthly' else 12
        n=max(0,((a.year-first.year)*12+a.month-first.month)//step)
        d=shift_month(first,n*step)
        while d<=end:
            if d>=a: out.append(d.isoformat())
            n+=1; d=shift_month(first,n*step)
    return out

def finance_snapshot(c):
    # One set of queries for all reporting months instead of 9 repeated DB round-trips.
    return {'settings':settings(c),**{t:rows(c,t) for t in ('appointments','expenses','obligations','cash')}}

def month_summary(c,m,snapshot=None):
    a,b=month_bounds(m); lo,hi=a.isoformat(),b.isoformat(); s=snapshot['settings'] if snapshot is not None else settings(c)
    ap=[x for x in snapshot['appointments'] if lo<=x['day']<=hi] if snapshot is not None else [dict(x) for x in c.execute('SELECT * FROM appointments WHERE day BETWEEN ? AND ?',(lo,hi))]
    done=[x for x in ap if x['status']=='completed']; planned=[x for x in ap if x['status']=='scheduled' and x['day']>=today().isoformat()]; overdue=[x for x in ap if x['status']=='scheduled' and x['day']<today().isoformat()]
    es=[]
    for e in (snapshot['expenses'] if snapshot is not None else rows(c,'expenses')):
        for d in occurrences(e,a,b): es.append({**e,'due':d})
    for o in ([x for x in snapshot['obligations'] if lo<=x['due']<=hi and x['amount']>0] if snapshot is not None else c.execute('SELECT * FROM obligations WHERE due BETWEEN ? AND ? AND amount>0',(lo,hi))):
        es.append(dict(name=o['title'],category='Obrigações profissionais',kind='fixed',amount=o['amount'],due=o['due']))
    fixed=sum(x['amount'] for x in es if x['kind']=='fixed'); other=sum(x['amount'] for x in es if x['kind']=='variable'); obligations=fixed+other
    rev=sum(x['price'] for x in done); cost=sum(x['cost'] for x in done); cm=rev-cost
    forecast_rev=rev+sum(x['price'] for x in planned); forecast_cm=cm+sum(x['price']-x['cost'] for x in planned)
    workdays=set(map(int,s['weekdays'].split(','))); days=[a+dt.timedelta(days=k) for k in range((b-a).days+1)]; capacity=sum(s['daily_minutes'] for d in days if d.weekday() in workdays); remaining_capacity=sum(s['daily_minutes'] for d in days if d>=today() and d.weekday() in workdays)
    occupied=sum(x['minutes'] for x in done+planned); future_occupied=sum(x['minutes'] for x in planned)+sum(x['minutes'] for x in done if x['day']>=today().isoformat())
    # Only recorded cash flows, never booked revenue or modeled costs.
    cash=[x for x in snapshot['cash'] if max(lo,s['opening_date'])<=x['day']<=hi] if snapshot is not None else [dict(x) for x in c.execute('SELECT * FROM cash WHERE day BETWEEN ? AND ?',(max(lo,s['opening_date']),hi))]
    cin=sum(x['amount'] for x in cash if x['direction']=='in'); cout=sum(x['amount'] for x in cash if x['direction']=='out')
    before=sum(x['amount'] if x['direction']=='in' else -x['amount'] for x in snapshot['cash'] if s['opening_date']<=x['day']<lo) if snapshot is not None else int(c.execute("SELECT COALESCE(SUM(CASE WHEN direction='in' THEN amount ELSE -amount END),0) FROM cash WHERE day>=? AND day<?",(s['opening_date'],lo)).fetchone()[0])
    balance=s['opening_cash']+before+cin-cout if hi>=s['opening_date'] else None
    realized_by_day={}; scheduled_by_day={}
    for x in done: realized_by_day[x['day']]=realized_by_day.get(x['day'],0)+x['price']-x['cost']
    for x in planned: scheduled_by_day[x['day']]=scheduled_by_day.get(x['day'],0)+x['price']-x['cost']
    cumulative=0; break_day=None; series=[]
    for d in days:
        ds=d.isoformat(); cumulative+=realized_by_day.get(ds,0)
        if cumulative>=obligations and break_day is None and obligations>0: break_day=ds
        series.append({'day':ds,'margin':cumulative})
    estimate_day=None; acc=cm
    if cm>=obligations: estimate_day=break_day
    else:
        for d in sorted(scheduled_by_day):
            acc+=scheduled_by_day[d]
            if acc>=obligations: estimate_day=d; break
    mix={}
    for x in done:
        r=mix.setdefault(x['procedure_id'],{'procedure_id':x['procedure_id'],'count':0,'revenue':0,'margin':0,'minutes':0}); r['count']+=1; r['revenue']+=x['price']; r['margin']+=x['price']-x['cost']; r['minutes']+=x['minutes']
    return dict(month=m,revenue=rev,direct_cost=cost,margin=cm,fixed=fixed,other=other,obligations=obligations,result=cm-obligations,forecast_revenue=forecast_rev,forecast_result=forecast_cm-obligations,forecast_margin=forecast_cm,remaining=max(0,obligations-cm),target_remaining=max(0,obligations+s['target']-cm),break_day=break_day,estimate_day=estimate_day,completed=len(done),scheduled=len(planned),overdue=len(overdue),no_show=sum(x['status']=='no_show' for x in ap),cancelled=sum(x['status']=='cancelled' for x in ap),capacity=capacity,occupied=occupied,remaining_capacity=max(0,remaining_capacity-future_occupied),cash_in=cin,cash_out=cout,cash_balance=balance,expenses=sorted(es,key=lambda x:x['due']),series=series,mix=[mix[k] for k in sorted(mix)])

def full_state(c):
    return {**{t:rows(c,t) for t in FIELDS},'settings':settings(c),'today':today().isoformat(),
            'audit':[dict(r) for r in c.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 100')],
            **extension.extra_state(c),**compliance.state(c)}

def dashboard_payload(c,m):
    """Only the fields/rows displayed on the dashboard; clinical history stays on demand."""
    now=today(); ds=now.isoformat(); soon=(now+dt.timedelta(days=30)).isoformat()
    def select(sql,args=()):
        return [dict(r) for r in c.execute(sql,args)]
    partial={
        'settings':settings(c),'today':ds,
        'appointments':select('SELECT id,patient_id,procedure_id,start,minutes,status,day FROM appointments WHERE day=? ORDER BY start',(ds,)),
        'patients':select("SELECT id,name,recall FROM patients WHERE (recall!='' AND recall<=?) OR id IN (SELECT patient_id FROM appointments WHERE day=?)",(ds,ds)),
        'procedures':select('SELECT id,name FROM procedures WHERE id IN (SELECT procedure_id FROM appointments WHERE day=?)',(ds,)),
        'stock':select("SELECT id,quantity,minimum,expiry FROM stock WHERE quantity<=minimum OR (expiry!='' AND expiry<=?)",(soon,)),
        'equipment':select("SELECT id,maintenance FROM equipment WHERE maintenance!='' AND maintenance<=?",(soon,)),
        'quotes':select("SELECT id,status,amount FROM quotes WHERE status='pending'"),
        'obligations':select("SELECT id,settled,due,reminder FROM obligations WHERE settled=''"),
    }
    return {'state':partial,'summary':month_summary(c,m)}

def reports_payload(c,m):
    a,_=month_bounds(m); snap=finance_snapshot(c)
    return {'forecasts':[month_summary(c,shift_month(a,i).strftime('%Y-%m'),snap) for i in range(6)],
            'history':[month_summary(c,shift_month(a,-i).strftime('%Y-%m'),snap) for i in (3,2,1)]}

def hash_password(p,salt=None):
    salt=salt or secrets.token_hex(16); digest=hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(salt),600000).hex(); return salt+':'+digest

def seed(c):
    if c.execute('SELECT COUNT(*) FROM procedures').fetchone()[0]: raise Validation('Demonstração disponível apenas em banco sem procedimentos.')
    now=today(); m=now.replace(day=1); end=shift_month(m,1)-dt.timedelta(days=1)
    procedures=[]; patients=[]
    for name,price,cost,mins in [('Consulta',15000,2000,30),('Limpeza',20000,4000,45),('Restauração',30000,9000,45),('Clareamento',90000,25000,60),('Canal',120000,40000,120),('Implante',350000,160000,180)]: procedures.append(c.execute('INSERT INTO procedures(name,price,cost,minutes) VALUES(?,?,?,?)',(name,price,cost,mins)).lastrowid)
    for name in ['Paciente fictício A','Paciente fictício B','Paciente fictício C','Paciente fictício D']: patients.append(c.execute('INSERT INTO patients(name) VALUES(?)',(name,)).lastrowid)
    for name,cat,value in [('Aluguel','Estrutura',250000),('Energia e água','Utilidades',65000),('Pró-labore','Pessoal',500000),('Contabilidade','Administrativo',50000)]: c.execute("INSERT INTO expenses(name,category,kind,amount,frequency,start) VALUES(?,?,'fixed',?,'monthly',?)",(name,cat,value,m.isoformat()))
    for k in range(min(8,now.day)):
        day=m+dt.timedelta(days=k); p=c.execute('SELECT * FROM procedures WHERE id=?',(procedures[k%6],)).fetchone(); pid=patients[k%4]
        c.execute("INSERT INTO appointments(patient_id,procedure_id,day,start,minutes,price,cost,status) VALUES(?,?,?,?,?,?,?,'completed')",(pid,p['id'],day.isoformat(),'09:00',p['minutes'],p['price'],p['cost']))
    for k in range(1, min(6,(end-now).days)+1):
        p=c.execute('SELECT * FROM procedures WHERE id=?',(procedures[k%6],)).fetchone(); c.execute("INSERT INTO appointments(patient_id,procedure_id,day,start,minutes,price,cost,status) VALUES(?,?,?,?,?,?,?,'scheduled')",(patients[k%4],p['id'],(now+dt.timedelta(days=k)).isoformat(),'10:00',p['minutes'],p['price'],p['cost']))
    c.execute("INSERT INTO stock(name,unit,quantity,minimum,unit_cost) VALUES('Luvas','un',80,100,45),('Resina','un',5,2,8500)")
    c.execute("INSERT INTO quotes(patient_id,description,amount,day,status) VALUES(?,'Orçamento demonstrativo',120000,?,'pending')",(patients[0],now.isoformat(),))
    c.execute('UPDATE procedures SET base_cost=cost'); c.execute('UPDATE appointments SET base_cost=cost')
    audit(c,'seed','demo')

class Handler(BaseHTTPRequestHandler):
    server_version='Matcare/1.5'
    def log_message(self,fmt,*args): pass
    def send_data(self,data,status=200,ctype='application/json; charset=utf-8',headers=None):
        if not isinstance(data,bytes): data=json.dumps(data,ensure_ascii=False,allow_nan=False).encode()
        elapsed=(time.perf_counter()-getattr(self,'started',time.perf_counter()))*1000
        if os.getenv('MATCARE_PERF')=='1' and urlparse(self.path).path in ('/api/session','/api/setup','/api/login','/api/dashboard','/api/workspace','/api/reports'):
            print(f"[Matcare] {urlparse(self.path).path} {status} | {elapsed:.0f} ms | {len(data)} bytes",flush=True)
        self.send_response(status); self.send_header('Server-Timing',f'app;dur={max(0,elapsed):.1f}'); self.send_header('Content-Type',ctype); self.send_header('Content-Length',str(len(data))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','no-referrer'); self.send_header('X-Frame-Options','DENY'); self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        for k,v in (headers or {}).items(): self.send_header(k,v)
        self.end_headers(); self.wfile.write(data)
    def body(self):
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=1000000: raise ValueError()
            p=json.loads(self.rfile.read(n));
            if not isinstance(p,dict): raise ValueError()
            return p
        except (ValueError,UnicodeError): raise Validation('Corpo da requisição inválido.')
    def session(self,c):
        match=re.search(r'(?:^|;\s*)matcare=([a-f0-9]{64})(?:;|$)',self.headers.get('Cookie',''))
        if not match: return None
        key=session_key(match.group(1))
        entry=c.execute('SELECT csrf,expires FROM sessions WHERE token_hash=? AND expires>?',(key,time.time())).fetchone()
        return (key,entry) if entry else None
    def new_session(self,c):
        token=secrets.token_hex(32); csrf=secrets.token_hex(32)
        c.execute('DELETE FROM sessions WHERE expires<=?',(time.time(),))
        c.execute('INSERT INTO sessions VALUES(?,?,?)',(session_key(token),csrf,time.time()+SESSION_TTL))
        c.commit()
        self.send_data({'csrf':csrf},headers={'Set-Cookie':cookie_value(token,SESSION_TTL)})
    def allow_login(self,c):
        # Bound password hash work with a persistent single-account rate limit.
        if not CLOUD: return True
        now=time.time()
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT started,attempts FROM login_gate WHERE id=1').fetchone()
        if row and now-row['started']<60:
            if row['attempts']>=10:
                c.rollback(); return False
            c.execute('UPDATE login_gate SET attempts=attempts+1 WHERE id=1')
        else:
            c.execute('INSERT OR REPLACE INTO login_gate VALUES(1,?,1)',(now,))
        c.commit()
        return True
    def do_GET(self): self.dispatch('GET')
    def do_POST(self): self.dispatch('POST')
    def do_PUT(self): self.dispatch('PUT')
    def do_DELETE(self): self.dispatch('DELETE')
    def dispatch(self,method):
        self.started=time.perf_counter()
        u=urlparse(self.path); path=u.path; q=parse_qs(u.query)
        if path=='/api/matcare':
            route=q.get('route',[''])[0]
            if re.fullmatch(r'[a-z]+(?:/\d+)?',route): path='/api/'+route
        try:
            host=self.headers.get('Host','').lower()
            origin=self.headers.get('Origin')
            if CLOUD:
                origins=allowed_origins()
                if host.split(':')[0] not in {urlparse(o).hostname for o in origins}: return self.send_data({'error':'Domínio não autorizado.'},403)
                if method!='GET' and origin!='https://'+host: return self.send_data({'error':'Origem não autorizada.'},403)
            else:
                if host.split(':')[0] not in ('localhost','127.0.0.1'): return self.send_data({'error':'Acesso local apenas.'},403)
                if method!='GET' and origin not in (None,'http://'+host): return self.send_data({'error':'Origem não autorizada.'},403)
            if method=='GET' and path in ('/','/app.js','/style.css','/favicon.svg'):
                name={'/':'index.html','/app.js':'app.js','/style.css':'style.css','/favicon.svg':'favicon.svg'}[path]; typ={'/':'text/html','/app.js':'text/javascript','/style.css':'text/css','/favicon.svg':'image/svg+xml'}[path]; return self.send_data((ROOT/'static'/name).read_bytes(),ctype=typ+'; charset=utf-8')
            if CLOUD:
                try: checked_cloud_config()
                except (RuntimeError,ValueError) as e: return self.send_data({'error':str(e)},503)
                if path=='/api/session' and method=='GET' and not re.search(r'(?:^|;\s*)matcare=[a-f0-9]{64}(?:;|$)',self.headers.get('Cookie','')):
                    return self.send_data({'configured':True,'authenticated':False,'csrf':None})
                if path=='/api/setup': return self.send_data({'error':'Configuração inicial administrada pelo servidor.'},403)
                cloud_init()
            with connect(readonly=method=='GET') as c:
                stored=access_password() if CLOUD else c.execute('SELECT password_hash FROM settings WHERE id=1').fetchone()[0]
                sess=self.session(c)
                if path=='/api/session' and method=='GET': return self.send_data({'configured':bool(stored),'authenticated':bool(sess),'csrf':sess[1]['csrf'] if sess else None})
                if path in ('/api/setup','/api/login') and method=='POST':
                    p=self.body(); password=p.get('password','')
                    if not isinstance(password,str) or len(password)>256: raise Validation('Senha inválida.')
                    if path.endswith('setup'):
                        if CLOUD: return self.send_data({'error':'Configuração inicial administrada pelo servidor.'},403)
                        if stored: raise Validation('Conta já configurada.')
                        if len(password)<10: raise Validation('Escolha uma senha de pelo menos 10 caracteres.')
                        c.execute('BEGIN IMMEDIATE')
                        if c.execute('SELECT password_hash FROM settings WHERE id=1').fetchone()[0]: raise Validation('Conta já configurada.')
                        c.execute('UPDATE settings SET password_hash=? WHERE id=1',(hash_password(password),))
                        if os.environ.get('MATCARE_DEMO')=='1' and DB.resolve()!=(ROOT/'data'/'matcare.sqlite3').resolve(): seed(c)
                        c.commit()
                    else:
                        if not self.allow_login(c): return self.send_data({'error':'Muitas tentativas. Aguarde um minuto.'},429,headers={'Retry-After':'60'})
                        if CLOUD:
                            valid=hmac.compare_digest(password.encode(),stored.encode())
                        else:
                            valid=bool(stored) and hmac.compare_digest(hash_password(password,stored.split(':')[0]),stored)
                        if not valid: return self.send_data({'error':'Senha incorreta.'},401)
                    if CLOUD: c.execute('DELETE FROM login_gate WHERE id=1')
                    return self.new_session(c)
                if not sess: return self.send_data({'error':'Entre para continuar.'},401)
                if method!='GET' and not hmac.compare_digest(self.headers.get('X-CSRF-Token',''),sess[1]['csrf']): return self.send_data({'error':'Sessão inválida.'},403)
                if path=='/api/logout' and method=='POST':
                    c.execute('DELETE FROM sessions WHERE token_hash=?',(sess[0],)); c.commit()
                    return self.send_data({'ok':True},headers={'Set-Cookie':cookie_value('',0)})
                if path=='/api/state' and method=='GET': return self.send_data(full_state(c))
                if path in ('/api/dashboard','/api/workspace','/api/reports') and method=='GET':
                    m=q.get('month',[today().strftime('%Y-%m')])[0]
                    month_bounds(m)
                    # Keep related values in the same read snapshot.
                    c.execute('BEGIN')
                    if path=='/api/dashboard': return self.send_data(dashboard_payload(c,m))
                    if path=='/api/reports': return self.send_data(reports_payload(c,m))
                    return self.send_data({'state':full_state(c),'summary':month_summary(c,m)})
                if path=='/api/summary' and method=='GET': return self.send_data(month_summary(c,q.get('month',[today().strftime('%Y-%m')])[0]))
                if path=='/api/history' and method=='GET':
                    a,_=month_bounds(q.get('month',[today().strftime('%Y-%m')])[0]); return self.send_data([month_summary(c,shift_month(a,-i).strftime('%Y-%m')) for i in (3,2,1)])
                if path=='/api/forecast' and method=='GET':
                    a,_=month_bounds(q.get('month',[today().strftime('%Y-%m')])[0]); return self.send_data([month_summary(c,shift_month(a,i).strftime('%Y-%m')) for i in range(6)])
                if path=='/api/compliance' and method=='POST':
                    import sys
                    p=self.body(); c.execute('BEGIN IMMEDIATE'); compliance.action(c,p,sys.modules[__name__]); c.commit(); return self.send_data({'ok':True})
                if path in ('/api/contact','/api/fiscal') and method=='POST':
                    p=self.body(); c.execute('BEGIN IMMEDIATE')
                    if path.endswith('contact'): extension.contact_action(c,p,Validation)
                    else: extension.fiscal_action(c,p,Validation)
                    audit(c,'update',path.rsplit('/',1)[1]); c.commit(); return self.send_data({'ok':True})
                if path=='/api/settings' and method=='PUT':
                    p=self.body(); d={k:validate(r,p.get(k)) for k,r in {'clinic':'text','owner':'text','daily_minutes':'minutes','target':'money','opening_cash':'money','opening_date':'date'}.items()}; w=p.get('weekdays','')
                    if not isinstance(w,str) or not re.fullmatch(r'[0-6](,[0-6])*',w): raise Validation('Selecione pelo menos um dia útil.')
                    d['weekdays']=','.join(sorted(set(w.split(',')))); c.execute('BEGIN IMMEDIATE'); c.execute('UPDATE settings SET '+','.join(k+'=?' for k in d)+' WHERE id=1',tuple(d.values())); audit(c,'update','settings',1); c.commit(); return self.send_data({'ok':True})
                if path=='/api/backup' and method=='GET':
                    if CLOUD:
                        tables=(*FIELDS,'procedure_materials','appointment_materials','stock_movements','contact_log','fiscal_documents','obligations','professional_profile','audit')
                        snap={'version':1,'exported_at':dt.datetime.now(dt.timezone.utc).isoformat(),'settings':settings(c),**{t:[dict(r) for r in c.execute('SELECT * FROM '+t)] for t in tables}}
                        return self.send_data(snap,headers={'Content-Disposition':'attachment; filename="matcare-export.json"'})
                    import tempfile
                    with tempfile.TemporaryDirectory() as tmp:
                        f=Path(tmp)/'backup.sqlite3'; dest=sqlite3.connect(f); c.backup(dest); dest.close(); return self.send_data(f.read_bytes(),ctype='application/octet-stream',headers={'Content-Disposition':'attachment; filename="matcare-backup.sqlite3"'})
                match=re.fullmatch(r'/api/([a-z]+)(?:/(\d+))?',path)
                if match and match.group(1) in FIELDS:
                    t=match.group(1); i=int(match.group(2)) if match.group(2) else None
                    if method=='GET' and i is None: return self.send_data(rows(c,t))
                    if method in ('POST','PUT','DELETE'):
                        if (method=='POST')!=(i is None): raise Validation('Operação inválida.')
                        c.execute('BEGIN IMMEDIATE')
                        if method=='DELETE': delete(c,t,i)
                        else: i=save(c,t,self.body(),i)
                        c.commit(); return self.send_data({'id':i},201 if method=='POST' else 200)
            self.send_data({'error':'Rota não encontrada.'},404)
        except Validation as e: self.send_data({'error':str(e)},400)
        except sqlite3.IntegrityError: self.send_data({'error':'Operação impedida por vínculo com outro registro ou dados inválidos.'},409)
        except (ValueError,OverflowError): self.send_data({'error':'Dados inválidos.'},400)
        except (BrokenPipeError,ConnectionResetError): pass
        except Exception:
            import traceback
            if CLOUD: print('Matcare: falha interna em '+path+' ('+type(__import__('sys').exc_info()[1]).__name__+')',flush=True)
            else: traceback.print_exc()
            self.send_data({'error':'Erro de servidor. Confira a configuração do Matcare e tente novamente.'},500)

def main():
    p=argparse.ArgumentParser(description='Matcare ERP'); p.add_argument('--port',type=int,default=int(os.getenv('PORT','8765')) if CLOUD else 8765); p.add_argument('--no-browser',action='store_true'); args=p.parse_args(); init(); host='0.0.0.0' if CLOUD else '127.0.0.1'; server=ThreadingHTTPServer((host,args.port),Handler); url=f'http://{host}:{args.port}'; print('Matcare disponível em',url,'\nBanco:',DB,'\nCtrl+C para encerrar.',flush=True)
    if not CLOUD and not args.no_browser: threading.Timer(.5,lambda:webbrowser.open(url)).start()
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()
if __name__=='__main__': main()
