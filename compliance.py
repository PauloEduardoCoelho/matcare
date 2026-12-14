"""Professional obligations, with explicit user-confirmed payments."""
SCHEMA='''
CREATE TABLE IF NOT EXISTS professional_profile(id INTEGER PRIMARY KEY CHECK(id=1), uf TEXT NOT NULL DEFAULT 'RJ', registration TEXT NOT NULL DEFAULT '', company_registration TEXT NOT NULL DEFAULT '', verified TEXT NOT NULL DEFAULT '');
INSERT OR IGNORE INTO professional_profile(id) VALUES(1);
CREATE TABLE IF NOT EXISTS obligations(id INTEGER PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL, scope TEXT NOT NULL, due TEXT NOT NULL, amount INTEGER NOT NULL DEFAULT 0, reminder INTEGER NOT NULL DEFAULT 30, notes TEXT NOT NULL DEFAULT '', reference TEXT NOT NULL DEFAULT '', settled TEXT NOT NULL DEFAULT '', cash_id INTEGER UNIQUE REFERENCES cash(id));
'''
KINDS=('annual','installment','fee','certificate','registration','license','other')
SCOPES=('pf','pj','clinic')
UFS='AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO'.split()
def migrate(c): c.executescript(SCHEMA)
def state(c):
    return {'professional':dict(c.execute('SELECT * FROM professional_profile WHERE id=1').fetchone()),'obligations':[dict(x) for x in c.execute('SELECT * FROM obligations ORDER BY due,id')]}
def action(c,p,app):
    V=app.Validation; validate=app.validate; act=p.get('action'); ident=p.get('id'); now=app.today().isoformat()
    if act=='profile':
        d={k:validate(rule,p.get(k,'')) for k,rule in {'uf':tuple(UFS),'registration':'optional','company_registration':'optional','verified':'date?'}.items()}
        if d['verified']>now: raise V('A conferência não pode ser futura.')
        c.execute('UPDATE professional_profile SET uf=?,registration=?,company_registration=?,verified=? WHERE id=1',tuple(d.values())); app.audit(c,'update','professional_profile',1); return
    if ident is not None: validate('id',ident)
    old=dict(c.execute('SELECT * FROM obligations WHERE id=?',(ident,)).fetchone() or {}) if ident else {}
    if ident and not old: raise V('Obrigação não encontrada.')
    if act=='save':
        if old.get('settled'): raise V('Reabra a obrigação antes de editar.')
        d={k:validate(rule,p.get(k,'')) for k,rule in {'title':'text','kind':KINDS,'scope':SCOPES,'due':'date','amount':'money','reminder':'quantity','notes':'optional','reference':'optional'}.items()}
        if type(d['reminder']) is not int or not 0<=d['reminder']<=365: raise V('Antecedência deve ser de 0 a 365 dias.')
        if ident: c.execute('UPDATE obligations SET '+','.join(k+'=?' for k in d)+' WHERE id=?',(*d.values(),ident))
        else: ident=c.execute('INSERT INTO obligations ('+','.join(d)+') VALUES ('+','.join('?' for _ in d)+')',tuple(d.values())).lastrowid
    elif act=='settle' and old:
        if old['settled']: raise V('Obrigação já concluída.')
        day=validate('date',p.get('day')); ref=validate('optional',p.get('reference',''))
        if day>now: raise V('A conclusão não pode ser futura.')
        cash=None
        if old['amount']:
            cash=app.save(c,'cash',dict(day=day,direction='out',amount=old['amount'],description='Obrigações · '+old['title'],method=validate('optional',p.get('method','')),appointment_id=None))
        c.execute('UPDATE obligations SET settled=?,cash_id=?,reference=? WHERE id=?',(day,cash,ref,ident))
    elif act=='reopen' and old:
        if not old['settled']: raise V('Obrigação já está pendente.')
        cash=old['cash_id']; c.execute("UPDATE obligations SET settled='',cash_id=NULL WHERE id=?",(ident,))
        if cash: app.delete(c,'cash',cash)
    elif act=='delete' and old:
        if old['settled']: raise V('Reabra a obrigação antes de excluir.')
        c.execute('DELETE FROM obligations WHERE id=?',(ident,))
    else: raise V('Operação inválida.')
    app.audit(c,act,'obligations',ident)
