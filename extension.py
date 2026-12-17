"""Inventory, contact workflow and assisted fiscal records. No third-party dependencies."""
import datetime as dt, json, os, re, urllib.request, urllib.error
from decimal import Decimal, ROUND_HALF_UP

SCHEMA='''
CREATE TABLE IF NOT EXISTS procedure_materials(procedure_id INTEGER REFERENCES procedures(id) ON DELETE CASCADE, stock_id INTEGER REFERENCES stock(id), quantity REAL NOT NULL, PRIMARY KEY(procedure_id,stock_id));
CREATE TABLE IF NOT EXISTS appointment_materials(appointment_id INTEGER REFERENCES appointments(id) ON DELETE CASCADE, stock_id INTEGER REFERENCES stock(id), quantity REAL NOT NULL, unit_cost INTEGER NOT NULL, PRIMARY KEY(appointment_id,stock_id));
CREATE TABLE IF NOT EXISTS stock_movements(id INTEGER PRIMARY KEY, stock_id INTEGER REFERENCES stock(id), appointment_id INTEGER REFERENCES appointments(id), created TEXT NOT NULL, delta REAL NOT NULL, unit_cost INTEGER NOT NULL, reason TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS contact_log(id INTEGER PRIMARY KEY, event_key TEXT UNIQUE NOT NULL, patient_id INTEGER REFERENCES patients(id), kind TEXT NOT NULL, created TEXT NOT NULL, channel TEXT NOT NULL, status TEXT NOT NULL, provider_id TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS fiscal_documents(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, appointment_id INTEGER REFERENCES appointments(id), cash_id INTEGER REFERENCES cash(id), amount INTEGER NOT NULL, day TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', number TEXT DEFAULT '', notes TEXT DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS fiscal_cash_unique ON fiscal_documents(cash_id) WHERE kind='receita_saude' AND status!='cancelled';
CREATE UNIQUE INDEX IF NOT EXISTS fiscal_appt_unique ON fiscal_documents(appointment_id) WHERE kind='nfse' AND status!='cancelled';
'''
TEMPLATES={
 'confirm':('Confirmação','Olá, {name}! Aqui é da {clinic}. Seu atendimento está marcado para {day}, às {time}. Pode confirmar sua presença? Se precisar remarcar, fale conosco.'),
 'reminder':('Lembrete (véspera)','Olá, {name}! Lembramos que seu atendimento na {clinic} será amanhã, {day}, às {time}. Se precisar ajustar o horário, avise-nos. Até breve!'),
 'today':('Lembrete (dia)','Olá, {name}! Seu atendimento na {clinic} é hoje, às {time}. Caso precise remarcar, entre em contato.'),
 'followup':('Pós-atendimento','Olá, {name}! Aqui é da {clinic}. Como você está após o atendimento? Se tiver dúvidas ou precisar de orientação, entre em contato.'),
 'missed':('Reagendamento','Olá, {name}! Não conseguimos encontrá-lo(a) no horário reservado. Podemos ajudar a marcar uma nova data? — {clinic}'),
 'recall':('Retorno recomendado','Olá, {name}! Aqui é da {clinic}. Está chegando a data do seu retorno de acompanhamento. Gostaria de verificar os horários disponíveis?'),
 'quote':('Acompanhamento','Olá, {name}! Aqui é da {clinic}. Gostaria de saber se ficou alguma dúvida sobre as informações que conversamos. Estamos à disposição.'),
}
def migrate(c):
    c.executescript(SCHEMA)
    for table,col,definition in [('patients','contact_allowed','INTEGER NOT NULL DEFAULT 0'),('patients','recall_months','INTEGER NOT NULL DEFAULT 0'),('patients','cpf','TEXT NOT NULL DEFAULT \'\''),('procedures','base_cost','INTEGER NOT NULL DEFAULT 0'),('appointments','base_cost','INTEGER NOT NULL DEFAULT 0')]:
        if col not in [r[1] for r in c.execute('PRAGMA table_info('+table+')')]:
            c.execute(f'ALTER TABLE {table} ADD COLUMN {col} {definition}')
            if col=='base_cost': c.execute(f'UPDATE {table} SET base_cost=cost')

def allrows(c,t): return [dict(r) for r in c.execute('SELECT * FROM '+t)]
def extra_state(c):
    return {**{t:allrows(c,t) for t in ('procedure_materials','appointment_materials','stock_movements','contact_log','fiscal_documents')},'contacts':contacts(c),'cloud_ready':bool(os.getenv('MATCARE_WA_TOKEN') and os.getenv('MATCARE_WA_PHONE_ID') and os.getenv('MATCARE_WA_VERSION'))}
def amount(q,p): return int((Decimal(str(q))*Decimal(p)).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
def material_list(c,raw,Validation,previous=None):
    if not isinstance(raw,list) or len(raw)>500: raise Validation('Lista de materiais inválida.')
    out={}
    for x in raw:
        if not isinstance(x,dict): raise Validation('Material inválido.')
        i=x.get('stock_id'); q=x.get('quantity')
        if type(i)!=int or type(q) not in (float,int) or not 0<=q<=1000000 or i in out: raise Validation('Material repetido ou quantidade inválida.')
        s=c.execute('SELECT * FROM stock WHERE id=?',(i,)).fetchone()
        if not s: raise Validation('Material não encontrado.')
        if q: out[i]=(round(q,4),previous[i][1] if previous and i in previous else s['unit_cost'])
    return out

def procedure_estimate(c,i):
    return sum(amount(r['quantity'],r['unit_cost']) for r in c.execute('SELECT pm.quantity,s.unit_cost FROM procedure_materials pm JOIN stock s ON s.id=pm.stock_id WHERE pm.procedure_id=?',(i,)))
def recalc(c):
    for p in c.execute('SELECT id,base_cost FROM procedures').fetchall(): c.execute('UPDATE procedures SET cost=? WHERE id=?',(p['base_cost']+procedure_estimate(c,p['id']),p['id']))
def update_stock(c,i,delta,unit,appointment,reason,Validation):
    if not delta: return
    r=c.execute('SELECT quantity,name FROM stock WHERE id=?',(i,)).fetchone()
    if not r or r['quantity']+delta < -0.0000001: raise Validation('Estoque insuficiente: '+(r['name'] if r else str(i)))
    c.execute('UPDATE stock SET quantity=? WHERE id=?',(round(max(0,r['quantity']+delta),4),i))
    c.execute('INSERT INTO stock_movements(stock_id,appointment_id,created,delta,unit_cost,reason) VALUES(?,?,?,?,?,?)',(i,appointment,dt.datetime.now().isoformat(timespec='seconds'),delta,unit,reason))

def save(c,t,p,i,core,Validation,audit,today,shift_month):
    old=dict(c.execute('SELECT * FROM '+t+' WHERE id=?',(i,)).fetchone() or {}) if i else {}
    p=dict(p); raw=p.pop('materials',None)
    if t=='patients':
        allowed=p.pop('contact_allowed',old.get('contact_allowed',0)); months=p.pop('recall_months',old.get('recall_months',0)); cpf=p.pop('cpf',old.get('cpf',''))
        if type(allowed)!=int or allowed not in (0,1) or type(months)!=int or not 0<=months<=60 or not isinstance(cpf,str): raise Validation('Preferências de contato inválidas.')
        cpf=re.sub(r'[^0-9]','',cpf)
        if cpf and len(cpf)!=11: raise Validation('CPF deve ter 11 dígitos.')
        result=core(c,t,p,i); c.execute('UPDATE patients SET contact_allowed=?,recall_months=?,cpf=? WHERE id=?',(allowed,months,cpf,result)); return result
    if t=='procedures':
        base=p.pop('base_cost',p.get('cost',old.get('base_cost',0)))
        if type(base)!=int or base<0: raise Validation('Custo adicional inválido.')
        p['cost']=base; result=core(c,t,p,i)
        if raw is not None:
            mats=material_list(c,raw,Validation); c.execute('DELETE FROM procedure_materials WHERE procedure_id=?',(result,)); c.executemany('INSERT INTO procedure_materials VALUES(?,?,?)',[(result,k,q) for k,(q,u) in mats.items()])
        c.execute('UPDATE procedures SET base_cost=? WHERE id=?',(base,result)); recalc(c); return result
    if t=='appointments':
        previous={r['stock_id']:(r['quantity'],r['unit_cost']) for r in c.execute('SELECT * FROM appointment_materials WHERE appointment_id=?',(i,))} if i else {}
        proc=p.get('procedure_id',old.get('procedure_id')); status=p.get('status',old.get('status'))
        pr=c.execute('SELECT * FROM procedures WHERE id=?',(proc,)).fetchone()
        if not pr: raise Validation('Procedimento não encontrado.')
        base=p.pop('base_cost',old.get('base_cost',pr['base_cost']) if raw is not None or previous else p.get('cost',old.get('base_cost',pr['base_cost'])))
        if type(base)!=int or base<0: raise Validation('Custo adicional inválido.')
        if raw is None:
            if old and proc==old['procedure_id']: mats=previous
            elif not old or proc!=old.get('procedure_id'): mats=material_list(c,[dict(r) for r in c.execute('SELECT stock_id,quantity FROM procedure_materials WHERE procedure_id=?',(proc,))],Validation)
        else: mats=material_list(c,raw,Validation,previous if old and proc==old['procedure_id'] else None)
        if old.get('status')=='completed':
            if base!=old['base_cost'] or ('cost' in p and p['cost']!=old['cost']): raise Validation('Custo adicional do atendimento concluído está bloqueado.')
            p['cost']=old['cost']
        else: p['cost']=base+sum(amount(q,u) for q,u in mats.values())
        result=core(c,t,p,i)
        if status=='completed':
            consumed=previous if old.get('status')=='completed' else {}
            for k in set(consumed)|set(mats):
                oq,ou=consumed.get(k,(0,0)); nq,nu=mats.get(k,(0,ou)); update_stock(c,k,round(oq-nq,4),nu,result,'Correção de consumo' if old.get('status')=='completed' else 'Consumo em atendimento',Validation)
            if old.get('status')!='completed':
                ap=c.execute('SELECT * FROM appointments WHERE id=?',(result,)).fetchone(); pat=c.execute('SELECT * FROM patients WHERE id=?',(ap['patient_id'],)).fetchone()
                if ap['day']>=pat['last_visit']:
                    recall=shift_month(dt.date.fromisoformat(ap['day']),pat['recall_months']).isoformat() if pat['recall_months'] else pat['recall']; c.execute('UPDATE patients SET last_visit=?,recall=? WHERE id=?',(ap['day'],recall,pat['id']))
        c.execute('DELETE FROM appointment_materials WHERE appointment_id=?',(result,)); c.executemany('INSERT INTO appointment_materials VALUES(?,?,?,?)',[(result,k,q,u) for k,(q,u) in mats.items()]); c.execute('UPDATE appointments SET base_cost=?,cost=? WHERE id=?',(base,base+sum(amount(q,u) for q,u in mats.values()),result)); return result
    result=core(c,t,p,i)
    if t=='stock':
        new=c.execute('SELECT * FROM stock WHERE id=?',(result,)).fetchone(); delta=round(new['quantity']-old.get('quantity',0),4)
        if delta: c.execute('INSERT INTO stock_movements(stock_id,created,delta,unit_cost,reason) VALUES(?,?,?,?,?)',(result,dt.datetime.now().isoformat(timespec='seconds'),delta,new['unit_cost'],'Ajuste manual' if old else 'Estoque inicial'))
        recalc(c)
    return result

def contacts(c):
    now=dt.date.today(); ds=now.isoformat(); tomorrow=(now+dt.timedelta(days=1)).isoformat(); yesterday=(now-dt.timedelta(days=1)).isoformat(); recent=(now-dt.timedelta(days=14)).isoformat()
    pats={x['id']:x for x in allrows(c,'patients')}; clinic=c.execute('SELECT clinic FROM settings').fetchone()[0]; result=[]; logged={x['event_key']:x for x in allrows(c,'contact_log')}
    def add(kind,pid,key,due,day='',time=''):
        p=pats.get(pid); phone=re.sub(r'\D','',p['phone'] or '') if p else ''
        if len(phone) in (10,11): phone='55'+phone
        if not p or not p['contact_allowed'] or not 11<=len(phone)<=15 or key in logged: return
        label,template=TEMPLATES[kind]; formatted='/'.join(day.split('-')[::-1]) if day else ''
        result.append(dict(key=key,kind=kind,label=label,patient_id=pid,patient=p['name'],phone=phone,due=due,text=template.format(name=p['name'].split()[0],clinic=clinic,day=formatted,time=time),params=[p['name'].split()[0],clinic,formatted,time]))
    for a in allrows(c,'appointments'):
        pid=a['patient_id']; d=a['day']; k=f"a:{a['id']}:{d}:{a['start']}"
        if a['status']=='scheduled' and d>=ds:
            add('confirm',pid,k+':confirm',ds,d,a['start'])
            if d==tomorrow: add('reminder',pid,k+':reminder',ds,d,a['start'])
            if d==ds: add('today',pid,k+':today',ds,d,a['start'])
        if a['status']=='completed' and recent<=d<=yesterday: add('followup',pid,k+':followup',d)
        if a['status']=='no_show' and recent<=d<=ds: add('missed',pid,k+':missed',d)
    for p in pats.values():
        if p['recall'] and p['recall']<=(now+dt.timedelta(days=7)).isoformat(): add('recall',p['id'],f"p:{p['id']}:{p['recall']}:recall",p['recall'])
    for q in allrows(c,'quotes'):
        if q['status']=='pending' and q['followup'] and q['followup']<=ds: add('quote',q['patient_id'],f"q:{q['id']}:{q['followup']}:quote",q['followup'])
    return sorted(result,key=lambda x:(x['due'],x['kind'],x['patient']))

def contact_action(c,p,Validation):
    event=next((x for x in contacts(c) if x['key']==p.get('key')),None)
    if not event: raise Validation('Contato não está pendente ou autorização foi retirada.')
    mode=p.get('mode'); provider=''
    if mode=='cloud':
        token=os.getenv('MATCARE_WA_TOKEN'); phone=os.getenv('MATCARE_WA_PHONE_ID',''); version=os.getenv('MATCARE_WA_VERSION',''); template=os.getenv('MATCARE_WA_TEMPLATE_'+event['kind'].upper(),'')
        if not token or not re.fullmatch(r'\d+',phone) or not re.fullmatch(r'v\d+\.\d+',version) or not re.fullmatch(r'[a-z0-9_]+',template): raise Validation('Configure as credenciais e o modelo aprovado deste tipo de mensagem.')
        # Exact placeholder ordering follows the README, not the free-text message.
        idx={'confirm':[0,1,2,3],'reminder':[0,1,2,3],'today':[0,1,3],'followup':[0,1],'missed':[0,1],'recall':[0,1],'quote':[0,1]}[event['kind']]
        payload={'messaging_product':'whatsapp','to':event['phone'],'type':'template','template':{'name':template,'language':{'code':'pt_BR'},'components':[{'type':'body','parameters':[{'type':'text','text':event['params'][i]} for i in idx]}]}}
        req=urllib.request.Request(f'https://graph.facebook.com/{version}/{phone}/messages',data=json.dumps(payload).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'},method='POST')
        try:
            with urllib.request.urlopen(req,timeout=15) as r: provider=json.load(r)['messages'][0]['id']
        except (OSError,ValueError,KeyError,IndexError): raise Validation('A API não confirmou o envio. Verifique o WhatsApp Manager antes de tentar novamente.')
        state='accepted_api'
    elif mode=='manual': state='reported_sent'
    elif mode=='skip': state='skipped'
    else: raise Validation('Ação inválida.')
    c.execute('INSERT INTO contact_log(event_key,patient_id,kind,created,channel,status,provider_id) VALUES(?,?,?,?,?,?,?)',(event['key'],event['patient_id'],event['kind'],dt.datetime.now().isoformat(timespec='seconds'),mode,state,provider))

def fiscal_action(c,p,Validation):
    kind=p.get('kind'); action=p.get('action','create')
    if action=='create':
        if kind=='receita_saude':
            x=c.execute("SELECT cash.*,appointments.patient_id FROM cash JOIN appointments ON appointments.id=cash.appointment_id WHERE cash.id=? AND direction='in'",(p.get('source_id'),)).fetchone()
            if not x: raise Validation('Selecione um recebimento de atendimento.')
            a=x['appointment_id']; cash=x['id']; value=x['amount']; day=x['day']
        elif kind=='nfse':
            x=c.execute("SELECT * FROM appointments WHERE id=? AND status='completed'",(p.get('source_id'),)).fetchone()
            if not x: raise Validation('Selecione um atendimento concluído.')
            a=x['id']; cash=None; value=x['price']; day=x['day']
        else: raise Validation('Tipo fiscal inválido.')
        c.execute('INSERT INTO fiscal_documents(kind,appointment_id,cash_id,amount,day) VALUES(?,?,?,?,?)',(kind,a,cash,value,day))
    elif action in ('issued','cancelled'):
        x=c.execute('SELECT * FROM fiscal_documents WHERE id=?',(p.get('id'),)).fetchone(); number=p.get('number',''); notes=p.get('notes','')
        if not x or not isinstance(number,str) or not isinstance(notes,str) or len(number)>300 or len(notes)>2000: raise Validation('Registro fiscal inválido.')
        if action=='issued' and (x['status']!='pending' or not number.strip()): raise Validation('Informe o número oficial após emitir no portal.')
        if action=='cancelled' and (x['status']=='cancelled' or not notes.strip()): raise Validation('Informe o motivo; cancele no portal se já emitido.')
        c.execute('UPDATE fiscal_documents SET status=?,number=?,notes=? WHERE id=?',(action,number.strip() or x['number'],notes,x['id']))
    else: raise Validation('Ação fiscal inválida.')
