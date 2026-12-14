"""Matcare HTTP API for Vercel's Python runtime (FastAPI)."""
import hashlib, hmac, json, logging, os, re, secrets, sqlite3, time
from pathlib import Path
from urllib.parse import urlparse
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
import local_app as core
import database, extension, compliance

app=FastAPI(title='Matcare',docs_url=None,redoc_url=None,openapi_url=None)
STATIC=Path(__file__).resolve().parent/'static'
TTL=12*3600
HEADERS={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','X-Frame-Options':'DENY','Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"}

def reply(data,status=200): return JSONResponse(jsonable_encoder(data),status_code=status,headers=HEADERS)
def error(message,status=400): return reply({'error':message},status)
def digest(token): return hashlib.sha256(token.encode()).hexdigest()
def secure(req): return os.environ.get('VERCEL')=='1' or req.url.scheme=='https'
def current_session(c,req):
    token=req.cookies.get('matcare','')
    if not re.fullmatch(r'[0-9a-f]{64}',token): return None
    return c.execute('SELECT * FROM web_sessions WHERE token_hash=? AND expires>?',(digest(token),int(time.time()))).fetchone()

def new_session(c,req):
    token=secrets.token_hex(32); csrf=secrets.token_hex(32); now=int(time.time())
    c.execute('DELETE FROM web_sessions WHERE expires<=?',(now,))
    previous=current_session(c,req)
    if previous: c.execute('DELETE FROM web_sessions WHERE token_hash=?',(previous['token_hash'],))
    c.execute('INSERT INTO web_sessions(token_hash,csrf,expires) VALUES(?,?,?)',(digest(token),csrf,now+TTL))
    r=reply({'csrf':csrf}); r.set_cookie('matcare',token,max_age=TTL,httponly=True,samesite='strict',secure=secure(req),path='/'); return r

def same_origin(req):
    origin=req.headers.get('origin')
    if not origin: return True
    u=urlparse(origin)
    return u.netloc.lower()==req.headers.get('host','').lower() and u.scheme in ('https','http') and (not secure(req) or u.scheme=='https')

def process(req,path,p):
    method=req.method; q=req.query_params
    if method!='GET' and not same_origin(req): return error('Origem não autorizada.',403)
    try:
        with database.connection() as c:
            database.initialize(c)
            stored=c.execute('SELECT password_hash FROM settings WHERE id=1').fetchone()[0]
            sess=current_session(c,req)
            if path=='session' and method=='GET': return reply({'configured':True,'authenticated':bool(sess),'csrf':sess['csrf'] if sess else None})
            if path=='setup': return error('A conta é configurada pelo administrador no servidor.',403)
            if path=='login' and method=='POST':
                password=p.get('password',''); now=int(time.time())
                if not isinstance(password,str) or len(password)>256: raise core.Validation('Senha inválida.')
                guard=c.execute('SELECT * FROM web_login_guard WHERE id=1').fetchone()
                attempts=guard['attempts'] if guard['until_ts']>now else 0
                if attempts>=8: return error('Limite temporário de tentativas. Tente novamente mais tarde.',429)
                if not hmac.compare_digest(core.hash_password(password,stored.split(':')[0]),stored):
                    c.execute('UPDATE web_login_guard SET attempts=?,until_ts=? WHERE id=1',(attempts+1,guard['until_ts'] if attempts else now+900))
                    return error('Senha incorreta.',401)
                c.execute('UPDATE web_login_guard SET attempts=0,until_ts=0 WHERE id=1')
                return new_session(c,req)
            if not sess: return error('Entre para continuar.',401)
            if method!='GET' and not hmac.compare_digest(req.headers.get('x-csrf-token',''),sess['csrf']): return error('Sessão inválida.',403)
            if path=='logout' and method=='POST':
                c.execute('DELETE FROM web_sessions WHERE token_hash=?',(sess['token_hash'],)); r=reply({'ok':True}); r.delete_cookie('matcare',path='/',httponly=True,samesite='strict',secure=secure(req)); return r
            if path=='state' and method=='GET': return reply({**{t:core.rows(c,t) for t in core.FIELDS},'settings':core.settings(c),'today':core.today().isoformat(),'audit':core.rows(c,'audit')[:100],**extension.extra_state(c),**compliance.state(c)})
            if path in ('summary','history','forecast') and method=='GET':
                month=q.get('month',core.today().strftime('%Y-%m'))
                if path=='summary': return reply(core.month_summary(c,month))
                a,_=core.month_bounds(month)
                offsets=(-3,-2,-1) if path=='history' else range(6)
                return reply([core.month_summary(c,core.shift_month(a,i).strftime('%Y-%m')) for i in offsets])
            if path=='compliance' and method=='POST': compliance.action(c,p,core); return reply({'ok':True})
            if path in ('contact','fiscal') and method=='POST':
                if path=='contact': extension.contact_action(c,p,core.Validation)
                else: extension.fiscal_action(c,p,core.Validation)
                core.audit(c,'update',path); return reply({'ok':True})
            if path=='settings' and method=='PUT':
                d={k:core.validate(r,p.get(k)) for k,r in {'clinic':'text','owner':'text','daily_minutes':'minutes','target':'money','opening_cash':'money','opening_date':'date'}.items()}; w=p.get('weekdays','')
                if not isinstance(w,str) or not re.fullmatch(r'[0-6](,[0-6])*',w): raise core.Validation('Selecione pelo menos um dia útil.')
                d['weekdays']=','.join(sorted(set(w.split(',')))); c.execute('UPDATE settings SET '+','.join(k+'=?' for k in d)+' WHERE id=1',tuple(d.values())); core.audit(c,'update','settings',1); return reply({'ok':True})
            if path=='backup' and method=='GET': return Response(database.sqlite_backup(c),media_type='application/octet-stream',headers={**HEADERS,'Content-Disposition':'attachment; filename="matcare-backup.sqlite3"'})
            match=re.fullmatch(r'([a-z]+)(?:/(\d+))?',path)
            if match and match.group(1) in core.FIELDS:
                t=match.group(1); i=int(match.group(2)) if match.group(2) else None
                if method=='GET' and i is None: return reply(core.rows(c,t))
                if method in ('POST','PUT','DELETE'):
                    if (method=='POST')!=(i is None): raise core.Validation('Operação inválida.')
                    if method=='DELETE': core.delete(c,t,i)
                    else: i=core.save(c,t,p,i)
                    return reply({'id':i},201 if method=='POST' else 200)
            return error('Rota não encontrada.',404)
    except core.Validation as e: return error(str(e))
    except sqlite3.IntegrityError: return error('Operação impedida por vínculo ou dados inválidos.',409)
    except (ValueError,OverflowError): return error('Dados inválidos.')
    except Exception as e:
        if getattr(e,'sqlstate','') in ('23502','23503','23505','23514'): return error('Operação impedida por vínculo ou dados inválidos.',409)
        # Never log patient records, SQL arguments or credentials.
        logging.error('Matcare API error: %s, SQLSTATE=%s',type(e).__name__,getattr(e,'sqlstate',''))
        return error('Erro interno. Verifique a configuração e os logs do servidor.',500)

@app.api_route('/api/{path:path}',methods=['GET','POST','PUT','DELETE'])
async def api(req:Request,path:str):
    p={}
    if req.method in ('POST','PUT'):
        raw=await req.body()
        if len(raw)>1_000_000: return error('Requisição muito grande.',413)
        if raw:
            try:
                p=json.loads(raw)
                if not isinstance(p,dict): raise ValueError()
            except (ValueError,UnicodeError): return error('Corpo da requisição inválido.')
    return await run_in_threadpool(process,req,path,p)

@app.get('/')
def index(): return Response((STATIC/'index.html').read_bytes(),media_type='text/html',headers=HEADERS)

@app.get('/{name}')
def asset(name:str):
    types={'app.js':'application/javascript','style.css':'text/css','favicon.svg':'image/svg+xml'}
    if name not in types: return error('Rota não encontrada.',404)
    return Response((STATIC/name).read_bytes(),media_type=types[name],headers=HEADERS)
